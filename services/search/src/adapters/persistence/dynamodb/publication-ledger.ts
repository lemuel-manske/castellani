import type { DynamoDBDocumentClient } from "@aws-sdk/lib-dynamodb";

import {
  PublicationConflictError,
  recordCompensationDecision,
  recordPublicationDecision,
  recordReplayPublished,
  type CompensationDecision,
  type PublicationIdentity,
} from "../../../domain/index.js";

import type { Outbox, OutboxEntry } from "../../../ports/outbox.js";
import type { PublicationLedger } from "../../../ports/publication-ledger.js";

import {
  getPublicationFacts,
  recordCompensationDecisionTransaction,
  recordDeadLetterQuery,
  recordPublicationDecisionQuery,
  recordReplayPublishedQuery,
} from "./publication-ledger-queries.js";
import { outboxEntriesMatch } from "./outbox-queries.js";
import { isConditionalCheckFailure } from "./error-handling.js";

class DynamoDBPublicationLedger implements PublicationLedger {
  constructor(
    private readonly client: DynamoDBDocumentClient,
    private readonly outbox: Outbox,
  ) {}

  async get(archiveId: string) {
    return getPublicationFacts(this.client, archiveId);
  }

  async recordPublicationDecision(
    identity: PublicationIdentity,
    messageId: string,
    outboxEntries: OutboxEntry[] = [],
  ): Promise<void> {
    const facts = await this.get(identity.archiveId);

    recordPublicationDecision(facts, identity);

    try {
      await recordPublicationDecisionQuery(
        this.client,
        identity,
        messageId,
        outboxEntries,
      );
    } catch (error) {
      if (!isConditionalCheckFailure(error)) {
        throw error;
      }

      const current = await this.get(identity.archiveId);

      recordPublicationDecision(current, identity);

      if (!(await outboxEntriesMatch(this.client, outboxEntries))) {
        throw new PublicationConflictError(
          "publication acknowledgement was not durably recorded",
        );
      }
    }
  }

  async recordReplayPublished(
    identity: PublicationIdentity,
    messageId: string,
    outboxEntries: OutboxEntry[] = [],
  ): Promise<void> {
    const facts = await this.get(identity.archiveId);

    recordReplayPublished(facts, identity);

    try {
      await recordReplayPublishedQuery(
        this.client,
        identity,
        messageId,
        outboxEntries,
      );
    } catch (error) {
      if (!isConditionalCheckFailure(error)) {
        throw error;
      }

      const current = await this.get(identity.archiveId);

      recordReplayPublished(current, identity);

      if (!(await outboxEntriesMatch(this.client, outboxEntries))) {
        throw new PublicationConflictError(
          "publication acknowledgement was not durably recorded",
        );
      }
    }
  }

  async recordDeadLetter(
    archiveId: string,
    messageId: string,
    reasonCode: string,
  ): Promise<void> {
    try {
      await recordDeadLetterQuery(
        this.client,
        archiveId,
        messageId,
        reasonCode,
      );
    } catch (error) {
      if (!isConditionalCheckFailure(error)) {
        throw error;
      }

      const current = await this.get(archiveId);

      if (!current.processedMessageIds.includes(messageId)) {
        throw error;
      }
    }
  }

  async recordCompensationDecision(
    decision: CompensationDecision,
    messageId: string,
    outboxEntry: OutboxEntry,
  ): Promise<void> {
    const facts = await this.get(decision.archiveId);

    recordCompensationDecision(facts, decision);

    try {
      await recordCompensationDecisionTransaction(
        this.client,
        decision,
        messageId,
        outboxEntry,
      );
    } catch (error) {
      if (!isConditionalCheckFailure(error)) {
        throw error;
      }

      const current = await this.get(decision.archiveId);

      if (recordCompensationDecision(current, decision) !== current) {
        throw new PublicationConflictError(
          "publication state changed concurrently; retry the operation",
        );
      }

      const outbox = await this.outbox.get(outboxEntry.messageId);

      if (
        outbox === undefined ||
        outbox.type !== outboxEntry.type ||
        outbox.correlationId !== decision.archiveId
      ) {
        throw new PublicationConflictError(
          "compensation acknowledgement was not durably recorded",
        );
      }
    }
  }
}

export { DynamoDBPublicationLedger };
