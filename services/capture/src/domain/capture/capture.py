from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from .outcome import classify_capture_outcome


def new_snapshot_id() -> str:
    """Create the immutable identity of one successfully captured page snapshot."""
    return str(uuid4())


@dataclass(frozen=True)
class PageCapture:
    """The domain-relevant facts and discoveries from capturing one page."""

    requested_url: str
    final_url: str
    redirect_chain: tuple[str, ...]
    status_code: int | None
    content_type: str | None
    title: str
    captured_at: datetime
    discovered_urls: tuple[str, ...]


@dataclass(frozen=True)
class ArtifactReference:
    """Immutable reference to a persisted capture artifact."""

    bucket: str
    key: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class CaptureOutcome:
    """A successful page capture tied to the fenced task attempt that produced it."""

    archive_id: str
    url_key: str
    attempt_id: str
    fence: int
    snapshot_id: str
    capture: PageCapture
    warc_artifacts: tuple[ArtifactReference, ...]
    missing_resources: tuple[str, ...] = ()

    @property
    def outcome_code(self) -> str:
        return classify_capture_outcome(self.capture.content_type, self.missing_resources)
