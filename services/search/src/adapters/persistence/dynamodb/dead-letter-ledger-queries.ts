import { GetCommand, PutCommand, UpdateCommand } from "@aws-sdk/lib-dynamodb";
import type { DynamoDBDocumentClient } from "@aws-sdk/lib-dynamodb";

import { DEAD_LETTER_STATUS } from "../../../domain/index.js";

import type { DeadLetterEntry } from "../../../ports/dead-letter-ledger.js";

import { DEAD_LETTERS } from "../../../topology/tables.js";

import { deadLetterEntryFromItem, type DeadLetterLedgerItem } from "./items.js";

async function putDeadLetter(
  client: DynamoDBDocumentClient,
  entry: DeadLetterEntry,
): Promise<void> {
  await client.send(
    new PutCommand({
      TableName: DEAD_LETTERS,
      Item: {
        messageId: entry.messageId,
        type: entry.type,
        correlationId: entry.correlationId,
        reasonCode: entry.reasonCode,
        recordedAt: entry.recordedAt,
        status: entry.status,
        ...(entry.archiveId === undefined
          ? {}
          : { archiveId: entry.archiveId }),
        ...(entry.snapshotId === undefined
          ? {}
          : { snapshotId: entry.snapshotId }),
      },
      ConditionExpression: "attribute_not_exists(messageId)",
    }),
  );
}

async function getDeadLetter(
  client: DynamoDBDocumentClient,
  messageId: string,
): Promise<DeadLetterEntry | undefined> {
  const response = await client.send(
    new GetCommand({
      TableName: DEAD_LETTERS,
      Key: { messageId },
      ConsistentRead: true,
    }),
  );

  return deadLetterEntryFromItem(
    response.Item as DeadLetterLedgerItem | undefined,
  );
}

async function resolveDeadLetter(
  client: DynamoDBDocumentClient,
  messageId: string,
  now: number,
): Promise<void> {
  await client.send(
    new UpdateCommand({
      TableName: DEAD_LETTERS,
      Key: { messageId },
      UpdateExpression: "SET #status = :reconciled, #reconciledAt = :now",
      ConditionExpression: "#status = :pending",
      ExpressionAttributeNames: {
        "#status": "status",
        "#reconciledAt": "reconciledAt",
      },
      ExpressionAttributeValues: {
        ":pending": DEAD_LETTER_STATUS.PENDING,
        ":reconciled": DEAD_LETTER_STATUS.RECONCILED,
        ":now": now,
      },
    }),
  );
}

export { getDeadLetter, putDeadLetter, resolveDeadLetter };
