import { DEAD_LETTER_OWNER, type DeadLetterOwner } from "../domain/index.js";

import type {
  DeadLetterLedger,
  DeadLetterRecord,
} from "../ports/dead-letter-ledger.js";
import type { IndexingLedger } from "../ports/indexing-ledger.js";
import type { PublicationLedger } from "../ports/publication-ledger.js";

interface DeadLetterInput extends DeadLetterRecord {
  owner: DeadLetterOwner;
}

async function accountForDeadLetter(
  input: DeadLetterInput,
  deadLetterLedger: DeadLetterLedger,
  indexingLedger: IndexingLedger,
  publicationLedger: PublicationLedger,
): Promise<void> {
  const entry = await deadLetterLedger.record(input);

  if (input.owner === DEAD_LETTER_OWNER.INDEXING && entry.snapshotId) {
    await indexingLedger.recordDeadLetter(
      entry.archiveId ?? entry.correlationId,
      entry.snapshotId,
      entry.messageId,
    );
  } else if (input.owner === DEAD_LETTER_OWNER.PUBLICATION && entry.archiveId) {
    await publicationLedger.recordDeadLetter(
      entry.archiveId,
      entry.messageId,
      entry.reasonCode,
    );
  }

  await deadLetterLedger.resolve(entry.messageId);
}

export { accountForDeadLetter };

export type { DeadLetterInput };
