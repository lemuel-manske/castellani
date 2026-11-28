import { expect, it } from "vitest";

import { searchPublishedDocuments } from "../../src/application/searchPublishedDocuments.js";
import {
  emptyPublicationFacts,
  recordPublicationDecision,
  recordReplayPublished,
  type PublicationFacts,
  type SearchDocument,
} from "../../src/domain/index.js";
import type { ManifestLedger } from "../../src/ports/manifest-ledger.js";
import type { PublicationLedger } from "../../src/ports/publication-ledger.js";
import type {
  SearchDocumentCandidate,
  SearchDocumentReader,
} from "../../src/ports/search-reader.js";

const archiveId = "archive-1";

const identity = {
  archiveId,
  decisionVersion: 1,
  packageDigest: "sha256:package",
};

const authorizedFacts = recordReplayPublished(
  recordPublicationDecision(emptyPublicationFacts(), identity),
  identity,
);

const factsByArchive = new Map<string, PublicationFacts>([
  [archiveId, authorizedFacts],
]);

const publicationLedger = {
  get: async (id: string) => factsByArchive.get(id) ?? emptyPublicationFacts(),
} as unknown as PublicationLedger;

const manifestLedger = {
  contains: async () => true,
} as unknown as ManifestLedger;

function candidate(
  snapshotId: string,
  cursor: string,
): SearchDocumentCandidate {
  const document: SearchDocument = {
    archiveId,
    snapshotId,
    url: `https://example.com/${snapshotId}`,
    finalUrl: `https://example.com/${snapshotId}`,
    capturedAt: "2026-01-01T00:00:00.000Z",
    title: snapshotId,
    description: snapshotId,
    text: "matching phrase",
    language: "en",
  };

  return {
    document,
    score: 1,
    snippet: "matching phrase",
    cursor,
  };
}

it("returns every authorized candidate in the final reader page", async () => {
  const reader = {
    search: async () => ({
      candidates: [
        candidate("snapshot-1", "cursor-1"),
        candidate("snapshot-2", "cursor-2"),
      ],
      nextCursor: null,
    }),
  } as unknown as SearchDocumentReader;

  const page = await searchPublishedDocuments(
    { text: "matching phrase", limit: 10 },
    reader,
    publicationLedger,
    manifestLedger,
  );

  expect(page.results.map(({ snapshotId }) => snapshotId)).toEqual([
    "snapshot-1",
    "snapshot-2",
  ]);
  expect(page.nextCursor).toBeNull();
});

it("fetches another reader page when authorized results are below the limit", async () => {
  const reader = {
    search: async (_query: unknown, _limit: unknown, cursor?: string) =>
      cursor === undefined
        ? {
            candidates: [candidate("snapshot-1", "cursor-1")],
            nextCursor: "page-2",
          }
        : {
            candidates: [candidate("snapshot-2", "cursor-2")],
            nextCursor: null,
          },
  } as unknown as SearchDocumentReader;

  const page = await searchPublishedDocuments(
    { text: "matching phrase", limit: 2 },
    reader,
    publicationLedger,
    manifestLedger,
  );

  expect(page.results.map(({ snapshotId }) => snapshotId)).toEqual([
    "snapshot-1",
    "snapshot-2",
  ]);
  expect(page.nextCursor).toBeNull();
});

it("returns the cursor after the last authorized result", async () => {
  const reader = {
    search: async () => ({
      candidates: [
        candidate("snapshot-1", "cursor-1"),
        candidate("snapshot-2", "cursor-2"),
        candidate("snapshot-3", "cursor-3"),
      ],
      nextCursor: null,
    }),
  } as unknown as SearchDocumentReader;

  const page = await searchPublishedDocuments(
    { text: "matching phrase", limit: 2 },
    reader,
    publicationLedger,
    manifestLedger,
  );

  expect(page.results.map(({ snapshotId }) => snapshotId)).toEqual([
    "snapshot-1",
    "snapshot-2",
  ]);
  expect(page.nextCursor).toBe("cursor-2");
});
