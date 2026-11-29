from domain.capture import (
    OUTCOME_CAPTURED,
    OUTCOME_PARTIAL_CAPTURE,
    OUTCOME_UNSUPPORTED_CONTENT,
    classify_capture_outcome,
)


def test_classify_capture_outcome_flags_unsupported_content() -> None:
    assert classify_capture_outcome("application/pdf", ()) == OUTCOME_UNSUPPORTED_CONTENT


def test_classify_capture_outcome_flags_plain_text_as_unsupported() -> None:
    assert classify_capture_outcome("text/plain", ()) == OUTCOME_UNSUPPORTED_CONTENT


def test_classify_capture_outcome_flags_partial_capture() -> None:
    missing = "https://example.org/missing.css"

    assert (
        classify_capture_outcome("text/html; charset=utf-8", (missing,)) == OUTCOME_PARTIAL_CAPTURE
    )


def test_classify_capture_outcome_classifies_a_complete_capture() -> None:
    assert classify_capture_outcome("text/html", ()) == OUTCOME_CAPTURED
