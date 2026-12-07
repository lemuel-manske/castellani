from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from ..roles import ValueObject
from .task import ClaimedTask

OUTCOME_CAPTURED = "CAPTURED"
OUTCOME_AUTH_BLOCKED = "AUTH_BLOCKED"
OUTCOME_UNSUPPORTED_CONTENT = "UNSUPPORTED_CONTENT"
OUTCOME_PARTIAL_CAPTURE = "PARTIAL_CAPTURE"
OUTCOME_CAPTURE_FAILED = "CAPTURE_FAILED"

INDEXABLE_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})


def new_snapshot_id() -> str:
    """Create the immutable identity of one successfully captured page snapshot."""

    return str(uuid4())


@dataclass(frozen=True)
class PageCapture(ValueObject):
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
class ArtifactReference(ValueObject):
    """Immutable reference to a persisted capture artifact."""

    bucket: str
    key: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class CaptureOutcome(ValueObject):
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
        content_type = self.capture.content_type
        missing_resources = self.missing_resources

        if content_type is not None:
            media_type = content_type.split(";", 1)[0].strip().lower()

            if media_type not in INDEXABLE_CONTENT_TYPES:
                return OUTCOME_UNSUPPORTED_CONTENT

        if missing_resources:
            return OUTCOME_PARTIAL_CAPTURE

        return OUTCOME_CAPTURED


class CaptureAttemptStore(ABC):
    @abstractmethod
    async def new_attempt(self, claim: ClaimedTask) -> Path: ...

    @abstractmethod
    async def persist_attempt(
        self,
        claim: ClaimedTask,
        directory: Path,
        snapshot_id: str,
        warc_files: tuple[Path, ...],
    ) -> tuple[ArtifactReference, ...]: ...

    @abstractmethod
    async def discard_attempt(self, claim: ClaimedTask, directory: Path) -> None: ...

    @abstractmethod
    async def commit_attempt(self, claim: ClaimedTask, directory: Path) -> None: ...
