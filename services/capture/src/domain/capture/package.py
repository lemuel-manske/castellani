from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from utils.fn import noop

from ..roles import DomainState, Entity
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
class PackageState(DomainState):
    archive_id: str

    def prepare(self, artifact: ArtifactReference, occurred_at: float) -> PreparedPackage:
        noop(artifact, occurred_at)

        raise PackageCommitRejected(f"cannot prepare a package in {type(self).__name__}")

    def publish(
        self,
        *,
        package_digest: str,
        decision_version: int,
        correlation_id: str,
        occurred_at: float,
    ) -> PublishedPackage:
        noop(package_digest, decision_version, correlation_id, occurred_at)

        raise InvalidArchiveDecision(f"cannot publish a package in {type(self).__name__}")

    def compensate(
        self,
        *,
        decision_version: int,
        reason_code: str,
        correlation_id: str,
        occurred_at: float,
    ) -> CompensatingPackage:
        return CompensatingPackage(
            archive_id=self.archive_id,
            correlation_id=correlation_id,
            decision_version=decision_version,
            reason_code=reason_code,
            occurred_at=occurred_at,
        )

    def complete(self) -> CompensatedPackage:
        raise InvalidArchiveDecision(f"cannot complete package cleanup in {type(self).__name__}")


@dataclass(frozen=True)
class UnpreparedPackage(PackageState):
    pass


@dataclass(frozen=True)
class PendingPackage(PackageState):
    """A committed crawl manifest awaiting WACZ packaging."""

    manifest_key: str
    manifest_digest: str
    closed_at: float
    lease_owner: str

    def prepare(self, artifact: ArtifactReference, occurred_at: float) -> PreparedPackage:
        if not self.lease_owner:
            raise PackageCommitRejected("package preparation requires an owner")

        return PreparedPackage(
            archive_id=self.archive_id,
            artifact=artifact,
            manifest_digest=self.manifest_digest,
            occurred_at=occurred_at,
            lease_owner=self.lease_owner,
        )


@dataclass(frozen=True)
class PreparedPackage(PackageState):
    """The immutable package that satisfies a pending crawl."""

    artifact: ArtifactReference
    manifest_digest: str
    occurred_at: float
    lease_owner: str

    def matches_preparation(self, package_digest: str, manifest_digest: str) -> bool:
        return self.artifact.sha256 == package_digest and self.manifest_digest == manifest_digest

    def publish(
        self,
        *,
        package_digest: str,
        decision_version: int,
        correlation_id: str,
        occurred_at: float,
    ) -> PublishedPackage:
        if package_digest != self.artifact.sha256:
            raise InvalidArchiveDecision("publication decision conflicts with local package facts")

        return PublishedPackage(
            archive_id=self.archive_id,
            correlation_id=correlation_id,
            decision_version=decision_version,
            package_digest=package_digest,
            occurred_at=occurred_at,
        )


@dataclass(frozen=True)
class PublishedPackage(PackageState):
    correlation_id: str
    decision_version: int
    package_digest: str
    occurred_at: float

    def revise(
        self,
        *,
        package_digest: str,
        decision_version: int,
        correlation_id: str,
        occurred_at: float,
    ) -> PublishedPackage:
        if package_digest != self.package_digest:
            raise InvalidArchiveDecision("publication conflicts with the published package")

        if decision_version < self.decision_version:
            raise InvalidArchiveDecision("publication decision version cannot decrease")

        if decision_version == self.decision_version:
            return self

        return replace(
            self,
            correlation_id=correlation_id,
            decision_version=decision_version,
            occurred_at=occurred_at,
        )

    def compensate(
        self,
        *,
        decision_version: int,
        reason_code: str,
        correlation_id: str,
        occurred_at: float,
    ) -> CompensatingPackage:
        raise InvalidArchiveDecision("compensation cannot replace publication")


@dataclass(frozen=True)
class CompensatingPackage(PackageState):
    correlation_id: str
    decision_version: int
    reason_code: str
    occurred_at: float

    def compensate(
        self,
        *,
        decision_version: int,
        reason_code: str,
        correlation_id: str,
        occurred_at: float,
    ) -> CompensatingPackage:
        if decision_version < self.decision_version:
            raise InvalidArchiveDecision("compensation decision version cannot decrease")

        if decision_version == self.decision_version:
            return self

        return super().compensate(
            decision_version=decision_version,
            reason_code=reason_code,
            correlation_id=correlation_id,
            occurred_at=occurred_at,
        )

    def complete(self) -> CompensatedPackage:
        return CompensatedPackage(
            archive_id=self.archive_id,
            correlation_id=self.correlation_id,
            decision_version=self.decision_version,
            reason_code=self.reason_code,
            occurred_at=self.occurred_at,
        )


@dataclass(frozen=True)
class CompensatedPackage(CompensatingPackage):
    def complete(self) -> CompensatedPackage:
        return self


@dataclass
class Package(Entity):
    archive_id: str

    state: PackageState = field(init=False)

    def __post_init__(self) -> None:
        self.state = UnpreparedPackage(self.archive_id)

    @classmethod
    def of(cls, state: PackageState) -> Package:
        package = cls(state.archive_id)
        package.state = state

        return package

    def ensure_pending(self) -> PendingPackage:
        if not isinstance(self.state, PendingPackage):
            raise PackageCommitRejected("package is not pending preparation")

        return self.state

    def prepare(self, artifact: ArtifactReference, occurred_at: float) -> PreparedPackage:
        prepared = self.state.prepare(artifact, occurred_at)

        self.state = prepared

        return prepared

    def publish(
        self,
        *,
        package_digest: str,
        decision_version: int,
        correlation_id: str,
        occurred_at: float,
    ) -> PublishedPackage:
        published = self.state.publish(
            package_digest=package_digest,
            decision_version=decision_version,
            correlation_id=correlation_id,
            occurred_at=occurred_at,
        )
        self.state = published

        return published

    def compensate(
        self,
        *,
        decision_version: int,
        reason_code: str,
        correlation_id: str,
        occurred_at: float,
    ) -> CompensatingPackage:
        compensating = self.state.compensate(
            decision_version=decision_version,
            reason_code=reason_code,
            correlation_id=correlation_id,
            occurred_at=occurred_at,
        )
        self.state = compensating

        return compensating

    def complete(self) -> CompensatedPackage:
        compensated = self.state.complete()

        self.state = compensated

        return compensated


class ArchivePublicationStore(ABC):
    @abstractmethod
    async def claim_package(self, lease_duration: float) -> Package | None: ...

    @abstractmethod
    async def release_package(self, package: Package) -> None: ...

    @abstractmethod
    async def prepare(
        self, package: Package, artifact: ArtifactReference, occurred_at: float
    ) -> None: ...

    @abstractmethod
    async def accept_publication(
        self,
        archive_id: str,
        package_digest: str,
        decision_version: int,
        correlation_id: str,
        occurred_at: float,
    ) -> None: ...

    @abstractmethod
    async def begin_compensation(
        self,
        archive_id: str,
        decision_version: int,
        reason_code: str,
        correlation_id: str,
        occurred_at: float,
    ) -> None: ...

    @abstractmethod
    async def complete_compensation(self, archive_id: str, decision_version: int) -> None: ...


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
