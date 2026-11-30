import type {
  CompensationDecision,
  PublicationFacts,
  PublicationIdentity,
} from "../domain/index.js";

import type { OutboxEntry } from "./outbox.js";

interface PublicationLedgerEntry extends PublicationFacts {
  processedMessageIds: string[];
  deadLetterReason?: string;
}

interface PublicationLedger {
  get(archiveId: string): Promise<PublicationLedgerEntry>;

  recordPublicationDecision(
    identity: PublicationIdentity,
    messageId: string,
    outboxEntries?: OutboxEntry[],
  ): Promise<void>;

  recordReplayPublished(
    identity: PublicationIdentity,
    messageId: string,
    outboxEntries?: OutboxEntry[],
  ): Promise<void>;

  recordCompensationDecision(
    decision: CompensationDecision,
    messageId: string,
    outboxEntry: OutboxEntry,
  ): Promise<void>;

  recordDeadLetter(
    archiveId: string,
    messageId: string,
    reasonCode: string,
  ): Promise<void>;
}

export type { PublicationLedger, PublicationLedgerEntry };
