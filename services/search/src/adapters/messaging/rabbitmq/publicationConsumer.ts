import type { ConfirmChannel, ConsumeMessage } from "amqplib";

import {
  ARCHIVE_COMPENSATION_DECIDED_EVENT,
  ARCHIVE_PUBLICATION_DECIDED_EVENT,
  ARCHIVE_PUBLISHED_EVENT,
  CRAWL_COMPLETED_EVENT,
  DEAD_LETTER_OWNER,
  DEAD_LETTER_REASON_CODE,
  PublicationConflictError,
  type CompensationDecision,
  type CompletionCrawl,
  type PublicationIdentity,
} from "../../../domain/index.js";

import type { DeadLetterInput } from "../../../application/accountForDeadLetter.js";
import type { PublicationEvent } from "../../../application/processPublicationEvent.js";

import { validateMessage } from "../../../contracts.js";

import { PUBLICATION_TOPOLOGY } from "../../../topology/messaging.js";

import { deadLetterInput } from "./deadLetterInput.js";

const MAX_DELIVERY_RETRIES = 5;

function parsePublicationEvent(body: Uint8Array): PublicationEvent | null {
  const message = validateMessage(body);

  if (message == null) {
    return null;
  }

  if (message.payload["archiveId"] !== message.correlationId) {
    return null;
  }

  const envelope = {
    version: 1 as const,
    messageId: message.messageId,
    correlationId: message.correlationId,
    occurredAt: message.occurredAt,
  };

  if (
    message.type === ARCHIVE_PUBLICATION_DECIDED_EVENT ||
    message.type === ARCHIVE_PUBLISHED_EVENT
  ) {
    return {
      ...envelope,
      type: message.type,
      payload: message.payload as unknown as PublicationIdentity,
    };
  }

  if (message.type === ARCHIVE_COMPENSATION_DECIDED_EVENT) {
    return {
      ...envelope,
      type: message.type,
      payload: message.payload as unknown as CompensationDecision,
    };
  }

  if (message.type === CRAWL_COMPLETED_EVENT) {
    return {
      ...envelope,
      type: message.type,
      payload: message.payload as unknown as CompletionCrawl,
    };
  }

  return null;
}

function retryCount(message: ConsumeMessage): number {
  const deaths = message.properties.headers?.["x-death"];

  if (!Array.isArray(deaths)) {
    return 0;
  }

  const death = deaths.find(
    (entry) => entry.queue === PUBLICATION_TOPOLOGY.retryQueue,
  );

  if (!death) {
    return 0;
  }

  const count = death.count;

  return count;
}

function publishDeadLetter(
  channel: ConfirmChannel,
  message: ConsumeMessage,
): Promise<void> {
  const properties = message.properties;

  properties.contentType ??= "application/json";

  return new Promise((resolve, reject) =>
    channel.publish(
      PUBLICATION_TOPOLOGY.deadLetterExchange,
      "",
      message.content,
      {
        ...properties,
        persistent: true,
      },
      (error) => {
        if (error) {
          reject(error instanceof Error ? error : new Error(String(error)));
          return;
        }

        resolve();
      },
    ),
  );
}

async function handleMessage(
  channel: ConfirmChannel,
  message: ConsumeMessage | null,
  handle: (event: PublicationEvent) => Promise<void>,
  accountForDeadLetter: (input: DeadLetterInput) => Promise<void>,
): Promise<void> {
  if (message === null) return;

  const event = parsePublicationEvent(message.content);

  if (event === null || retryCount(message) >= MAX_DELIVERY_RETRIES) {
    try {
      await accountForDeadLetter(
        deadLetterInput(
          message,
          event === null
            ? DEAD_LETTER_REASON_CODE.INVALID_MESSAGE
            : DEAD_LETTER_REASON_CODE.RETRIES_EXHAUSTED,
          event === null
            ? DEAD_LETTER_OWNER.NONE
            : DEAD_LETTER_OWNER.PUBLICATION,
          event ?? undefined,
        ),
      );

      await publishDeadLetter(channel, message);

      channel.ack(message);
    } catch {
      channel.nack(message, false, true);
    }

    return;
  }

  try {
    await handle(event);

    channel.ack(message);
  } catch (error) {
    if (error instanceof PublicationConflictError) {
      try {
        await accountForDeadLetter(
          deadLetterInput(
            message,
            DEAD_LETTER_REASON_CODE.PUBLICATION_CONFLICT,
            DEAD_LETTER_OWNER.PUBLICATION,
            event,
          ),
        );

        await publishDeadLetter(channel, message);

        channel.ack(message);
      } catch {
        channel.nack(message, false, true);
      }

      return;
    }

    channel.nack(message, false, false);
  }
}

async function startPublicationConsumer(
  channel: ConfirmChannel,
  handle: (event: PublicationEvent) => Promise<void>,
  accountForDeadLetter: (input: DeadLetterInput) => Promise<void>,
): Promise<void> {
  await channel.prefetch(1);

  await channel.consume(PUBLICATION_TOPOLOGY.queue, (message) => {
    void handleMessage(channel, message, handle, accountForDeadLetter);
  });
}

export {
  MAX_DELIVERY_RETRIES,
  parsePublicationEvent,
  startPublicationConsumer,
};
