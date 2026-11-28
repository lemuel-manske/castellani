import { randomUUID } from "node:crypto";
import { expect, it } from "vitest";

import {
  ARCHIVE_PUBLICATION_DECIDED_EVENT,
  ARCHIVE_PUBLISHED_EVENT,
  INDEXING_OUTCOME,
  PAGE_CAPTURE_STATUS,
} from "../../src/domain/index.js";
import { readyMessageId } from "../../src/application/searchReadiness.js";

import { createCapturedPageFixture } from "../support/fixtures.js";
import {
  application,
  dynamodb,
  nextPublicationEvent,
  opensearch,
  rabbitmq,
  s3,
  setupIntegrationEnvironment,
} from "../support/integrationEnvironment.js";

setupIntegrationEnvironment(["dynamodb", "opensearch", "rabbitmq", "s3"]);

it("keeps indexed snapshots hidden until the matching replay-publication acknowledgement", async () => {
  const token = randomUUID().replaceAll("-", "");

  const snapshotId = `publication-visibility-${token}`;
  const archiveId = `publication-archive-${token}`;
  const collectionId = `publication-collection-${token}`;
  const content = `Publication visibility content ${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
    body: `<html><head><title>${content}</title></head><body><h1>${content}</h1></body></html>`,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  const indexed = await application.processPageCaptured(fixture.event);

  expect(indexed).toEqual({
    status: PAGE_CAPTURE_STATUS.COMPLETED,
    outcome: INDEXING_OUTCOME.INDEXED,
  });

  await dynamodb.manifestLedger.record(
    {
      archiveId,
      manifestDigest: `manifest-${token}`,
      collectionId,
      snapshotIds: [snapshotId],
    },
    `manifest-message-${token}`,
  );

  const identity = {
    archiveId,
    decisionVersion: 1,
    packageDigest: `package-${token}`,
  };

  const decisionEvent = {
    type: ARCHIVE_PUBLICATION_DECIDED_EVENT,
    version: 1,
    messageId: `publication-decision-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await rabbitmq.publishPublication(decisionEvent, decisionEvent.type);

  await expect(nextPublicationEvent()).resolves.toMatchObject({
    type: decisionEvent.type,
    payload: identity,
  });

  await rabbitmq.publishPublication(decisionEvent, decisionEvent.type);

  await expect(nextPublicationEvent()).resolves.toMatchObject({
    messageId: decisionEvent.messageId,
  });

  expect(await dynamodb.getPublicationEntry(archiveId)).toMatchObject({
    processedMessageIds: [decisionEvent.messageId],
  });

  await opensearch.client.indices.refresh();

  const query = {
    text: token,
    collectionId,
    limit: 10,
  };

  const unpublished = await application.searchPublishedDocuments(query);

  expect(unpublished.results).toEqual([]);
  expect(unpublished.nextCursor).toBeNull();

  const acknowledgementEvent = {
    type: ARCHIVE_PUBLISHED_EVENT,
    version: 1,
    messageId: `replay-published-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await rabbitmq.publishPublication(
    acknowledgementEvent,
    acknowledgementEvent.type,
  );

  await expect(nextPublicationEvent()).resolves.toMatchObject({
    type: acknowledgementEvent.type,
    payload: identity,
  });

  const published = await application.searchPublishedDocuments(query);

  expect(published.results).toMatchObject([
    {
      archiveId,
      snapshotId,
      url: fixture.event.payload.url,
      capturedAt: fixture.event.payload.capturedAt,
      title: content,
    },
  ]);

  expect(published.results).toHaveLength(1);

  expect(published.nextCursor).toBeNull();
});

interface PublishedDocument {
  snapshotId: string;
}

async function publishDocument(
  token: string,
  collectionId: string,
  phrase: string,
): Promise<PublishedDocument> {
  const snapshotId = `pagination-snapshot-${token}`;
  const archiveId = `pagination-archive-${token}`;
  const content = `${phrase} document ${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
    body: `<html><head><title>${content}</title></head><body><h1>${content}</h1></body></html>`,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  const indexed = await application.processPageCaptured(fixture.event);

  expect(indexed).toEqual({
    status: PAGE_CAPTURE_STATUS.COMPLETED,
    outcome: INDEXING_OUTCOME.INDEXED,
  });

  await dynamodb.manifestLedger.record(
    {
      archiveId,
      manifestDigest: `manifest-${token}`,
      collectionId,
      snapshotIds: [snapshotId],
    },
    `manifest-message-${token}`,
  );

  const identity = {
    archiveId,
    decisionVersion: 1,
    packageDigest: `package-${token}`,
  };

  const decisionEvent = {
    type: ARCHIVE_PUBLICATION_DECIDED_EVENT,
    version: 1,
    messageId: `publication-decision-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await rabbitmq.publishPublication(decisionEvent, decisionEvent.type);

  await expect(nextPublicationEvent()).resolves.toMatchObject({
    type: decisionEvent.type,
    payload: identity,
  });

  const acknowledgementEvent = {
    type: ARCHIVE_PUBLISHED_EVENT,
    version: 1,
    messageId: `replay-published-${token}`,
    correlationId: archiveId,
    occurredAt: fixture.event.occurredAt,
    payload: identity,
  } as const;

  await rabbitmq.publishPublication(
    acknowledgementEvent,
    acknowledgementEvent.type,
  );

  await expect(nextPublicationEvent()).resolves.toMatchObject({
    type: acknowledgementEvent.type,
    payload: identity,
  });

  const manifestDigest = `manifest-${token}`;

  const readyEntry = await dynamodb.getOutboxEntry(
    readyMessageId({
      archiveId,
      decisionVersion: identity.decisionVersion,
      manifestDigest,
    }),
  );

  expect(readyEntry).toMatchObject({
    type: "SearchReady",
    correlationId: archiveId,
    state: "PENDING",
  });

  expect(JSON.parse(String(readyEntry?.envelope))).toMatchObject({
    type: "SearchReady",
    payload: {
      archiveId,
      decisionVersion: identity.decisionVersion,
      manifestDigest,
    },
  });

  return { snapshotId };
}

it("returns all published documents in the final search reader page", async () => {
  const token = randomUUID().replaceAll("-", "");
  const phrase = `pagination-${token}`;
  const collectionId = `pagination-collection-${token}`;

  const first = await publishDocument(`${token}-1`, collectionId, phrase);
  const second = await publishDocument(`${token}-2`, collectionId, phrase);

  await opensearch.client.indices.refresh();

  const page = await application.searchPublishedDocuments({
    text: phrase,
    collectionId,
    limit: 10,
  });

  const snapshotIds = page.results.map(({ snapshotId }) => snapshotId).sort();

  expect(snapshotIds).toEqual([first.snapshotId, second.snapshotId].sort());
  expect(page.nextCursor).toBeNull();
});

it("resumes pagination after the last result on a partial page", async () => {
  const token = randomUUID().replaceAll("-", "");
  const phrase = `pagination-${token}`;
  const collectionId = `pagination-collection-${token}`;

  const documents = [
    await publishDocument(`${token}-1`, collectionId, phrase),
    await publishDocument(`${token}-2`, collectionId, phrase),
    await publishDocument(`${token}-3`, collectionId, phrase),
  ];

  await opensearch.client.indices.refresh();

  const firstPage = await application.searchPublishedDocuments({
    text: phrase,
    collectionId,
    limit: 2,
  });

  expect(firstPage.results).toHaveLength(2);
  expect(firstPage.nextCursor).not.toBeNull();

  const secondPage = await application.searchPublishedDocuments({
    text: phrase,
    collectionId,
    limit: 2,
    cursor: firstPage.nextCursor ?? undefined,
  });

  const observedIds = [
    ...firstPage.results.map(({ snapshotId }) => snapshotId),
    ...secondPage.results.map(({ snapshotId }) => snapshotId),
  ];

  expect(secondPage.results).toHaveLength(1);
  expect(secondPage.nextCursor).toBeNull();
  expect(new Set(observedIds)).toEqual(
    new Set(documents.map(({ snapshotId }) => snapshotId)),
  );
});
