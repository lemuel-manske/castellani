from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from ..roles import AggregateRoot, ValueObject
from .archive_id import ArchiveID
from .manifest_id import CrawlManifestID
from .wacz_artifact_id import WACZArtifactID

ARCHIVE_CRAWLING = "CRAWLING"
ARCHIVE_CRAWL_COMPLETED = "CRAWL_COMPLETED"
ARCHIVE_WACZ_PREPARED = "WACZ_PREPARED"
ARCHIVE_ACCEPTED = "ACCEPTED"
ARCHIVE_COMPENSATING = "COMPENSATING"
ARCHIVE_COMPENSATED = "COMPENSATED"

ACCEPT_KIND = "ACCEPT"
COMPENSATE_KIND = "COMPENSATE"

type ArchiveDecisionKind = Literal["ACCEPT", "COMPENSATE"]

type ArchiveState = Literal[
    "CRAWLING",
    "CRAWL_COMPLETED",
    "WACZ_PREPARED",
    "ACCEPTED",
    "COMPENSATING",
    "COMPENSATED",
]


class InvalidArchiveDecision(ValueError):
    """Raised when a decision conflicts with an archive's lifecycle."""


class ArchiveRevisionConflict(RuntimeError):
    """Raised when an archive has changed since it was loaded."""


@dataclass(frozen=True)
class ArchiveDecision(ValueObject):
    kind: ArchiveDecisionKind

    occurred_at: datetime

    version: int

    package_digest: str | None = None
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if self.version < 1:
            raise ValueError("decision version must be positive")

        if self.kind == ACCEPT_KIND and not self.package_digest:
            raise ValueError("an acceptance decision requires a package digest")

        if self.kind == COMPENSATE_KIND and not self.reason_code:
            raise ValueError("a compensation decision requires a reason code")


@dataclass(frozen=True)
class Archive(AggregateRoot):
    id_: ArchiveID

    state: ArchiveState = ARCHIVE_CRAWLING

    manifest_id: CrawlManifestID | None = None
    wacz_artifact_id: WACZArtifactID | None = None

    package_digest: str | None = None

    decision: ArchiveDecision | None = None

    revision: int = 0

    def complete_crawl(self, manifest_id: CrawlManifestID) -> Archive:
        if self.state == ARCHIVE_CRAWL_COMPLETED and self.manifest_id == manifest_id:
            return self

        if self.state != ARCHIVE_CRAWLING:
            raise InvalidArchiveDecision("archive is not crawling")

        return Archive(
            id_=self.id_,
            state=ARCHIVE_CRAWL_COMPLETED,
            manifest_id=manifest_id,
            revision=self.revision + 1,
        )

    def prepare_wacz(
        self,
        artifact_id: WACZArtifactID,
        package_digest: str,
    ) -> Archive:
        if (
            self.state == ARCHIVE_WACZ_PREPARED
            and self.wacz_artifact_id == artifact_id
            and self.package_digest == package_digest
        ):
            return self

        if self.state != ARCHIVE_CRAWL_COMPLETED or self.manifest_id is None:
            raise InvalidArchiveDecision("archive crawl is not complete")

        return Archive(
            id_=self.id_,
            state=ARCHIVE_WACZ_PREPARED,
            manifest_id=self.manifest_id,
            wacz_artifact_id=artifact_id,
            package_digest=package_digest,
            revision=self.revision + 1,
        )

    def apply_decision(self, decision: ArchiveDecision) -> Archive:
        if self.decision == decision:
            return self

        if self.state != ARCHIVE_WACZ_PREPARED:
            raise InvalidArchiveDecision("archive WACZ is not prepared")

        if self.decision is not None:
            raise InvalidArchiveDecision("archive already has a different decision")

        if decision.kind == ACCEPT_KIND and decision.package_digest != self.package_digest:
            raise InvalidArchiveDecision("acceptance digest does not match the prepared WACZ")

        state = ARCHIVE_ACCEPTED if decision.kind == ACCEPT_KIND else ARCHIVE_COMPENSATING

        return Archive(
            id_=self.id_,
            state=state,
            manifest_id=self.manifest_id,
            wacz_artifact_id=self.wacz_artifact_id,
            package_digest=self.package_digest,
            decision=decision,
            revision=self.revision + 1,
        )

    def complete_compensation(self, decision_version: int) -> Archive:
        if (
            self.decision is None
            or self.decision.kind != COMPENSATE_KIND
            or self.decision.version != decision_version
        ):
            raise InvalidArchiveDecision("compensation does not match the current decision")

        if self.state == ARCHIVE_COMPENSATED:
            return self

        return Archive(
            id_=self.id_,
            state=ARCHIVE_COMPENSATED,
            manifest_id=self.manifest_id,
            wacz_artifact_id=self.wacz_artifact_id,
            package_digest=self.package_digest,
            decision=self.decision,
            revision=self.revision + 1,
        )


class ArchiveStore(ABC):
    @abstractmethod
    async def pending_wacz(self) -> list[ArchiveID]: ...

    @abstractmethod
    async def get(self, archive_id: ArchiveID) -> Archive | None: ...

    @abstractmethod
    async def save(self, archive: Archive, expected_revision: int) -> None:
        """
        Atomically replace an existing archive at expected_revision.

        The saved archive must have revision expected_revision + 1.

        Raise ArchiveRevisionConflict if it no longer matches or does not exist.
        """

        ...
