from datetime import UTC, datetime


def fromtimestamp(at: float) -> datetime:
    return datetime.fromtimestamp(at, UTC)
