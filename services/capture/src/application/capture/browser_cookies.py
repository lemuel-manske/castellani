from ipaddress import ip_address
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


class InvalidBrowserCookies(ValueError):
    """The supplied cookies cannot be restored within the approved scope."""


class BrowserCookie(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    name: str = Field(max_length=4096)
    value: str = Field(max_length=4096)
    domain: str = Field(min_length=1, max_length=253)
    path: str = Field(min_length=1, max_length=1024)
    secure: bool
    httpOnly: bool
    sameSite: Literal["unspecified", "no_restriction", "lax", "strict"]
    expirationDate: FiniteFloat | None = None


def cookie_state(seed_url: str, cookies: list[BrowserCookie], now: float) -> dict[str, Any]:
    url = urlsplit(seed_url)
    host = url.hostname

    if url.scheme != "https" or not host or url.username is not None or url.fragment:
        raise InvalidBrowserCookies

    if url.port not in (None, 443):
        raise InvalidBrowserCookies

    try:
        ip_address(host)
    except ValueError:
        pass
    else:
        raise InvalidBrowserCookies

    if not cookies or len(cookies) > 32:
        raise InvalidBrowserCookies

    state: list[dict[str, Any]] = []
    names_and_paths: set[tuple[str, str]] = set()

    for cookie in cookies:
        expiry = cookie.expirationDate
        identity = (cookie.name, cookie.path)

        if (
            cookie.domain.lower().removeprefix(".") != host
            or not cookie.path.startswith("/")
            or identity in names_and_paths
            or (expiry is not None and expiry <= now)
            or (cookie.sameSite == "no_restriction" and not cookie.secure)
        ):
            raise InvalidBrowserCookies

        names_and_paths.add(identity)
        item = {
            "name": cookie.name,
            "value": cookie.value,
            "domain": host,
            "path": cookie.path,
            "expires": expiry if expiry is not None else -1,
            "httpOnly": cookie.httpOnly,
            "secure": True,
        }

        if cookie.sameSite != "unspecified":
            item["sameSite"] = {
                "no_restriction": "None",
                "lax": "Lax",
                "strict": "Strict",
            }[cookie.sameSite]

        state.append(item)

    return {"cookies": sorted(state, key=lambda item: (item["name"], item["path"]))}
