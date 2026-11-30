import { createHash } from "node:crypto";
import type { ConsumeMessage } from "amqplib";

import type { DeadLetterInput } from "../../../application/accountForDeadLetter.js";

import { isRecord, readJSON, stringValue } from "../../../utils/index.js";

interface DeadLetterEvent {
  messageId: string;
  correlationId: string;
  type: string;
  payload: {
    archiveId?: string;
    snapshotId?: string;
  };
}

function deadLetterInput(
  message: ConsumeMessage,
  reasonCode: string,
  owner: DeadLetterInput["owner"],
  event?: DeadLetterEvent,
): DeadLetterInput {
  const parsed = readJSON(message.content);
  const envelope = isRecord(parsed) ? parsed : {};
  const payload = isRecord(envelope["payload"]) ? envelope["payload"] : {};

  const eventMessageId = event?.messageId ?? "";
  const envelopeMessageId = stringValue(envelope["messageId"]);
  const propertyMessageId = stringValue(message.properties.messageId);
  const fallbackMessageId = `dead-letter-${createHash("sha256")
    .update(message.content)
    .digest("hex")}`;

  const eventCorrelationId = event?.correlationId ?? "";
  const envelopeCorrelationId = stringValue(envelope["correlationId"]);
  const propertyCorrelationId = stringValue(message.properties.correlationId);

  const eventArchiveId = event?.payload.archiveId ?? "";
  const eventSnapshotId = event?.payload.snapshotId ?? "";

  const archiveId = eventArchiveId || stringValue(payload["archiveId"]);
  const snapshotId = eventSnapshotId || stringValue(payload["snapshotId"]);

  return {
    messageId:
      eventMessageId ||
      envelopeMessageId ||
      propertyMessageId ||
      fallbackMessageId,
    type: event?.type || stringValue(envelope["type"]) || "UNKNOWN",
    correlationId:
      eventCorrelationId || envelopeCorrelationId || propertyCorrelationId,
    reasonCode,
    owner,
    ...(archiveId ? { archiveId } : {}),
    ...(snapshotId ? { snapshotId } : {}),
  };
}

export { deadLetterInput };
