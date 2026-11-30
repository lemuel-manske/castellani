import type { DeadLetterStatus } from "../domain/index.js";

interface DeadLetterRecord {
  messageId: string;
  type: string;
  correlationId: string;
  reasonCode: string;
  archiveId?: string;
  snapshotId?: string;
}

interface DeadLetterEntry extends DeadLetterRecord {
  recordedAt: number;
  status: DeadLetterStatus;
  reconciledAt?: number;
}

interface DeadLetterLedger {
  record(record: DeadLetterRecord): Promise<DeadLetterEntry>;

  get(messageId: string): Promise<DeadLetterEntry | undefined>;

  resolve(messageId: string): Promise<void>;
}

export type {
  DeadLetterEntry,
  DeadLetterLedger,
  DeadLetterRecord,
  DeadLetterStatus,
};
