from urllib.parse import urlsplit

from crawler.consts import HTTPS_SCHEME, SCHEME_TO_PORT

type Origin = tuple[str, str | None, int | None]


def origin(url: str) -> Origin:
    parsed = urlsplit(url)
    default_port = SCHEME_TO_PORT.get(parsed.scheme)
    default_port = default_port if parsed.scheme == HTTPS_SCHEME else None
    port = parsed.port or default_port

    return parsed.scheme, parsed.hostname, port
