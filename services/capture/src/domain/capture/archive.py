from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Final, Literal

from ..roles import AggregateRoot, DomainEvent, ValueObject
from .archive_id import ArchiveID
from .manifest_id import CrawlManifestID
from .wacz_artifact_id import WACZArtifactID

ARCHIVE_CRAWLING: Final = "CRAWLING"
ARCHIVE_CRAWL_COMPLETED: Final = "CRAWL_COMPLETED"
ARCHIVE_WACZ_PREPARED: Final = "WACZ_PREPARED"
ARCHIVE_ACCEPTED: Final = "ACCEPTED"
ARCHIVE_COMPENSATING: Final = "COMPENSATING"
ARCHIVE_COMPENSATED: Final = "COMPENSATED"

ACCEPT_KIND: Final = "ACCEPT"
COMPENSATE_KIND: Final = "COMPENSATE"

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


class PreparationLeaseLost(RuntimeError):
    """Raised when preparation ownership expires or is lost."""


@dataclass(frozen=True)
class PreparationLease(ValueObject):
    """Exclusive preparation ownership; expires_at is timezone-aware UTC."""

    archive_id: ArchiveID

    token: str
    expires_at: datetime


@dataclass(frozen=True)
class ArchiveDecision(ValueObject):
    kind: ArchiveDecisionKind

    occurred_at: datetime

    version: int = 1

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
class CrawlCompleted(DomainEvent):
    archive_id: ArchiveID

    manifest_id: CrawlManifestID

    revision: int


@dataclass(frozen=True)
class WACZPrepared(DomainEvent):
    archive_id: ArchiveID

    artifact_id: WACZArtifactID
    manifest_id: CrawlManifestID

    digest: str
    revision: int


@dataclass(frozen=True)
class ArchiveAccepted(DomainEvent):
    archive_id: ArchiveID

    digest: str

    occurred_at: datetime

    decision_version: int
    revision: int


@dataclass(frozen=True)
class ArchiveCompensated(DomainEvent):
    archive_id: ArchiveID

    decision_version: int
    revision: int


type ArchiveEvent = CrawlCompleted | WACZPrepared | ArchiveAccepted | ArchiveCompensated


@dataclass(frozen=True)
class Archive(AggregateRoot):
    id_: ArchiveID

    state: ArchiveState = ARCHIVE_CRAWLING

    manifest_id: CrawlManifestID | None = None
    wacz_artifact_id: WACZArtifactID | None = None

    package_digest: str | None = None

    decision: ArchiveDecision | None = None

    revision: int = 0

    events: tuple[ArchiveEvent, ...] = field(default=(), compare=False, repr=False)

    def without_events(self) -> Archive:
        """Return a copy with no uncommitted events after a successful save."""
        return replace(self, events=())

    def complete_crawl(self, manifest_id: CrawlManifestID) -> Archive:
        if self.state == ARCHIVE_CRAWL_COMPLETED and self.manifest_id == manifest_id:
            return self

        if self.state != ARCHIVE_CRAWLING:
            raise InvalidArchiveDecision("archive is not crawling")

        return replace(
            self,
            state=ARCHIVE_CRAWL_COMPLETED,
            manifest_id=manifest_id,
            revision=self.revision + 1,
            events=(*self.events, CrawlCompleted(self.id_, manifest_id, self.revision + 1)),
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

        return replace(
            self,
            state=ARCHIVE_WACZ_PREPARED,
            wacz_artifact_id=artifact_id,
            package_digest=package_digest,
            revision=self.revision + 1,
            events=(
                *self.events,
                WACZPrepared(
                    archive_id=self.id_,
                    artifact_id=artifact_id,
                    manifest_id=self.manifest_id,
                    digest=package_digest,
                    revision=self.revision + 1,
                ),
            ),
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
        events = self.events

        if decision.kind == ACCEPT_KIND:
            assert decision.package_digest is not None
            events = (
                *events,
                ArchiveAccepted(
                    archive_id=self.id_,
                    decision_version=decision.version,
                    digest=decision.package_digest,
                    occurred_at=decision.occurred_at,
                    revision=self.revision + 1,
                ),
            )

        return replace(
            self,
            state=state,
            decision=decision,
            revision=self.revision + 1,
            events=events,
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

        return replace(
            self,
            state=ARCHIVE_COMPENSATED,
            revision=self.revision + 1,
            events=(
                *self.events,
                ArchiveCompensated(
                    archive_id=self.id_,
                    decision_version=decision_version,
                    revision=self.revision + 1,
                ),
            ),
        )


class ArchiveStore(ABC):
    @abstractmethod
    async def claim_preparation(self, lease_duration: float) -> PreparationLease | None:
        """
        Atomically claim a completed archive using a fresh token and positive duration.

        Only unleased or expired archives whose manifest succeeded are eligible.

        Return None if none is available.
        """

        ...

    @abstractmethod
    async def renew_preparation(
        self, lease: PreparationLease, lease_duration: float
    ) -> PreparationLease:
        """Extend an unexpired lease owned by this token, or raise PreparationLeaseLost."""

        ...

    @abstractmethod
    async def release_preparation(self, lease: PreparationLease) -> None:
        """Release only this token's lease; tolerate an expired or already released lease."""

        ...

    @abstractmethod
    async def save_prepared(
        self, archive: Archive, lease: PreparationLease, expected_revision: int
    ) -> None:
        """
        Atomically verify lease and revision, save the prepared archive, and enqueue events.

        Compare the token against the current persisted lease and check its current expiry;
        a concurrent renewal does not invalidate an earlier value with the same token.

        Raise PreparationLeaseLost if the lease is expired or no longer owned; otherwise
        ArchiveRevisionConflict if the archive revision has changed.
        """
        ...

    @abstractmethod
    async def get(self, archive_id: ArchiveID) -> Archive | None:
        """Load persisted state without pending events."""

        ...

    @abstractmethod
    async def save(self, archive: Archive, expected_revision: int) -> None:
        """
        Atomically replace an existing archive and enqueue its pending events.

        The saved archive must have revision expected_revision + 1.

        Raise ArchiveRevisionConflict if it no longer matches or does not exist.

        Neither state nor events are persisted if the transaction fails.

        Events are not part of persisted Archive state and must not be returned by get().

        A transition to WACZ_PREPARED must use save_prepared instead.
        """

        ...
