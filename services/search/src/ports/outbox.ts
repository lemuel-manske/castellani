const OUTBOX_STATE = {
  PENDING: "PENDING",
  CLAIMED: "CLAIMED",
  PUBLISHED: "PUBLISHED",
} as const;

interface OutboxEnvelope {
  messageId: string;
  correlationId: string;
  type: string;
  version: 1;
  occurredAt: string;
  payload: Record<string, unknown>;
}

interface OutboxEntry {
  messageId: string;
  correlationId: string;
  type: string;
  occurredAt: string;
  envelope: OutboxEnvelope;
  cleanupRequired: boolean;
}

interface ClaimedOutboxMessage extends OutboxEntry {
  leaseToken: string;
}

interface Outbox {
  get(messageId: string): Promise<OutboxEntry | undefined>;

  record(entry: OutboxEntry): Promise<void>;

  claim(
    leaseDurationSeconds: number,
  ): Promise<ClaimedOutboxMessage | undefined>;

  completeCleanup(message: ClaimedOutboxMessage): Promise<boolean>;

  confirm(message: ClaimedOutboxMessage): Promise<void>;
}

export { OUTBOX_STATE };

export type { ClaimedOutboxMessage, Outbox, OutboxEnvelope, OutboxEntry };
