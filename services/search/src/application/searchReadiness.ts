import { createHash } from "node:crypto";

import {
  SEARCH_INDEXING_COMPLETED_EVENT,
  SEARCH_READY_EVENT,
} from "../domain/index.js";

import type { OutboxEntry } from "../ports/outbox.js";

const MESSAGE_VERSION = 1;

type SearchIndexingCompletedPayload = {
  archiveId: string;
  manifestDigest: string;
  expected: number;
  indexed: number;
  failed: number;
  unsupported: number;
  failureReasons: string[];
};

type SearchReadyPayload = {
  archiveId: string;
  decisionVersion: number;
  manifestDigest: string;
};

function messageDigest(value: string): string {
  return createHash("sha256").update(value).digest("hex");
}

function indexingCompletedMessageId(manifestDigest: string): string {
  return messageDigest(`${SEARCH_INDEXING_COMPLETED_EVENT}:${manifestDigest}`);
}

function readyMessageId(payload: SearchReadyPayload): string {
  return messageDigest(
    `${SEARCH_READY_EVENT}:${payload.archiveId}:${payload.decisionVersion}:${payload.manifestDigest}`,
  );
}

function outboxEntry(
  type: string,
  messageId: string,
  payload: SearchIndexingCompletedPayload | SearchReadyPayload,
  occurredAt: string,
): OutboxEntry {
  return {
    messageId,
    correlationId: payload.archiveId,
    type,
    occurredAt,
    envelope: {
      messageId,
      correlationId: payload.archiveId,
      type,
      version: MESSAGE_VERSION,
      occurredAt,
      payload,
    },
    cleanupRequired: false,
  };
}

function createSearchIndexingCompletedOutboxEntry(
  payload: SearchIndexingCompletedPayload,
  occurredAt: string = new Date().toISOString(),
): OutboxEntry {
  return outboxEntry(
    SEARCH_INDEXING_COMPLETED_EVENT,
    indexingCompletedMessageId(payload.manifestDigest),
    payload,
    occurredAt,
  );
}

function createSearchReadyOutboxEntry(
  payload: SearchReadyPayload,
  occurredAt: string = new Date().toISOString(),
): OutboxEntry {
  return outboxEntry(
    SEARCH_READY_EVENT,
    readyMessageId(payload),
    payload,
    occurredAt,
  );
}

export {
  createSearchIndexingCompletedOutboxEntry,
  createSearchReadyOutboxEntry,
  indexingCompletedMessageId,
  readyMessageId,
};
