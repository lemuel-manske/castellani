import { isPublicationAuthorized } from "./publication.js";
import type { PublicationFacts } from "./publication.js";

const INDEXING_OUTCOME = {
  PENDING: "PENDING",
  PROCESSING: "PROCESSING",
  INDEXED: "INDEXED",
  UNSUPPORTED: "UNSUPPORTED",
  FAILED: "FAILED",
} as const;

const INDEXING_CLAIM_STATUS = {
  CLAIMED: "CLAIMED",
  BUSY: "BUSY",
  TERMINAL: "TERMINAL",
} as const;

const PAGE_CAPTURE_STATUS = {
  COMPLETED: "COMPLETED",
  BUSY: INDEXING_CLAIM_STATUS.BUSY,
} as const;

const INDEXING_REASON_CODE = {
  ATTEMPTS_EXHAUSTED: "INDEXING_ATTEMPTS_EXHAUSTED",
  DEAD_LETTERED: "DEAD_LETTERED",
} as const;

type IndexingOutcome = (typeof INDEXING_OUTCOME)[keyof typeof INDEXING_OUTCOME];

type NonTerminalIndexingOutcome =
  typeof INDEXING_OUTCOME.PENDING | typeof INDEXING_OUTCOME.PROCESSING;

type TerminalIndexingOutcome =
  | typeof INDEXING_OUTCOME.INDEXED
  | typeof INDEXING_OUTCOME.UNSUPPORTED
  | typeof INDEXING_OUTCOME.FAILED;

interface ManifestSnapshot {
  snapshotId: string;
}

interface SnapshotLedgerEntry {
  snapshotId: string;
  outcome: IndexingOutcome;
  reasonCode?: string;
}

interface ManifestReconciliation {
  expectedCount: number;
  terminalCount: number;
  indexedCount: number;
  failedCount: number;
  unsupportedCount: number;
  failureReasons: string[];
  missingSnapshotIds: string[];
  unexpectedSnapshotIds: string[];
  complete: boolean;
}

function isTerminalIndexingOutcome(
  outcome: IndexingOutcome,
): outcome is TerminalIndexingOutcome {
  return (
    outcome === INDEXING_OUTCOME.INDEXED ||
    outcome === INDEXING_OUTCOME.UNSUPPORTED ||
    outcome === INDEXING_OUTCOME.FAILED
  );
}

/** Reconciles the immutable Capture manifest against Search's snapshot ledger. */
function reconcileManifest(
  manifestSnapshots: readonly ManifestSnapshot[],
  ledgerEntries: readonly SnapshotLedgerEntry[],
): ManifestReconciliation {
  const expected = new Set<string>();

  for (const snapshot of manifestSnapshots) {
    if (!snapshot.snapshotId) {
      throw new Error("manifest contains an empty snapshotId");
    }

    if (expected.has(snapshot.snapshotId)) {
      throw new Error(
        "manifest contains duplicate snapshotId: " + snapshot.snapshotId,
      );
    }

    expected.add(snapshot.snapshotId);
  }

  const ledger = new Map<string, SnapshotLedgerEntry>();

  for (const entry of ledgerEntries) {
    if (!entry.snapshotId) {
      throw new Error("ledger contains an empty snapshotId");
    }

    const previous = ledger.get(entry.snapshotId);

    if (previous !== undefined && previous.outcome !== entry.outcome) {
      throw new Error(
        "ledger contains conflicting outcomes for snapshotId: " +
          entry.snapshotId,
      );
    }

    ledger.set(entry.snapshotId, entry);
  }

  const missingSnapshotIds: string[] = [];
  const reasonCodes = new Set<string>();
  let terminalCount = 0;
  let indexedCount = 0;
  let failedCount = 0;
  let unsupportedCount = 0;

  for (const snapshotId of expected) {
    const entry = ledger.get(snapshotId);

    if (entry === undefined) {
      missingSnapshotIds.push(snapshotId);

      continue;
    }

    if (!isTerminalIndexingOutcome(entry.outcome)) {
      continue;
    }

    terminalCount += 1;

    if (entry.outcome === INDEXING_OUTCOME.INDEXED) {
      indexedCount += 1;
    } else if (entry.outcome === INDEXING_OUTCOME.FAILED) {
      failedCount += 1;
    } else {
      unsupportedCount += 1;
    }

    if (entry.outcome !== INDEXING_OUTCOME.INDEXED && entry.reasonCode) {
      reasonCodes.add(entry.reasonCode);
    }
  }

  const unexpectedSnapshotIds = [...ledger.keys()].filter(
    (snapshotId) => !expected.has(snapshotId),
  );

  return {
    expectedCount: expected.size,
    terminalCount,
    indexedCount,
    failedCount,
    unsupportedCount,
    failureReasons: [...reasonCodes].sort(),
    missingSnapshotIds,
    unexpectedSnapshotIds,
    complete:
      missingSnapshotIds.length === 0 && terminalCount === expected.size,
  };
}

/** A snapshot is visible only after indexing and publication are both complete. */
function canExposeSnapshot(
  snapshotId: string,
  manifestSnapshots: readonly ManifestSnapshot[],
  outcome: IndexingOutcome,
  publication: PublicationFacts,
): boolean {
  if (
    !snapshotId ||
    outcome !== INDEXING_OUTCOME.INDEXED ||
    !isPublicationAuthorized(publication)
  ) {
    return false;
  }

  return manifestSnapshots.some(
    (snapshot) => snapshot.snapshotId === snapshotId,
  );
}

export {
  INDEXING_CLAIM_STATUS,
  INDEXING_OUTCOME,
  INDEXING_REASON_CODE,
  PAGE_CAPTURE_STATUS,
  canExposeSnapshot,
  isTerminalIndexingOutcome,
  reconcileManifest,
};

export type {
  IndexingOutcome,
  ManifestReconciliation,
  ManifestSnapshot,
  NonTerminalIndexingOutcome,
  SnapshotLedgerEntry,
  TerminalIndexingOutcome,
};
