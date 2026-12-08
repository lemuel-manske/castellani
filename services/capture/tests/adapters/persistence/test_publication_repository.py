import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from support.clock import SimpleClock
from support.fn import claim_outbox_message
from support.package_transitions import (
    compensate_package as do_compensate_package,
)
from support.package_transitions import (
    complete_compensation as do_complete_compensation,
)
from support.package_transitions import (
    prepare_package as do_prepare_package,
)
from support.package_transitions import (
    publish_package as do_publish_package,
)

from application.capture.ports.runtime import CrawlFinalizer
from contracts.messages import (
    ARCHIVE_COMPENSATED_EVENT,
    ARCHIVE_PREPARED_EVENT,
    ARCHIVE_PUBLISHED_EVENT,
)
from domain.capture import (
    URL,
    ArtifactReference,
    CaptureOutcome,
    CompensatingPackage,
    Crawl,
    InvalidArchiveDecision,
    Package,
    PackageCommitRejected,
    PageCapture,
    PendingPackage,
    PreparedPackage,
    PublishedPackage,
    archive_compensated_message_id,
    archive_prepared_message_id,
    archive_published_message_id,
    manifest_key,
)
from domain.capture.crawl import CrawlStarterStore
from domain.capture.outbox import OutboxStore
from domain.capture.package import ArchivePublicationStore
from domain.capture.task import TaskStore

pytestmark = pytest.mark.integration

PACKAGE_ARTIFACT = ArtifactReference(
    bucket="packages",
    key="packages/archive-1.wacz",
    sha256="2" * 64,
    size_bytes=20,
)


