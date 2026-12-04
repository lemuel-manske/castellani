from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from domain.capture import PageCapture


class LeaseLostError(RuntimeError):
    """Raised when a worker can no longer prove ownership of its execution leases."""


class CaptureRunner(ABC):
    @abstractmethod
    async def __call__(self, archive_id: str, url_key: str) -> bool: ...


@dataclass(frozen=True)
class CaptureArtifact:
    """Browser execution output and its attempt-local WARC files."""

    capture: PageCapture
    blocked_urls: tuple[str, ...]
    warc_files: tuple[Path, ...]
