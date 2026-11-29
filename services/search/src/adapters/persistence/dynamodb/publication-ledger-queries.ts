import {
  GetCommand,
  TransactWriteCommand,
  UpdateCommand,
} from "@aws-sdk/lib-dynamodb";
import type {
  DynamoDBDocumentClient,
  TransactWriteCommandInput,
} from "@aws-sdk/lib-dynamodb";

import {
  emptyPublicationFacts,
  type CompensationDecision,
  type PublicationFacts,
  type PublicationIdentity,
} from "../../../domain/index.js";

import { OUTBOX_STATE } from "../../../ports/outbox.js";
import type { OutboxEntry } from "../../../ports/outbox.js";

import { OUTBOX, PUBLICATION_LEDGER } from "../../../topology/tables.js";

import { outboxPut, serializeOutboxEnvelope } from "./outbox-queries.js";

type TransactionUpdate = NonNullable<
  NonNullable<TransactWriteCommandInput["TransactItems"]>[number]["Update"]
>;

interface PublicationLedgerItem {
  publicationDecision?: string;
  replayPublication?: string;
  compensationDecision?: string;
  processedMessageIds?: string[];
}

async function getPublicationEntry(
  client: DynamoDBDocumentClient,
  archiveId: string,
): Promise<PublicationLedgerItem | undefined> {
  const response = await client.send(
    new GetCommand({
      TableName: PUBLICATION_LEDGER,
      Key: { archiveId },
      ConsistentRead: true,
    }),
  );

  return response.Item as PublicationLedgerItem | undefined;
}

async function getPublicationFacts(
  client: DynamoDBDocumentClient,
  archiveId: string,
): Promise<PublicationFacts> {
  return factsFromItem(await getPublicationEntry(client, archiveId));
}

async function recordUpdateWithOutbox(
  client: DynamoDBDocumentClient,
  update: TransactionUpdate,
  outboxEntries: OutboxEntry[],
): Promise<void> {
  if (outboxEntries.length === 0) {
    await client.send(new UpdateCommand(update));

    return;
  }

  await client.send(
    new TransactWriteCommand({
      TransactItems: [
        { Update: update },
        ...outboxEntries.map((entry) => outboxPut(entry)),
      ],
    }),
  );
}

async function recordPublicationDecisionQuery(
  client: DynamoDBDocumentClient,
  identity: PublicationIdentity,
  messageId: string,
  outboxEntries: OutboxEntry[],
): Promise<void> {
  const update: TransactionUpdate = {
    TableName: PUBLICATION_LEDGER,
    Key: { archiveId: identity.archiveId },
    UpdateExpression:
      "SET #publication = :identity, #processed = list_append(if_not_exists(#processed, :empty), :messages)",
    ConditionExpression:
      "attribute_not_exists(#compensation) AND (attribute_not_exists(#replay) OR #replay = :identity) AND (attribute_not_exists(#publication) OR #publication = :identity) AND (attribute_not_exists(#processed) OR NOT contains(#processed, :message))",
    ExpressionAttributeNames: {
      "#publication": "publicationDecision",
      "#replay": "replayPublication",
      "#compensation": "compensationDecision",
      "#processed": "processedMessageIds",
    },
    ExpressionAttributeValues: {
      ":identity": serializeFact(identity),
      ":empty": [],
      ":messages": [messageId],
      ":message": messageId,
    },
  };

  await recordUpdateWithOutbox(client, update, outboxEntries);
}

async function recordReplayPublishedQuery(
  client: DynamoDBDocumentClient,
  identity: PublicationIdentity,
  messageId: string,
  outboxEntries: OutboxEntry[],
): Promise<void> {
  const update: TransactionUpdate = {
    TableName: PUBLICATION_LEDGER,
    Key: { archiveId: identity.archiveId },
    UpdateExpression:
      "SET #replay = :identity, #processed = list_append(if_not_exists(#processed, :empty), :messages)",
    ConditionExpression:
      "attribute_not_exists(#compensation) AND (attribute_not_exists(#publication) OR #publication = :identity) AND (attribute_not_exists(#replay) OR #replay = :identity) AND (attribute_not_exists(#processed) OR NOT contains(#processed, :message))",
    ExpressionAttributeNames: {
      "#publication": "publicationDecision",
      "#replay": "replayPublication",
      "#compensation": "compensationDecision",
      "#processed": "processedMessageIds",
    },
    ExpressionAttributeValues: {
      ":identity": serializeFact(identity),
      ":empty": [],
      ":messages": [messageId],
      ":message": messageId,
    },
  };

  await recordUpdateWithOutbox(client, update, outboxEntries);
}

async function recordCompensationDecisionTransaction(
  client: DynamoDBDocumentClient,
  decision: CompensationDecision,
  messageId: string,
  outboxEntry: OutboxEntry,
): Promise<void> {
  await client.send(
    new TransactWriteCommand({
      TransactItems: [
        {
          Update: {
            TableName: PUBLICATION_LEDGER,
            Key: { archiveId: decision.archiveId },
            UpdateExpression:
              "SET #compensation = :identity, #processed = list_append(if_not_exists(#processed, :empty), :messages)",
            ConditionExpression:
              "attribute_not_exists(#publication) AND attribute_not_exists(#replay) AND (attribute_not_exists(#compensation) OR #compensation = :identity) AND (attribute_not_exists(#processed) OR NOT contains(#processed, :message))",
            ExpressionAttributeNames: {
              "#publication": "publicationDecision",
              "#replay": "replayPublication",
              "#compensation": "compensationDecision",
              "#processed": "processedMessageIds",
            },
            ExpressionAttributeValues: {
              ":identity": serializeFact(decision),
              ":empty": [],
              ":messages": [messageId],
              ":message": messageId,
            },
          },
        },
        {
          Put: {
            TableName: OUTBOX,
            Item: {
              messageId: outboxEntry.messageId,
              correlationId: outboxEntry.correlationId,
              type: outboxEntry.type,
              occurredAt: outboxEntry.occurredAt,
              envelope: serializeOutboxEnvelope(outboxEntry.envelope),
              cleanupRequired: outboxEntry.cleanupRequired,
              state: OUTBOX_STATE.PENDING,
              attempts: 0,
              createdAt: outboxEntry.occurredAt,
            },
            ConditionExpression: "attribute_not_exists(messageId)",
          },
        },
      ],
    }),
  );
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

function serializeFact(
  value: PublicationIdentity | CompensationDecision,
): string {
  return "packageDigest" in value
    ? JSON.stringify({
        archiveId: value.archiveId,
        decisionVersion: value.decisionVersion,
        packageDigest: value.packageDigest,
      })
    : JSON.stringify({
        archiveId: value.archiveId,
        decisionVersion: value.decisionVersion,
        reasonCode: value.reasonCode,
      });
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

export {
  getPublicationEntry,
  getPublicationFacts,
  recordCompensationDecisionTransaction,
  recordPublicationDecisionQuery,
  recordReplayPublishedQuery,
};
