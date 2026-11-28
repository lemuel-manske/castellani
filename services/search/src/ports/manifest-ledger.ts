import type { OutboxEntry } from "./outbox.js";

interface ArchiveManifest {
  archiveId: string;
  manifestDigest: string;
  collectionId: string;
  snapshotIds: readonly string[];
}

interface ManifestLedger {
  get(archiveId: string): Promise<ArchiveManifest | undefined>;

  record(
    manifest: ArchiveManifest,
    messageId: string,
    outboxEntries?: readonly OutboxEntry[],
  ): Promise<void>;

  contains(
    archiveId: string,
    snapshotId: string,
    collectionId?: string,
  ): Promise<boolean>;
}

export type { ArchiveManifest, ManifestLedger };
