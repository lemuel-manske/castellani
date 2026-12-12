from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from ..roles import Entity
from .archive_id import ArchiveID
from .attempt_id import CaptureAttemptID
from .page import PageID
from .snapshot_id import SnapshotID
from .url import Address
from .warc_artifact_id import WARCArtifactID


@dataclass(frozen=True)
class Snapshot(Entity):
    id_: SnapshotID

    page_id: PageID
    archive_id: ArchiveID
    capture_attempt_id: CaptureAttemptID

    captured_at: datetime

    # May not be the same Page.address;
    # The final address reached during this capture, after redirects.
    address: Address

    warc_artifact_ids: tuple[WARCArtifactID, ...]

    missing_resources: tuple[str, ...] = ()


class SnapshotStore(ABC):
    @abstractmethod
    async def find_by_page(
        self,
        archive_id: ArchiveID,
        page_id: PageID,
    ) -> Snapshot | None: ...

    @abstractmethod
    async def find(
        self,
        archive_id: ArchiveID,
        snapshot_id: SnapshotID,
    ) -> Snapshot | None: ...
