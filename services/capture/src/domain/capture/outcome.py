OUTCOME_CAPTURED = "CAPTURED"
OUTCOME_AUTH_BLOCKED = "AUTH_BLOCKED"
OUTCOME_UNSUPPORTED_CONTENT = "UNSUPPORTED_CONTENT"
OUTCOME_PARTIAL_CAPTURE = "PARTIAL_CAPTURE"
OUTCOME_CAPTURE_FAILED = "CAPTURE_FAILED"

INDEXABLE_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})


def classify_capture_outcome(
    content_type: str | None,
    missing_resources: tuple[str, ...],
) -> str:
    if content_type is not None:
        media_type = content_type.split(";", 1)[0].strip().lower()

        if media_type not in INDEXABLE_CONTENT_TYPES:
            return OUTCOME_UNSUPPORTED_CONTENT

    if missing_resources:
        return OUTCOME_PARTIAL_CAPTURE

    return OUTCOME_CAPTURED
