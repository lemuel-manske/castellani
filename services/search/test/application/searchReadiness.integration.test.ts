import { createHash, randomUUID } from "node:crypto";
import { expect, it } from "vitest";

import { CRAWL_COMPLETED_EVENT } from "../../src/domain/index.js";

import { readyMessageId } from "../../src/application/searchReadiness.js";

import { bufferJSON } from "../../src/utils/index.js";

import { createCapturedPageFixture } from "../support/fixtures.js";
import {
  application,
  dynamodb,
  nextPublicationEvent,
  rabbitmq,
  s3,
  setupIntegrationEnvironment,
} from "../support/integrationEnvironment.js";

setupIntegrationEnvironment(["dynamodb", "opensearch", "rabbitmq", "s3"]);

it("records SearchReady when replay publication precedes the decision", async () => {
  const token = randomUUID().replaceAll("-", "");
  const archiveId = `replay-first-${token}`;
  const snapshotId = `replay-first-snapshot-${token}`;
  const manifestDigest = `manifest-${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  await application.processPageCaptured(fixture.event);

  await dynamodb.manifestLedger.record(
    {
      archiveId,
      manifestDigest,
      collectionId: `collection-${token}`,
      snapshotIds: [snapshotId],
    },
    `manifest-message-${token}`,
  );

  const identity = {
    archiveId,
    decisionVersion: 1,
    packageDigest: `package-${token}`,
  };

  const replay = {
    type: "ArchivePublished",
    version: 1,
    messageId: `replay-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await application.processPublicationEvent(replay);

  const decision = {
    type: "ArchivePublicationDecided",
    version: 1,
    messageId: `decision-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await application.processPublicationEvent(decision);

  const entry = await dynamodb.getOutboxEntry(
    readyMessageId({ archiveId, decisionVersion: 1, manifestDigest }),
  );

  expect({
    type: entry?.type,
    correlationId: entry?.correlationId,
    state: entry?.state,
    payload: JSON.parse(String(entry?.envelope)).payload,
  }).toEqual({
    type: "SearchReady",
    correlationId: archiveId,
    state: "PENDING",
    payload: {
      archiveId,
      decisionVersion: 1,
      manifestDigest,
    },
  });
});

it("records SearchReady when publication precedes manifest completion", async () => {
  const token = randomUUID().replaceAll("-", "");
  const archiveId = `publication-first-${token}`;
  const snapshotId = `publication-first-snapshot-${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  const identity = {
    archiveId,
    decisionVersion: 1,
    packageDigest: `package-${token}`,
  };

  const decision = {
    type: "ArchivePublicationDecided",
    version: 1,
    messageId: `decision-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await application.processPublicationEvent(decision);

  const replay = {
    type: "ArchivePublished",
    version: 1,
    messageId: `replay-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await application.processPublicationEvent(replay);

  const manifest = {
    schemaVersion: 1,
    archiveId,
    collectionId: `collection-${token}`,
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

  const crawlCompleted = {
    type: CRAWL_COMPLETED_EVENT,
    version: 1,
    messageId: `crawl-completed-${token}`,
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
  } as const;

  await rabbitmq.publishPublication(crawlCompleted, CRAWL_COMPLETED_EVENT);

  await expect(nextPublicationEvent()).resolves.toMatchObject({
    type: CRAWL_COMPLETED_EVENT,
    payload: { archiveId, manifestDigest },
  });

  const entry = await dynamodb.getOutboxEntry(
    readyMessageId({ archiveId, decisionVersion: 1, manifestDigest }),
  );

  expect({
    type: entry?.type,
    correlationId: entry?.correlationId,
    state: entry?.state,
    payload: JSON.parse(String(entry?.envelope)).payload,
  }).toEqual({
    type: "SearchReady",
    correlationId: archiveId,
    state: "PENDING",
    payload: {
      archiveId,
      decisionVersion: 1,
      manifestDigest,
    },
  });
});
