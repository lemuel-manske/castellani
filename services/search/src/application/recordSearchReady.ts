import { isPublicationAuthorized } from "../domain/index.js";

import type { IndexingLedger } from "../ports/indexing-ledger.js";
import type { ManifestLedger } from "../ports/manifest-ledger.js";
import type { Outbox } from "../ports/outbox.js";
import type { PublicationLedger } from "../ports/publication-ledger.js";

import { reconcileArchiveManifest } from "./reconcileArchiveManifest.js";
import { createSearchReadyOutboxEntry } from "./searchReadiness.js";

async function recordSearchReady(
  archiveId: string,
  publicationLedger: PublicationLedger,
  manifestLedger: ManifestLedger,
  indexingLedger: IndexingLedger,
  outbox: Outbox,
): Promise<void> {
  const facts = await publicationLedger.get(archiveId);

  if (!isPublicationAuthorized(facts) || facts.publicationDecision === null) {
    return;
  }

  const manifest = await manifestLedger.get(archiveId);

  if (manifest === undefined) {
    return;
  }

  const reconciliation = await reconcileArchiveManifest(
    manifest.snapshotIds.map((snapshotId) => ({ snapshotId })),
    indexingLedger,
  );

  if (!reconciliation.complete) {
    return;
  }

  await outbox.record(
    createSearchReadyOutboxEntry({
      archiveId,
      decisionVersion: facts.publicationDecision.decisionVersion,
      manifestDigest: manifest.manifestDigest,
    }),
  );
}

export { recordSearchReady };
