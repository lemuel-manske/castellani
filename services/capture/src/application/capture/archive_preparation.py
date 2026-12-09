import asyncio
import tempfile
import time
from pathlib import Path

from crawler.wacz import create_wacz, validate_wacz

from adapters.serialization import artifact_references
from application.capture.ports.clock import Clock
from domain.capture.manifest import ManifestArtifactsStore
from domain.capture.package import ArchivePublicationStore, PackageArtifactsStore

DEFAULT_LEASE_DURATION = 60.0
DEFAULT_POLL_INTERVAL = 0.5


class ArchivePackager:
    """Builds and commits a WACZ from each committed crawl manifest."""

    def __init__(
        self,
        repository: ArchivePublicationStore,
        artifacts: PackageArtifactsStore,
        manifests: ManifestArtifactsStore,
        root: Path,
        lease_duration: float = DEFAULT_LEASE_DURATION,
        poll_interval: float = DEFAULT_POLL_INTERVAL,
        clock: Clock = time.time,
    ) -> None:
        self.repository = repository
        self.artifacts = artifacts
        self.manifests = manifests

        self.root = root

        self.lease_duration = lease_duration
        self.poll_interval = poll_interval

        self.clock = clock

    async def run(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

        while True:
            try:
                package = await self.repository.claim_package(self.lease_duration)

                if package is None:
                    packages = False

                try:
                    pending = package.ensure_pending()

                    body, manifest_reference = await self.manifests.read_manifest(
                        pending.manifest_key,
                    )

                    if manifest_reference.sha256 != pending.manifest_digest:
                        raise RuntimeError(f"manifest digest mismatch for {pending.archive_id}")

                    references = artifact_references(body, pending.archive_id)

                    with tempfile.TemporaryDirectory(dir=self.root) as directory:
                        root = Path(directory)
                        war_files = [
                            await self.artifacts.download_artifact(
                                reference,
                                root / f"warc-{index}.warc.gz",
                            )
                            for index, reference in enumerate(references)
                        ]

                        package_path = root / "package.wacz"

                        create_wacz(war_files, package_path)
                        validate_wacz(package_path, [path.name for path in war_files])

                        artifact = await self.artifacts.persist_package(
                            package_path,
                            pending.archive_id,
                            pending.manifest_digest,
                        )

                    await self.repository.prepare(
                        package,
                        artifact,
                        self.clock(),
                    )
                except Exception:
                    await self.repository.release_package(package)

                    raise

                packaged = True
            except asyncio.CancelledError:
                raise
            except Exception:
                packaged = False

            if not packaged:
                await asyncio.sleep(self.poll_interval)
