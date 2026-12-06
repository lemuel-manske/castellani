from abc import ABC, abstractmethod
from pathlib import Path

from domain.capture import ArtifactReference, TaskClaim, WACZObject


class ArtifactStore(ABC):
    @abstractmethod
    async def new_attempt(self, claim: TaskClaim) -> Path: ...

    @abstractmethod
    async def persist_attempt(
        self,
        claim: TaskClaim,
        directory: Path,
        snapshot_id: str,
        warc_files: tuple[Path, ...],
    ) -> tuple[ArtifactReference, ...]: ...

    @abstractmethod
    async def discard_attempt(self, claim: TaskClaim, directory: Path) -> None: ...

    @abstractmethod
    async def commit_attempt(self, claim: TaskClaim, directory: Path) -> None: ...


class DecisionArtifacts(ABC):
    @abstractmethod
    async def delete_archive_objects(self, archive_id: str) -> int: ...


class ManifestArtifacts(ABC):
    @abstractmethod
    async def persist_manifest(self, archive_id: str, body: bytes) -> ArtifactReference: ...

    @abstractmethod
    async def read_manifest(
        self,
        key: str,
    ) -> tuple[bytes, ArtifactReference]: ...


class PackageArtifacts(ABC):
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


class WACZArtifacts(ABC):
    @abstractmethod
    async def read_wacz(
        self,
        reference: ArtifactReference,
        range_: tuple[int, int | None] | None,
        fingerprint: str | None = None,
        metadata_only: bool = False,
    ) -> WACZObject: ...
