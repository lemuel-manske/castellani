import {
  emptyPublicationFacts,
  type CompensationDecision,
  type IndexingOutcome,
  type PublicationIdentity,
} from "../../../domain/index.js";

import type { IndexingLedgerEntry } from "../../../ports/indexing-ledger.js";
import type { ManifestLedgerEntry } from "../../../ports/manifest-ledger.js";
import type { OutboxEnvelope, OutboxEntry } from "../../../ports/outbox.js";
import type { PublicationLedgerEntry } from "../../../ports/publication-ledger.js";

import { isRecord, stringValue } from "../../../utils/index.js";

interface IndexingLedgerItem {
  archiveId?: string;
  snapshotId?: string;
  state?: IndexingOutcome;
  reasonCode?: string;
  leaseUntil?: number;
  attempts?: number;
  processedMessageIds?: string[];
}

interface PublicationLedgerItem {
  publicationDecision?: string;
  replayPublication?: string;
  compensationDecision?: string;
  compensationReason?: string;
  processedMessageIds?: string[];
}

function outboxEnvelopeFromItem(value: unknown): OutboxEnvelope | undefined {
  if (typeof value !== "string") {
    return undefined;
  }

  try {
    const parsed: unknown = JSON.parse(value);

    if (!isRecord(parsed)) {
      return undefined;
    }

    const { messageId, correlationId, type, occurredAt, version, payload } =
      parsed;

    if (
      typeof messageId !== "string" ||
      typeof correlationId !== "string" ||
      typeof type !== "string" ||
      typeof occurredAt !== "string" ||
      version !== 1 ||
      !isRecord(payload)
    ) {
      return undefined;
    }

    return { messageId, correlationId, type, version, occurredAt, payload };
  } catch {
    return undefined;
  }
}

function entryFromItem(
  item: Record<string, unknown> | undefined,
): OutboxEntry | undefined {
  if (item === undefined) {
    return undefined;
  }

  const messageId = stringValue(item["messageId"]);
  const envelope = outboxEnvelopeFromItem(item["envelope"]);

  if (!messageId || envelope === undefined) {
    return undefined;
  }

  return {
    messageId,
    correlationId: stringValue(item["correlationId"]),
    type: stringValue(item["type"]),
    occurredAt: stringValue(item["occurredAt"]),
    envelope,
    cleanupRequired: item["cleanupRequired"] === true,
  };
}

function readStringArray(value: unknown): string[] | null {
  return Array.isArray(value) &&
    value.every((entry) => typeof entry === "string")
    ? value
    : null;
}

function indexingEntryFromItem(
  snapshotId: string,
  item: IndexingLedgerItem | undefined,
): IndexingLedgerEntry | undefined {
  if (item === undefined || item.state === undefined) {
    return undefined;
  }

  return {
    archiveId: stringValue(item.archiveId),
    snapshotId,
    outcome: item.state,
    reasonCode: item.reasonCode,
    attempts: item.attempts ?? 0,
    processedMessageIds: readStringArray(item.processedMessageIds) ?? [],
  };
}

function manifestEntryFromItem(
  archiveId: string,
  item: Record<string, unknown> | undefined,
): ManifestLedgerEntry | undefined {
  const snapshotIds = readStringArray(item?.snapshotIds);

  if (
    item === undefined ||
    item.complete !== true ||
    typeof item.manifestDigest !== "string" ||
    typeof item.collectionId !== "string" ||
    typeof item.snapshotCount !== "number" ||
    snapshotIds === null
  ) {
    return undefined;
  }

  return {
    archiveId,
    manifestDigest: item.manifestDigest,
    collectionId: item.collectionId,
    snapshotCount: item.snapshotCount,
    snapshotIds,
    processedMessageIds: readStringArray(item.processedMessageIds) ?? [],
  };
}

function parseFact(value: string | undefined, name: string): unknown {
  if (value === undefined) {
    return null;
  }

  try {
    return JSON.parse(value) as unknown;
  } catch {
    throw new Error(`corrupt publication ledger attribute: ${name}`);
  }
}

function publicationEntryFromItem(
  item: PublicationLedgerItem | undefined,
): PublicationLedgerEntry {
  if (!item) {
    return { ...emptyPublicationFacts(), processedMessageIds: [] };
  }

  const compensationDecision = parseFact(
    item.compensationDecision,
    "compensationDecision",
  ) as CompensationDecision | null;

  if (compensationDecision !== null && item.compensationReason !== undefined) {
    compensationDecision.reasonCode = item.compensationReason;
  }

  return {
    publicationDecision: parseFact(
      item.publicationDecision,
      "publicationDecision",
    ) as PublicationIdentity | null,
    replayPublication: parseFact(
      item.replayPublication,
      "replayPublication",
    ) as PublicationIdentity | null,
    compensationDecision,
    processedMessageIds: readStringArray(item.processedMessageIds) ?? [],
  };
}

export {
  entryFromItem,
  indexingEntryFromItem,
  manifestEntryFromItem,
  publicationEntryFromItem,
  type IndexingLedgerItem,
  type PublicationLedgerItem,
};
