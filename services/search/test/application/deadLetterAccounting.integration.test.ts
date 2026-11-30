import { randomUUID } from "node:crypto";
import { expect, it } from "vitest";

import {
  DEAD_LETTER_OWNER,
  DEAD_LETTER_REASON_CODE,
  DEAD_LETTER_STATUS,
  INDEXING_CLAIM_STATUS,
  INDEXING_OUTCOME,
  INDEXING_REASON_CODE,
} from "../../src/domain/index.js";
import type { DeadLetterInput } from "../../src/application/accountForDeadLetter.js";
import {
  application,
  dynamodb,
  setupIntegrationEnvironment,
} from "../support/integrationEnvironment.js";

setupIntegrationEnvironment(["dynamodb"]);

it("resolves a dead letter after reconciling its owner", async () => {
  const token = randomUUID().replaceAll("-", "");

  const input: DeadLetterInput = {
    messageId: `message-${token}`,
    type: "PageCaptured",
    correlationId: `archive-${token}`,
    archiveId: `archive-${token}`,
    snapshotId: `snapshot-${token}`,
    reasonCode: DEAD_LETTER_REASON_CODE.RETRIES_EXHAUSTED,
    owner: DEAD_LETTER_OWNER.INDEXING,
  };

  await application.accountForDeadLetter(input);

  const entry = await dynamodb.getDeadLetterEntry(input.messageId);

  expect({
    messageId: entry?.messageId,
    type: entry?.type,
    correlationId: entry?.correlationId,
    archiveId: entry?.archiveId,
    snapshotId: entry?.snapshotId,
    reasonCode: entry?.reasonCode,
    status: entry?.status,
  }).toEqual({
    messageId: input.messageId,
    type: input.type,
    correlationId: input.correlationId,
    archiveId: input.archiveId,
    snapshotId: input.snapshotId,
    reasonCode: input.reasonCode,
    status: DEAD_LETTER_STATUS.RECONCILED,
  });
});

it("resolves an unparseable message without reconciling owner state", async () => {
  const token = randomUUID().replaceAll("-", "");

  const messageId = `message-${token}`;
  const archiveId = `archive-${token}`;
  const snapshotId = `snapshot-${token}`;

  await application.accountForDeadLetter({
    messageId,
    type: "UNKNOWN",
    correlationId: "",
    archiveId,
    snapshotId,
    reasonCode: DEAD_LETTER_REASON_CODE.INVALID_MESSAGE,
    owner: DEAD_LETTER_OWNER.NONE,
  });

  const entry = await dynamodb.getDeadLetterEntry(messageId);

  expect({
    deadLetter: {
      messageId: entry?.messageId,
      type: entry?.type,
      correlationId: entry?.correlationId,
      archiveId: entry?.archiveId,
      snapshotId: entry?.snapshotId,
      reasonCode: entry?.reasonCode,
      status: entry?.status,
    },
    indexing: await dynamodb.getIndexingEntry(snapshotId),
    publication: await dynamodb.getPublicationEntry(archiveId),
  }).toEqual({
    deadLetter: {
      messageId,
      type: "UNKNOWN",
      correlationId: "",
      archiveId,
      snapshotId,
      reasonCode: DEAD_LETTER_REASON_CODE.INVALID_MESSAGE,
      status: DEAD_LETTER_STATUS.RECONCILED,
    },
    indexing: undefined,
    publication: {
      publicationDecision: null,
      replayPublication: null,
      compensationDecision: null,
      processedMessageIds: [],
    },
  });
});

it("keeps the original dead-letter record when the same message is recorded again", async () => {
  const token = randomUUID().replaceAll("-", "");

  const messageId = `message-${token}`;

  const first = await dynamodb.deadLetterLedger.record({
    messageId,
    type: "ArchivePublished",
    correlationId: `archive-${token}`,
    archiveId: `archive-${token}`,
    reasonCode: DEAD_LETTER_REASON_CODE.PUBLICATION_CONFLICT,
  });

  await dynamodb.deadLetterLedger.record({
    messageId,
    type: "INVALID_MESSAGE",
    correlationId: "different-archive",
    reasonCode: DEAD_LETTER_REASON_CODE.INVALID_MESSAGE,
  });

  expect(await dynamodb.getDeadLetterEntry(messageId)).toEqual(first);
});

it("marks a dead-lettered snapshot as terminally failed and records its message once", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `archive-${token}`;
  const snapshotId = `snapshot-${token}`;
  const messageId = `message-${token}`;

  await dynamodb.ledger.recordDeadLetter(archiveId, snapshotId, messageId);
  await dynamodb.ledger.recordDeadLetter(archiveId, snapshotId, messageId);

  expect(await dynamodb.getIndexingEntry(snapshotId)).toEqual({
    archiveId,
    snapshotId,
    outcome: INDEXING_OUTCOME.FAILED,
    reasonCode: INDEXING_REASON_CODE.DEAD_LETTERED,
    attempts: 0,
    processedMessageIds: [messageId],
  });
});

it("preserves a terminal indexing outcome when a duplicate dead letter arrives", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `archive-${token}`;
  const snapshotId = `snapshot-${token}`;
  const claimMessageId = `claim-${token}`;
  const deadLetterMessageId = `dead-letter-${token}`;

  const claim = await dynamodb.ledger.claim(
    archiveId,
    snapshotId,
    claimMessageId,
    60,
    5,
  );

  if (claim.status !== INDEXING_CLAIM_STATUS.CLAIMED) {
    throw new Error("expected to claim the snapshot");
  }

  await dynamodb.ledger.complete(claim.claim, INDEXING_OUTCOME.INDEXED);

  await dynamodb.ledger.recordDeadLetter(
    archiveId,
    snapshotId,
    deadLetterMessageId,
  );

  const entry = await dynamodb.getIndexingEntry(snapshotId);

  expect(entry?.outcome).toBe(INDEXING_OUTCOME.INDEXED);
  expect(entry?.reasonCode).toBeUndefined();
  expect(entry?.processedMessageIds).toEqual([
    claimMessageId,
    deadLetterMessageId,
  ]);
});

it("records the dead-letter reason and message on the publication ledger", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `archive-${token}`;
  const messageId = `message-${token}`;

  await dynamodb.publicationLedger.recordDeadLetter(
    archiveId,
    messageId,
    DEAD_LETTER_REASON_CODE.RETRIES_EXHAUSTED,
  );

  await dynamodb.publicationLedger.recordDeadLetter(
    archiveId,
    messageId,
    DEAD_LETTER_REASON_CODE.PUBLICATION_CONFLICT,
  );

  expect(await dynamodb.getPublicationEntry(archiveId)).toEqual({
    publicationDecision: null,
    replayPublication: null,
    compensationDecision: null,
    processedMessageIds: [messageId],
    deadLetterReason: DEAD_LETTER_REASON_CODE.RETRIES_EXHAUSTED,
  });
});
