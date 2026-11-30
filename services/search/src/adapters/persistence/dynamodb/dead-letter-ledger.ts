import type { DynamoDBDocumentClient } from "@aws-sdk/lib-dynamodb";

import { DEAD_LETTER_STATUS } from "../../../domain/index.js";

import type {
  DeadLetterEntry,
  DeadLetterLedger,
  DeadLetterRecord,
} from "../../../ports/dead-letter-ledger.js";

import { isConditionalCheckFailure } from "./error-handling.js";
import {
  getDeadLetter,
  putDeadLetter,
  resolveDeadLetter,
} from "./dead-letter-ledger-queries.js";

function currentUnixTimestamp(): number {
  return Math.floor(Date.now() / 1000);
}

class DynamoDBDeadLetterLedger implements DeadLetterLedger {
  constructor(private readonly client: DynamoDBDocumentClient) {}

  async get(messageId: string): Promise<DeadLetterEntry | undefined> {
    return getDeadLetter(this.client, messageId);
  }

  async record(record: DeadLetterRecord): Promise<DeadLetterEntry> {
    if (!record.messageId || !record.type || !record.reasonCode) {
      throw new Error("dead letter identity and reason must not be empty");
    }

    const entry: DeadLetterEntry = {
      ...record,
      recordedAt: currentUnixTimestamp(),
      status: DEAD_LETTER_STATUS.PENDING,
    };

    try {
      await putDeadLetter(this.client, entry);

      return entry;
    } catch (error) {
      if (!isConditionalCheckFailure(error)) {
        throw error;
      }

      const existing = await this.get(record.messageId);

      if (existing === undefined) {
        throw error;
      }

      return existing;
    }
  }

  async resolve(messageId: string): Promise<void> {
    try {
      await resolveDeadLetter(this.client, messageId, currentUnixTimestamp());
    } catch (error) {
      if (!isConditionalCheckFailure(error)) {
        throw error;
      }

      const current = await this.get(messageId);

      if (current?.status !== DEAD_LETTER_STATUS.RECONCILED) {
        throw error;
      }
    }
  }
}

export { DynamoDBDeadLetterLedger };
