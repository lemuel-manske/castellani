import {
  emptyPublicationFacts,
  type CompensationDecision,
  type PublicationFacts,
  type PublicationIdentity,
} from "../../../domain/index.js";

import type { OutboxEnvelope, OutboxEntry } from "../../../ports/outbox.js";

import { isRecord } from "../../../utils/index.js";

interface PublicationLedgerItem {
  publicationDecision?: string;
  replayPublication?: string;
  compensationDecision?: string;
  processedMessageIds?: string[];
}

interface ManifestMetadata {
  manifestDigest: string;
  collectionId: string;
  snapshotCount: number;
  snapshotIds: string[];
  processedMessageIds: string[];
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value) &&
    value.every((entry) => typeof entry === "string")
    ? value
    : [];
}

function record(value: unknown): Record<string, unknown> | undefined {
  return isRecord(value) ? value : undefined;
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : "";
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

    const { version } = parsed;

    if (version !== 1) {
      return undefined;
    }

    return {
      messageId: stringValue(parsed.messageId),
      correlationId: stringValue(parsed.correlationId),
      type: stringValue(parsed.type),
      occurredAt: stringValue(parsed.occurredAt),
      payload: record(parsed.payload) ?? {},
      version,
    };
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

function metadataFromItem(
  item: Record<string, unknown> | undefined,
): ManifestMetadata | null {
  const snapshotIds = stringArray(item?.snapshotIds);

  if (
    item === undefined ||
    item.complete !== true ||
    typeof item.manifestDigest !== "string" ||
    typeof item.collectionId !== "string" ||
    typeof item.snapshotCount !== "number"
  ) {
    return null;
  }

  return {
    manifestDigest: item.manifestDigest,
    collectionId: item.collectionId,
    snapshotCount: item.snapshotCount,
    snapshotIds,
    processedMessageIds: stringArray(item.processedMessageIds),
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

function factsFromItem(
  item: PublicationLedgerItem | undefined,
): PublicationFacts {
  if (!item) {
    return emptyPublicationFacts();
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
    compensationDecision: parseFact(
      item.compensationDecision,
      "compensationDecision",
    ) as CompensationDecision | null,
  };
}

export { entryFromItem, factsFromItem, metadataFromItem };

export type { ManifestMetadata, PublicationLedgerItem };
