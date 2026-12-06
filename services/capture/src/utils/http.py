from datetime import UTC, datetime
from email.utils import format_datetime


class InvalidRange(ValueError):
    """
    Raised when the range is not satisfiable.
    """


def desserialize_etag(value: str) -> str:
    return value.removeprefix("W/").strip('"')


def serialize_last_modified(value: datetime) -> str:
    """
    Converts a datetime to an HTTP Last-Modified header value in RFC 1123 format.
    """

    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    else:
        value = value.astimezone(UTC)

    return format_datetime(value, usegmt=True)


def desserialize_range(header: str) -> tuple[int, int | None]:
    """
    Parses a Range header and returns the start and end byte positions.
    """

    if not header.startswith("bytes=") or "," in header:
        raise InvalidRange

    try:
        start_text, end_text = header[6:].split("-", 1)

        if not start_text:
            suffix_length = int(end_text)

            if suffix_length < 1:
                raise InvalidRange

            return 0, None

        start = int(start_text)
        end = int(end_text) if end_text else None
    except ValueError as error:
        raise InvalidRange from error

    if start < 0 or (end is not None and end < start):
        raise InvalidRange

    return start, end
