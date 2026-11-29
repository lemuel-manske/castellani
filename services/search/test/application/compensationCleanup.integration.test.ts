import { randomUUID } from "node:crypto";
import { expect, it } from "vitest";

import {
  ARCHIVE_COMPENSATION_DECIDED_EVENT,
  SEARCH_COMPENSATED_EVENT,
} from "../../src/domain/index.js";

import { createSearchCompensatedOutboxEntry } from "../../src/application/searchCompensation.js";

import { createCapturedPageFixture } from "../support/fixtures.js";
import {
  application,
  compensationDecisions,
  dynamodb,
  s3,
  searchIndex,
  setupIntegrationEnvironment,
} from "../support/integrationEnvironment.js";

setupIntegrationEnvironment(["dynamodb", "opensearch", "s3"]);

it("removes indexed documents and confirms a compensation decision", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `compensated-${token}`;
  const snapshotId = `compensated-${token}`;

  const fixture = createCapturedPageFixture(snapshotId, {
    archiveId,
    bucket: s3.bucketName,
    body: `<html><head><title>${token}</title></head><body><h1>${token}</h1></body></html>`,
  });

  await s3.putObject(fixture.bytes, fixture.artifact.key);

  await application.processPageCaptured(fixture.event);

  await application.processPublicationEvent({
    type: ARCHIVE_COMPENSATION_DECIDED_EVENT,
    version: 1,
    messageId: `compensation-${token}`,
    correlationId: archiveId,
    occurredAt: new Date().toISOString(),
    payload: {
      archiveId,
      decisionVersion: 1,
      reasonCode: "seed-capture-failed",
    },
  });

  const indexed = await searchIndex.search({ text: token }, 10);
  const compensationDecision = await dynamodb.getPublicationEntry(archiveId);

  expect({
    indexedCandidates: indexed.candidates.length,
    compensationDecision,
    published: compensationDecisions.find(
      (decision) => decision.archiveId === archiveId,
    ),
  }).toMatchObject({
    indexedCandidates: 0,
    compensationDecision: {
      compensationDecision: {
        archiveId,
        decisionVersion: 1,
        reasonCode: "seed-capture-failed",
      },
    },
    published: {
      archiveId,
      decisionVersion: 1,
      reasonCode: "seed-capture-failed",
    },
  });
});

it("accepts a recovered compensation decision with a different reason", async () => {
  const token = randomUUID().replaceAll("-", "");

  const archiveId = `compensation-recovery-${token}`;
  const recoveryMessageId = `compensation-recovery-${token}`;

  await application.processPublicationEvent({
    type: ARCHIVE_COMPENSATION_DECIDED_EVENT,
    version: 1,
    messageId: `compensation-${token}`,
    correlationId: archiveId,
    occurredAt: new Date().toISOString(),
    payload: {
      archiveId,
      decisionVersion: 1,
      reasonCode: "manifest-mismatch",
    },
  });

  await application.processPublicationEvent({
    type: ARCHIVE_COMPENSATION_DECIDED_EVENT,
    version: 1,
    messageId: recoveryMessageId,
    correlationId: archiveId,
    occurredAt: new Date().toISOString(),
    payload: {
      archiveId,
      decisionVersion: 1,
      reasonCode: "reconciliation",
    },
  });

  const entry = await dynamodb.getPublicationEntry(archiveId);
  const acknowledgement = createSearchCompensatedOutboxEntry({
    archiveId,
    decisionVersion: 1,
    reasonCode: "reconciliation",
  });
  const ack = await dynamodb.getOutboxEntry(acknowledgement.messageId);

  expect({
    decision: entry.compensationDecision,
    reasons: compensationDecisions
      .filter((decision) => decision.archiveId === archiveId)
      .map((decision) => decision.reasonCode),
    processedMessageIds: entry.processedMessageIds,
    ack,
  }).toMatchObject({
    decision: {
      archiveId,
      decisionVersion: 1,
      reasonCode: "manifest-mismatch",
    },
    reasons: ["manifest-mismatch", "reconciliation"],
    processedMessageIds: [`compensation-${token}`, recoveryMessageId],
    ack: {
      type: SEARCH_COMPENSATED_EVENT,
      correlationId: archiveId,
    },
  });
});
