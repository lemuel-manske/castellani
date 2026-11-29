import { createHash, randomUUID } from "node:crypto";
import { expect, it } from "vitest";

import { SEARCH_INDEX_NAME } from "../../src/adapters/search/opensearch.js";

import {
  CRAWL_COMPLETED_EVENT,
  INDEXING_CLAIM_STATUS,
  INDEXING_OUTCOME,
  INDEXING_REASON_CODE,
} from "../../src/domain/index.js";

import { createCapturedPageFixture } from "../support/fixtures.js";
import {
  application,
  dynamodb,
  nextPublicationEvent,
  opensearch,
  rabbitmq,
  s3,
  searchIndex,
  setupIntegrationEnvironment,
} from "../support/integrationEnvironment.js";

import { indexingCompletedMessageId } from "../../src/application/searchReadiness.js";

import { bufferJSON } from "../../src/utils/index.js";

setupIntegrationEnvironment(["dynamodb", "opensearch", "rabbitmq", "s3"]);

it("indexes the snapshots described by a CrawlCompleted manifest delivered through RabbitMQ", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `crawl-completed-${token}`;
  const snapshotId = `manifest-snapshot-${token}`;
  const collectionId = `collection-${token}`;
  const content = `Manifest indexed content ${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
    body: `<html><head><title>${content}</title></head><body><h1>${content}</h1></body></html>`,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  const manifest = {
    schemaVersion: 1,
    archiveId,
    collectionId,
    normalizerVersion: "v1",
    seedUrl: fixture.event.payload.url,
    createdAt: "2026-11-22T10:00:00.000Z",
    snapshots: [
      {
        snapshotId,
        urlKey: fixture.event.payload.urlKey,
        url: fixture.event.payload.url,
        finalUrl: fixture.event.payload.finalUrl,
        redirectChain: fixture.event.payload.redirectChain,
        capturedAt: fixture.event.payload.capturedAt,
        warcArtifacts: fixture.event.payload.warcArtifacts,
      },
    ],
    failedPages: [],
  };

  const manifestBytes = bufferJSON(manifest);

  const manifestDigest = createHash("sha256")
    .update(manifestBytes)
    .digest("hex");

  const manifestKey = `${archiveId}/manifest.json`;

  await s3.putObject(manifestBytes, manifestKey);

  await opensearch.client.indices.putSettings({
    index: SEARCH_INDEX_NAME,
    body: { index: { refresh_interval: "2s" } },
  });

  await rabbitmq.publishPublication(
    {
      type: CRAWL_COMPLETED_EVENT,
      version: 1,
      messageId: `crawl-completed-message-${token}`,
      correlationId: archiveId,
      occurredAt: manifest.createdAt,
      payload: {
        archiveId,
        manifestDigest,
        manifest: {
          bucket: s3.bucketName,
          key: manifestKey,
          sha256: manifestDigest,
          sizeBytes: manifestBytes.byteLength,
        },
        seedSucceeded: true,
        capturedCount: manifest.snapshots.length,
        failedCount: 0,
      },
    },
    CRAWL_COMPLETED_EVENT,
  );

  const event = await nextPublicationEvent();

  expect(event).toMatchObject({
    type: CRAWL_COMPLETED_EVENT,
    payload: {
      archiveId,
      manifestDigest,
    },
  });

  expect(
    await dynamodb.manifestLedger.contains(archiveId, snapshotId, collectionId),
  ).toBe(true);

  expect(await dynamodb.getManifestMetadata(archiveId)).toMatchObject({
    manifestDigest,
    collectionId,
    processedMessageIds: [event.messageId],
  });

  const completionEntry = await dynamodb.getOutboxEntry(
    indexingCompletedMessageId(manifestDigest),
  );

  expect(completionEntry).toMatchObject({
    type: "SearchIndexingCompleted",
    correlationId: archiveId,
  });

  expect(completionEntry?.envelope).toMatchObject({
    type: "SearchIndexingCompleted",
    payload: {
      archiveId,
      manifestDigest,
      expected: 1,
      indexed: 1,
      failed: 0,
      unsupported: 0,
    },
  });

  await expect(
    dynamodb.manifestLedger.record(
      {
        archiveId,
        manifestDigest,
        collectionId,
        snapshotIds: [snapshotId, `extra-${snapshotId}`],
      },
      event.messageId,
    ),
  ).rejects.toThrow("archive manifest changed concurrently");

  const indexingEntry = await dynamodb.getIndexingEntry(snapshotId);

  expect(indexingEntry).toMatchObject({
    archiveId,
    snapshotId,
    outcome: INDEXING_OUTCOME.INDEXED,
    attempts: 1,
  });

  const indexed = await searchIndex.search({ text: token }, 10);

  await opensearch.client.indices.putSettings({
    index: SEARCH_INDEX_NAME,
    body: { index: { refresh_interval: "1s" } },
  });

  expect(indexed.candidates).toMatchObject([
    {
      document: {
        archiveId,
        snapshotId,
        url: fixture.event.payload.url,
        finalUrl: fixture.event.payload.finalUrl,
        title: content,
      },
    },
  ]);

  expect(indexed.nextCursor).toBeNull();
});

it("publishes terminal indexing failure reasons with completion", async () => {
  const token = randomUUID().replaceAll("-", "");
  const archiveId = `indexing-failure-${token}`;
  const snapshotId = `failed-snapshot-${token}`;
  const collectionId = `collection-${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
  });

  const claim = await dynamodb.ledger.claim(
    archiveId,
    snapshotId,
    `failed-claim-${token}`,
    60,
    5,
  );

   if (claim.status !== INDEXING_CLAIM_STATUS.CLAIMED) {
     throw new Error("expected to claim the failed snapshot");
   }

  await dynamodb.ledger.complete(
    claim.claim,
    INDEXING_OUTCOME.FAILED,
    INDEXING_REASON_CODE.ATTEMPTS_EXHAUSTED,
  );

  const manifest = {
    schemaVersion: 1,
    archiveId,
    collectionId,
    normalizerVersion: "v1",
    seedUrl: fixture.event.payload.url,
    createdAt: fixture.event.occurredAt,
    snapshots: [
      {
        snapshotId,
        urlKey: fixture.event.payload.urlKey,
        url: fixture.event.payload.url,
        finalUrl: fixture.event.payload.finalUrl,
        capturedAt: fixture.event.payload.capturedAt,
        warcArtifacts: fixture.event.payload.warcArtifacts,
      },
    ],
    failedPages: [],
  };

  const manifestBytes = bufferJSON(manifest);
  const manifestDigest = createHash("sha256")
    .update(manifestBytes)
    .digest("hex");
  const manifestKey = `${archiveId}/manifest.json`;

  await s3.putObject(manifestBytes, manifestKey);

  await application.processCrawlCompleted({
    type: CRAWL_COMPLETED_EVENT,
    version: 1,
    messageId: `failure-crawl-completed-${token}`,
    correlationId: archiveId,
    occurredAt: manifest.createdAt,
    payload: {
      archiveId,
      manifestDigest,
      manifest: {
        bucket: s3.bucketName,
        key: manifestKey,
        sha256: manifestDigest,
        sizeBytes: manifestBytes.byteLength,
      },
      seedSucceeded: true,
      capturedCount: 1,
      failedCount: 0,
    },
  });

  const completionEntry = await dynamodb.getOutboxEntry(
    indexingCompletedMessageId(manifestDigest),
  );

  expect(completionEntry?.envelope).toMatchObject({
    type: "SearchIndexingCompleted",
    payload: {
      archiveId,
      manifestDigest,
      expected: 1,
      indexed: 0,
      failed: 1,
      unsupported: 0,
      failureReasons: [INDEXING_REASON_CODE.ATTEMPTS_EXHAUSTED],
    },
  });
});

