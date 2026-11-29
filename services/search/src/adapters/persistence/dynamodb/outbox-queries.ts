import { GetCommand } from "@aws-sdk/lib-dynamodb";
import type {
  DynamoDBDocumentClient,
  TransactWriteCommandInput,
} from "@aws-sdk/lib-dynamodb";

import { OUTBOX_STATE } from "../../../ports/outbox.js";
import type { OutboxEnvelope, OutboxEntry } from "../../../ports/outbox.js";

import { OUTBOX } from "../../../topology/tables.js";

import { isRecord } from "../../../utils/index.js";

type TransactionUpdate = NonNullable<
  NonNullable<TransactWriteCommandInput["TransactItems"]>[number]["Update"]
>;

type TransactWriteItem = NonNullable<
  TransactWriteCommandInput["TransactItems"]
>[number];

function serializeOutboxEnvelope(envelope: OutboxEnvelope): string {
  return JSON.stringify(envelope);
}

function deserializeOutboxEnvelope(value: unknown): OutboxEnvelope | undefined {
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

function outboxUpdate(entry: OutboxEntry): TransactionUpdate {
  return {
    TableName: OUTBOX,
    Key: { messageId: entry.messageId },
    UpdateExpression:
      "SET #correlation = if_not_exists(#correlation, :correlation), #type = if_not_exists(#type, :type), #occurred = if_not_exists(#occurred, :occurred), #envelope = if_not_exists(#envelope, :envelope), #cleanup = if_not_exists(#cleanup, :cleanup), #state = if_not_exists(#state, :state), #attempts = if_not_exists(#attempts, :zero), #created = if_not_exists(#created, :occurred)",
    ConditionExpression:
      "attribute_not_exists(messageId) OR (#type = :type AND #correlation = :correlation)",
    ExpressionAttributeNames: {
      "#correlation": "correlationId",
      "#type": "type",
      "#occurred": "occurredAt",
      "#envelope": "envelope",
      "#cleanup": "cleanupRequired",
      "#state": "state",
      "#attempts": "attempts",
      "#created": "createdAt",
    },
    ExpressionAttributeValues: {
      ":correlation": entry.correlationId,
      ":type": entry.type,
      ":occurred": entry.occurredAt,
      ":envelope": serializeOutboxEnvelope(entry.envelope),
      ":cleanup": entry.cleanupRequired,
      ":state": OUTBOX_STATE.PENDING,
      ":zero": 0,
    },
  };
}

function outboxPut(entry: OutboxEntry): TransactWriteItem {
  return { Update: outboxUpdate(entry) };
}

async function outboxEntriesMatch(
  client: DynamoDBDocumentClient,
  entries: OutboxEntry[],
): Promise<boolean> {
  for (const entry of entries) {
    const response = await client.send(
      new GetCommand({
        TableName: OUTBOX,
        Key: { messageId: entry.messageId },
        ConsistentRead: true,
      }),
    );

    const stored = response.Item;

    if (
      stored === undefined ||
      stored["type"] !== entry.type ||
      stored["correlationId"] !== entry.correlationId
    ) {
      return false;
    }
  }

  return true;
}

export {
  deserializeOutboxEnvelope,
  outboxEntriesMatch,
  outboxPut,
  outboxUpdate,
  serializeOutboxEnvelope,
};
