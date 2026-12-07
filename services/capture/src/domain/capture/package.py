from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from ..roles import Command, DomainState
from .capture import ArtifactReference

PACKAGE_PENDING = "PENDING"
PACKAGE_PREPARING = "PREPARING"
PACKAGE_PREPARED = "PREPARED"

DECISION_PUBLISH = "PUBLISH"
DECISION_COMPENSATE = "COMPENSATE"

REPLAY_READY = "READY"


def archive_prepared_message_id(archive_id: str, manifest_digest: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"archive-prepared:{archive_id}:{manifest_digest}"))


def archive_published_message_id(archive_id: str, decision_version: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"archive-published:{archive_id}:{decision_version}"))


def archive_compensated_message_id(archive_id: str, decision_version: int) -> str:
    return str(uuid5(NAMESPACE_URL, f"archive-compensated:{archive_id}:{decision_version}"))


class InvalidArchiveDecision(ValueError):
    """Raised when a decision conflicts with local durable facts."""


class PackageCommitRejected(RuntimeError):
    """Raised when a package cannot be committed to its run."""


@dataclass(frozen=True)
class PendingPackage(DomainState):
    """A committed crawl manifest awaiting WACZ packaging."""

    archive_id: str
    manifest_key: str
    manifest_digest: str
    closed_at: str
    lease_owner: str

    def verify_prepared(self, prepared: "PreparedPackage") -> None:
        if (
            not self.lease_owner
            or prepared.archive_id != self.archive_id
            or prepared.manifest_digest != self.manifest_digest
            or prepared.lease_owner != self.lease_owner
        ):
            raise PackageCommitRejected("prepared package does not match its preparation claim")


@dataclass(frozen=True)
class PreparedPackage(DomainState):
    """The immutable package that satisfies a pending crawl."""

    archive_id: str
    artifact: ArtifactReference
    manifest_digest: str
    occurred_at: str
    lease_owner: str

    def verify_publication(self, decision: "PublicationDecision") -> None:
        if (
            decision.archive_id != self.archive_id
            or decision.package_digest != self.artifact.sha256
        ):
            raise InvalidArchiveDecision("publication decision conflicts with local package facts")


@dataclass(frozen=True)
class PublicationDecision(Command):
    """A durable Coordinator decision to expose a prepared package."""

    archive_id: str
    correlation_id: str
    decision_version: int
    package_digest: str
    occurred_at: str


@dataclass(frozen=True)
class CompensationDecision(Command):
    """A durable Coordinator decision to abort and clean up a run."""

    archive_id: str
    correlation_id: str
    decision_version: int
    reason_code: str
    occurred_at: str


class ArchivePublicationStore(ABC):
    @abstractmethod
    async def claim_package(self, lease_duration: float) -> PendingPackage | None: ...

    @abstractmethod
    async def release_package(self, pending: PendingPackage) -> None: ...

    @abstractmethod
    async def prepare(self, prepared: PreparedPackage) -> None: ...

    @abstractmethod
    async def accept_publication(self, decision: PublicationDecision) -> None: ...

    @abstractmethod
    async def begin_compensation(self, decision: CompensationDecision) -> None: ...

    @abstractmethod
    async def complete_compensation(self, decision: CompensationDecision) -> None: ...


class PackageArtifactsStore(ABC):
    @abstractmethod
    async def download_artifact(
        self,
        reference: ArtifactReference,
        destination: Path,
    ) -> Path: ...

    @abstractmethod
    async def persist_package(
        self,
        path: Path,
        archive_id: str,
        manifest_digest: str,
    ) -> ArtifactReference: ...


class ArchiveDecisionStore(ABC):
    @abstractmethod
    async def delete_archive_objects(self, archive_id: str) -> int: ...
