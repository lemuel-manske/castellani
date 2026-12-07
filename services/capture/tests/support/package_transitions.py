from dataclasses import replace

from domain.capture import (
    CompensatedPackage,
    CompensatingPackage,
    Package,
    PendingPackage,
    PreparedPackage,
    PublishedPackage,
)
from domain.capture.package import ArchivePublicationStore


async def prepare_package(
    store: ArchivePublicationStore, pending: PendingPackage, prepared: PreparedPackage
) -> None:
    claim = replace(
        pending,
        archive_id=prepared.archive_id,
        manifest_digest=prepared.manifest_digest,
        lease_owner=prepared.lease_owner,
    )
    await store.prepare(Package.of(claim), prepared.artifact, prepared.occurred_at)


async def publish_package(store: ArchivePublicationStore, published: PublishedPackage) -> None:
    await store.accept_publication(
        published.archive_id,
        published.package_digest,
        published.decision_version,
        published.correlation_id,
        published.occurred_at,
    )


async def compensate_package(
    store: ArchivePublicationStore, compensating: CompensatingPackage
) -> None:
    await store.begin_compensation(
        compensating.archive_id,
        compensating.decision_version,
        compensating.reason_code,
        compensating.correlation_id,
        compensating.occurred_at,
    )


async def complete_compensation(
    store: ArchivePublicationStore, compensated: CompensatedPackage
) -> None:
    await store.complete_compensation(compensated.archive_id, compensated.decision_version)
