import { randomUUID } from "node:crypto";
import { expect, it } from "vitest";

import {
  INDEXING_OUTCOME,
  PAGE_CAPTURE_STATUS,
} from "../../src/domain/index.js";
import { createCapturedPageFixture } from "../support/fixtures.js";
import {
  application,
  dynamodb,
  opensearch,
  s3,
  searchIndex,
  setupIntegrationEnvironment,
} from "../support/integrationEnvironment.js";

setupIntegrationEnvironment(["dynamodb", "opensearch", "s3"]);

it("does not repeat indexing work when a PageCaptured event is delivered again", async () => {
  const token = randomUUID().replaceAll("-", "");

  const snapshotId = `duplicate-${token}`;
  const content = `Duplicate delivery ${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    bucket: s3.bucketName,
    body: `<html><head><title>${content}</title></head><body><h1>${content}</h1></body></html>`,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  const first = await application.processPageCaptured(fixture.event);
  const duplicate = await application.processPageCaptured(fixture.event);

  expect(first).toEqual({
    status: PAGE_CAPTURE_STATUS.COMPLETED,
    outcome: INDEXING_OUTCOME.INDEXED,
  });
  expect(duplicate).toEqual({
    status: PAGE_CAPTURE_STATUS.COMPLETED,
    outcome: INDEXING_OUTCOME.INDEXED,
  });

  const entry = await dynamodb.getIndexingEntry(snapshotId);

  expect(entry).toMatchObject({
    archiveId: fixture.event.payload.archiveId,
    snapshotId,
    outcome: INDEXING_OUTCOME.INDEXED,
    attempts: 1,
    processedMessageIds: [fixture.event.messageId],
  });

  await opensearch.client.indices.refresh();

  const indexed = await searchIndex.search({ text: token }, 10);

  expect(indexed.candidates).toHaveLength(1);
  expect(indexed.candidates[0]?.document.snapshotId).toBe(snapshotId);
});

it("releases a failed indexing claim so the same event can be retried", async () => {
  const token = randomUUID().replaceAll("-", "");

  const snapshotId = `recovery-${token}`;
  const content = `Recovered artifact ${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    bucket: s3.bucketName,
    body: `<html><head><title>${content}</title></head><body><h1>${content}</h1></body></html>`,
  });

  await expect(
    application.processPageCaptured(fixture.event),
  ).rejects.toThrow();

  const released = await dynamodb.getIndexingEntry(snapshotId);

  expect(released).toMatchObject({
    outcome: INDEXING_OUTCOME.PENDING,
    attempts: 1,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  const retried = await application.processPageCaptured(fixture.event);

  expect(retried).toEqual({
    status: PAGE_CAPTURE_STATUS.COMPLETED,
    outcome: INDEXING_OUTCOME.INDEXED,
  });

  const recovered = await dynamodb.getIndexingEntry(snapshotId);

  expect(recovered).toMatchObject({
    outcome: INDEXING_OUTCOME.INDEXED,
    attempts: 2,
  });

  await opensearch.client.indices.refresh();

  const indexed = await searchIndex.search({ text: token }, 10);

  expect(indexed.candidates).toHaveLength(1);
  expect(indexed.candidates[0]?.document.snapshotId).toBe(snapshotId);
});