it("records the manifest before a busy indexing lease blocks reconciliation", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `busy-indexing-${token}`;
  const snapshotId = `busy-indexing-snapshot-${token}`;
  const collectionId = `busy-indexing-collection-${token}`;
  const content = `Busy indexing content ${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
    body: `<html><head><title>${content}</title></head><body><h1>${content}</h1></body></html>`,
  });

  const manifest = {
    schemaVersion: 1,
    archiveId,
    collectionId,
    normalizerVersion: "v1",
    seedUrl: fixture.event.payload.url,
    createdAt: fixture.event.occurredAt,
    snapshots: [
      {
        snapshotId,
        urlKey: fixture.event.payload.urlKey,
        url: fixture.event.payload.url,
        finalUrl: fixture.event.payload.finalUrl,
        redirectChain: fixture.event.payload.redirectChain,
        capturedAt: fixture.event.payload.capturedAt,
        warcArtifacts: fixture.event.payload.warcArtifacts,
      },
    ],
    failedPages: [],
  };

  const manifestBytes = bufferJSON(manifest);

  const manifestDigest = createHash("sha256")
    .update(manifestBytes)
    .digest("hex");

  const manifestKey = `${archiveId}/manifest.json`;

  await s3.putObject(manifestBytes, manifestKey);

  const claim = await dynamodb.ledger.claim(
    archiveId,
    snapshotId,
    `busy-claim-${token}`,
    60,
    5,
  );

  expect(claim.status).toBe(INDEXING_CLAIM_STATUS.CLAIMED);

  await expect(
    application.processCrawlCompleted({
      type: CRAWL_COMPLETED_EVENT,
      version: 1,
      messageId: `busy-crawl-completed-${token}`,
      correlationId: archiveId,
      occurredAt: manifest.createdAt,
      payload: {
        archiveId,
        manifestDigest,
        manifest: {
          bucket: s3.bucketName,
          key: manifestKey,
          sha256: manifestDigest,
          sizeBytes: manifestBytes.byteLength,
        },
        seedSucceeded: true,
        capturedCount: manifest.snapshots.length,
        failedCount: 0,
      },
    }),
  ).rejects.toThrow("archive manifest indexing is not complete");

  expect(
    await dynamodb.manifestLedger.contains(archiveId, snapshotId, collectionId),
  ).toBe(true);

  if (claim.status === INDEXING_CLAIM_STATUS.CLAIMED) {
    await dynamodb.ledger.release(claim.claim, "test cleanup");
  }
});
