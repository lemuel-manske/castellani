from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from domain.capture import Address, Task


@dataclass(frozen=True)
class CaptureResult:
    address: Address
    captured_at: datetime
    warc_files: tuple[Path, ...]
    outgoing_links: tuple[str, ...]
    missing_resources: tuple[str, ...] = ()


class PageCapture(ABC):
    @abstractmethod
    async def capture(self, task: Task, directory: Path) -> CaptureResult: ...
