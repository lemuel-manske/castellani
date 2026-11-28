import {
  reconcileManifest,
  type ManifestReconciliation,
  type ManifestSnapshot,
  type SnapshotLedgerEntry,
} from "../domain/index.js";

import type { IndexingLedger } from "../ports/indexing-ledger.js";

async function reconcileArchiveManifest(
  snapshots: readonly ManifestSnapshot[],
  ledger: IndexingLedger,
): Promise<ManifestReconciliation> {
  const entries: SnapshotLedgerEntry[] = [];

  for (const snapshot of snapshots) {
    const entry = await ledger.get(snapshot.snapshotId);

    if (entry !== undefined) {
      entries.push(entry);
    }
  }

  return reconcileManifest(snapshots, entries);
}

export { reconcileArchiveManifest };