async def test_claim_package_returns_the_fenced_pending_package(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    assert package == PendingPackage(
        archive_id="archive-1",
        manifest_key=manifest_key("archive-1", package.manifest_digest),
        manifest_digest=package.manifest_digest,
        closed_at="2027-01-15T08:00:00Z",
        lease_owner="owner-1",
    )


async def test_claim_package_ignores_an_active_lease(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    assert await publication_repository.claim_package(60.0) is None


async def test_claim_package_reclaims_after_the_lease_expires(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    clock: SimpleClock,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    clock.advance(61.0)

    reclaimed = await publication_repository.claim_package(60.0)

    assert reclaimed is not None
    assert reclaimed.ensure_pending() == replace(package, lease_owner="owner-2")


async def test_release_package_makes_the_package_claimable_again(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    await publication_repository.release_package(Package.of(package))

    released = await publication_repository.claim_package(60.0)

    assert released is not None
    assert released.ensure_pending() == replace(package, lease_owner="owner-2")


async def test_prepare_commits_the_package_and_emits_archive_prepared(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    outbox_repository: OutboxStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    await do_prepare_package(
        publication_repository,
        package,
        PreparedPackage(
            archive_id="archive-1",
            artifact=PACKAGE_ARTIFACT,
            manifest_digest=package.manifest_digest,
            occurred_at="2027-01-15T09:00:00Z",
            lease_owner=package.lease_owner,
        ),
    )

    message = await claim_outbox_message(outbox_repository, ARCHIVE_PREPARED_EVENT)

    assert json.loads(message.envelope) == {
        "messageId": archive_prepared_message_id("archive-1", package.manifest_digest),
        "correlationId": "archive-1",
        "type": ARCHIVE_PREPARED_EVENT,
        "version": 1,
        "occurredAt": "2027-01-15T09:00:00Z",
        "payload": {
            "archiveId": "archive-1",
            "package": {
                "bucket": PACKAGE_ARTIFACT.bucket,
                "key": PACKAGE_ARTIFACT.key,
                "sha256": PACKAGE_ARTIFACT.sha256,
                "sizeBytes": PACKAGE_ARTIFACT.size_bytes,
            },
            "packageDigest": PACKAGE_ARTIFACT.sha256,
            "manifestDigest": package.manifest_digest,
        },
    }


async def test_prepare_accepts_a_replay(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )
    prepared = PreparedPackage(
        archive_id="archive-1",
        artifact=PACKAGE_ARTIFACT,
        manifest_digest=package.manifest_digest,
        occurred_at="2027-01-15T09:00:00Z",
        lease_owner=package.lease_owner,
    )

    await do_prepare_package(publication_repository, package, prepared)
    await do_prepare_package(publication_repository, package, prepared)

    assert await publication_repository.claim_package(60.0) is None


async def test_prepare_rejects_a_stale_lease_owner(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    prepared = PreparedPackage(
        archive_id="archive-1",
        artifact=PACKAGE_ARTIFACT,
        manifest_digest=package.manifest_digest,
        occurred_at="2027-01-15T09:00:00Z",
        lease_owner="owner-2",
    )

    with pytest.raises(PackageCommitRejected):
        await do_prepare_package(publication_repository, package, prepared)


async def test_prepare_rejects_a_manifest_other_than_the_claimed_manifest(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    pending = await claim_pending_package(
        crawl_starter, task_repository, manifest_finalizer, publication_repository
    )

    prepared = PreparedPackage(
        archive_id=pending.archive_id,
        artifact=PACKAGE_ARTIFACT,
        manifest_digest="other-manifest",
        occurred_at="2027-01-15T09:00:00Z",
        lease_owner=pending.lease_owner,
    )

    with pytest.raises(PackageCommitRejected):
        await do_prepare_package(publication_repository, pending, prepared)


async def test_accept_publication_emits_archive_published(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
    outbox_repository: OutboxStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    await do_prepare_package(
        publication_repository,
        package,
        PreparedPackage(
            archive_id="archive-1",
            artifact=PACKAGE_ARTIFACT,
            manifest_digest=package.manifest_digest,
            occurred_at="2027-01-15T09:00:00Z",
            lease_owner=package.lease_owner,
        ),
    )

    decision = PublishedPackage(
        archive_id="archive-1",
        correlation_id="coordinator-1",
        decision_version=1,
        package_digest=PACKAGE_ARTIFACT.sha256,
        occurred_at="2027-01-15T10:00:00Z",
    )

    await do_publish_package(publication_repository, decision)

    message = await claim_outbox_message(outbox_repository, ARCHIVE_PUBLISHED_EVENT)

    assert json.loads(message.envelope) == {
        "messageId": archive_published_message_id("archive-1", 1),
        "correlationId": "archive-1",
        "type": ARCHIVE_PUBLISHED_EVENT,
        "version": 1,
        "occurredAt": "2027-01-15T10:00:00Z",
        "payload": {
            "archiveId": "archive-1",
            "decisionVersion": 1,
            "packageDigest": PACKAGE_ARTIFACT.sha256,
        },
    }


async def test_accept_publication_rejects_a_conflicting_digest(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    package = await claim_pending_package(
        crawl_starter,
        task_repository,
        manifest_finalizer,
        publication_repository,
    )

    await do_prepare_package(
        publication_repository,
        package,
        PreparedPackage(
            archive_id="archive-1",
            artifact=PACKAGE_ARTIFACT,
            manifest_digest=package.manifest_digest,
            occurred_at="2027-01-15T09:00:00Z",
            lease_owner=package.lease_owner,
        ),
    )

    await do_publish_package(
        publication_repository,
        PublishedPackage(
            archive_id="archive-1",
            correlation_id="coordinator-1",
            decision_version=1,
            package_digest=PACKAGE_ARTIFACT.sha256,
            occurred_at="2027-01-15T10:00:00Z",
        ),
    )

    with pytest.raises(InvalidArchiveDecision):
        await do_publish_package(
            publication_repository,
            PublishedPackage(
                archive_id="archive-1",
                correlation_id="coordinator-2",
                decision_version=1,
                package_digest="3" * 64,
                occurred_at="2027-01-15T11:00:00Z",
            ),
        )


async def test_publication_replay_and_newer_decisions_keep_monotonic_versions(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> None:
    pending = await claim_pending_package(
        crawl_starter, task_repository, manifest_finalizer, publication_repository
    )

    await do_prepare_package(
        publication_repository,
        pending,
        PreparedPackage(
            archive_id="archive-1",
            artifact=PACKAGE_ARTIFACT,
            manifest_digest=pending.manifest_digest,
            occurred_at="2027-01-15T09:00:00Z",
            lease_owner=pending.lease_owner,
        ),
    )

    published = PublishedPackage(
        archive_id="archive-1",
        correlation_id="archive-1",
        decision_version=1,
        package_digest=PACKAGE_ARTIFACT.sha256,
        occurred_at="2027-01-15T10:00:00Z",
    )

    await do_publish_package(publication_repository, published)
    await do_publish_package(publication_repository, published)
    await do_publish_package(publication_repository, replace(published, decision_version=2))

    with pytest.raises(InvalidArchiveDecision):
        await do_publish_package(publication_repository, published)


async def test_compensation_emits_archive_compensated(
    crawl_starter: CrawlStarterStore,
    publication_repository: ArchivePublicationStore,
    outbox_repository: OutboxStore,
) -> None:
    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    decision = CompensatingPackage(
        archive_id="archive-1",
        correlation_id="coordinator-1",
        decision_version=1,
        reason_code="rejected",
        occurred_at="2027-01-15T10:00:00Z",
    )

    await do_compensate_package(publication_repository, decision)
    await do_complete_compensation(publication_repository, decision.complete())

    message = await claim_outbox_message(outbox_repository, ARCHIVE_COMPENSATED_EVENT)

    assert json.loads(message.envelope) == {
        "messageId": archive_compensated_message_id("archive-1", 1),
        "correlationId": "archive-1",
        "type": ARCHIVE_COMPENSATED_EVENT,
        "version": 1,
        "occurredAt": "2027-01-15T10:00:00Z",
        "payload": {
            "archiveId": "archive-1",
            "decisionVersion": 1,
        },
    }


async def test_compensation_rejects_a_conflicting_publication(
    crawl_starter: CrawlStarterStore,
    publication_repository: ArchivePublicationStore,
) -> None:
    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url="https://example.org/",
            max_depth=1,
            max_pages=10,
        )
    )

    await do_compensate_package(
        publication_repository,
        CompensatingPackage(
            archive_id="archive-1",
            correlation_id="coordinator-1",
            decision_version=1,
            reason_code="rejected",
            occurred_at="2027-01-15T10:00:00Z",
        ),
    )

    with pytest.raises(InvalidArchiveDecision):
        await do_publish_package(
            publication_repository,
            PublishedPackage(
                archive_id="archive-1",
                correlation_id="coordinator-2",
                decision_version=2,
                package_digest=PACKAGE_ARTIFACT.sha256,
                occurred_at="2027-01-15T11:00:00Z",
            ),
        )


async def test_compensation_completion_rejects_an_outdated_version(
    crawl_starter: CrawlStarterStore,
    publication_repository: ArchivePublicationStore,
) -> None:
    await crawl_starter(Crawl("archive-1", "https://example.org/", max_depth=1, max_pages=10))

    first = CompensatingPackage(
        archive_id="archive-1",
        correlation_id="archive-1",
        decision_version=1,
        reason_code="rejected",
        occurred_at="2027-01-15T10:00:00Z",
    )

    await do_compensate_package(publication_repository, first)
    await do_compensate_package(publication_repository, replace(first, decision_version=2))

    with pytest.raises(InvalidArchiveDecision):
        await do_complete_compensation(publication_repository, first.complete())


async def claim_pending_package(
    crawl_starter: CrawlStarterStore,
    task_repository: TaskStore,
    manifest_finalizer: CrawlFinalizer,
    publication_repository: ArchivePublicationStore,
) -> PendingPackage:
    seed_url = "https://example.org/"
    identity = URL.of(seed_url)

    await crawl_starter(
        Crawl(
            archive_id="archive-1",
            seed_url=seed_url,
            max_depth=1,
            max_pages=10,
        )
    )

    claim = await task_repository.claim("archive-1", identity.cannon_url)

    assert claim is not None

    await task_repository.complete(
        claim,
        CaptureOutcome(
            archive_id="archive-1",
            url_key=identity.cannon_url,
            attempt_id=claim.ensure_claimed().attempt_id,
            fence=claim.ensure_claimed().fence,
            snapshot_id="snapshot-1",
            capture=PageCapture(
                requested_url=identity.navigation_url,
                final_url=identity.navigation_url,
                redirect_chain=(),
                status_code=None,
                content_type=None,
                title="",
                captured_at=datetime(2027, 1, 15, 8, tzinfo=UTC),
                discovered_urls=(),
            ),
            warc_artifacts=(
                ArtifactReference(
                    bucket="warcs",
                    key="warcs/seed.warc.gz",
                    sha256="1" * 64,
                    size_bytes=10,
                ),
            ),
        ),
    )

    await manifest_finalizer("archive-1")

    package = await publication_repository.claim_package(60.0)

    assert package is not None

    return package.ensure_pending()
