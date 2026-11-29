import type { OutboxEntry } from "./outbox.js";

interface ArchiveManifest {
  archiveId: string;
  manifestDigest: string;
  collectionId: string;
  snapshotIds: string[];
}

interface ManifestLedgerEntry extends ArchiveManifest {
  snapshotCount: number;
  processedMessageIds: string[];
}

interface ManifestLedger {
  get(archiveId: string): Promise<ManifestLedgerEntry | undefined>;

  record(
    manifest: ArchiveManifest,
    messageId: string,
    outboxEntries?: OutboxEntry[],
  ): Promise<void>;

  contains(
    archiveId: string,
    snapshotId: string,
    collectionId?: string,
  ): Promise<boolean>;
}

export type { ArchiveManifest, ManifestLedger, ManifestLedgerEntry };
