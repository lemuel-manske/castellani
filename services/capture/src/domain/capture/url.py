import ipaddress
import re
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import quote, urlsplit, urlunsplit

from crawler import is_valid_url
from crawler.fn import SCHEME_TO_PORT

from ..roles import ValueObject

URL_IDENTITY_VERSION = 1

UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")

SAFE_PATH = "/:@!$&'()*+,;=-._~"


class InvalidURL(ValueError):
    """Raised when a URL cannot be used as a crawl navigation identity."""


@dataclass(frozen=True)
class URL(ValueObject):
    """Versioned identities for fetching and navigating to one discovered URL."""

    discovery_url: str
    fetch_url: str
    navigation_url: str
    url_key: str

    def origin(self) -> str:
        parsed = urlsplit(self.fetch_url)

        return f"{parsed.scheme}://{parsed.netloc}"

    @classmethod
    def of(cls, raw_url: str) -> "URL":
        if not raw_url:
            raise InvalidURL("url must not be empty")

        if not is_valid_url(raw_url):
            raise InvalidURL("url must be a valid absolute HTTP(S) URL without credentials")

        parsed = urlsplit(raw_url)

        assert parsed.hostname
        assert parsed.scheme

        if parsed.port == 0:
            raise InvalidURL("url port must be between 1 and 65535")

        hostname = normalize_hostname(parsed.hostname)
        default_port = SCHEME_TO_PORT[parsed.scheme]
        authority = f"[{hostname}]" if ":" in hostname else hostname

        if parsed.port is not None and parsed.port != default_port:
            authority = f"{authority}:{parsed.port}"

        path = normalize_component(parsed.path or "/", safe=SAFE_PATH)
        path = remove_dot_segments(path)

        if not path:
            path = "/"

        query = normalize_component(parsed.query, safe=SAFE_PATH)
        fetch_url = urlunsplit((parsed.scheme, authority, path, query, ""))
        fragment = normalize_component(parsed.fragment, safe=SAFE_PATH)
        navigation_fragment = (
            fragment if fragment.startswith("/") or fragment.startswith("!/") else ""
        )
        navigation_url = f"{fetch_url}#{navigation_fragment}" if navigation_fragment else fetch_url
        identity = f"url-v{URL_IDENTITY_VERSION}:{navigation_url}"
        digest = sha256(identity.encode("utf-8")).hexdigest()

        return cls(
            discovery_url=raw_url,
            fetch_url=fetch_url,
            navigation_url=navigation_url,
            url_key=f"v{URL_IDENTITY_VERSION}-{digest}",
        )


def normalize_hostname(hostname: str) -> str:
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        try:
            return hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as error:
            raise InvalidURL("url hostname must be valid IDNA") from error

    return address.compressed.lower()


def normalize_component(value: str, safe: str) -> str:
    value = re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", value)

    def normalize_escape(match: re.Match[str]) -> str:
        character = chr(int(match.group(1), 16))

        if character in UNRESERVED:
            return character

        return f"%{match.group(1).upper()}"

    value = re.sub(r"%([0-9A-Fa-f]{2})", normalize_escape, value)

    return quote(value, safe=f"{safe}%")


def remove_dot_segments(path: str) -> str:
    remaining = path
    normalized = ""

    while remaining:
        if remaining.startswith("../"):
            remaining = remaining[3:]
        elif remaining.startswith("./"):
            remaining = remaining[2:]
        elif remaining.startswith("/./"):
            remaining = remaining[2:]
        elif remaining == "/.":
            remaining = "/"
        elif remaining.startswith("/../"):
            remaining = remaining[3:]
            normalized = remove_last_segment(normalized)
        elif remaining == "/..":
            remaining = "/"
            normalized = remove_last_segment(normalized)
        elif remaining in {".", ".."}:
            remaining = ""
        else:
            start = 1 if remaining.startswith("/") else 0
            next_separator = remaining.find("/", start)
            if next_separator == -1:
                normalized += remaining
                remaining = ""
            else:
                normalized += remaining[:next_separator]
                remaining = remaining[next_separator:]

    return normalized


def remove_last_segment(path: str) -> str:
    separator = path.rfind("/")

    return path[:separator] if separator >= 0 else ""


__all__ = [
    "InvalidURL",
    "URL",
    "URL_IDENTITY_VERSION",
]
