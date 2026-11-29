import { createHash } from "node:crypto";

import {
  SEARCH_COMPENSATED_EVENT,
  type CompensationDecision,
  type SearchCompensationAck,
} from "../domain/index.js";

import type { OutboxEntry } from "../ports/outbox.js";

const MESSAGE_VERSION = 1;

function compensationMessageId(decision: CompensationDecision): string {
  return createHash("sha256")
    .update(`${decision.archiveId}:${decision.decisionVersion}`)
    .digest("hex");
}

/** Builds the durable acknowledgement written with Search's compensation decision. */
function createSearchCompensatedOutboxEntry(
  decision: CompensationDecision,
  occurredAt: string = new Date().toISOString(),
): OutboxEntry {
  const messageId = compensationMessageId(decision);
  const payload: SearchCompensationAck = {
    archiveId: decision.archiveId,
    decisionVersion: decision.decisionVersion,
  };

  return {
    messageId,
    correlationId: decision.archiveId,
    type: SEARCH_COMPENSATED_EVENT,
    occurredAt,
    envelope: {
      messageId,
      correlationId: decision.archiveId,
      type: SEARCH_COMPENSATED_EVENT,
      version: MESSAGE_VERSION,
      occurredAt,
      payload,
    },
    cleanupRequired: true,
  };
}

export { createSearchCompensatedOutboxEntry };
