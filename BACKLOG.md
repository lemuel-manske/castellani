# End-to-end happy-path scenario backlog

The scenarios below extend the cross-service suite under `tests/`. Status reflects `TRACKING.md`: **ready** has no listed implementation or contradiction blocker, **needs harness** has no functional blocker but requires infrastructure control the suite does not yet expose, and **blocked** depends on a gap listed in `TRACKING.md` section 2 or 3.

Each scenario uses the shared, suite-owned stack, a unique `TestEnv` idempotency-key prefix, and automatic per-test cleanup. Assertions stay at documented API or message-contract boundaries.

Scenarios 1–9, 11, and 13–18 have tests in `tests/tests/`, and compile-only checks pass. The last live run found three search-filter failures caused by expecting three indexed `fixture` pages; those tests now use single-page archives and inclusive/exclusive bounds. A live `make test` rerun is still pending.

## Already covered

- `TestArchiveLifecycle_CompletesSuccessfully` — admission returns `202`, polling reaches `COMPLETED` with three captured pages, no failures, `replay.status=READY`, and `GET /archives/{id}/wacz` returns a ZIP.
- `TestArchiveDelivery_ReturnsWACZByteRange` — `Range: bytes=0-3` returns `206` with the expected `Content-Range` and ZIP magic bytes.
- `TestArchiveSearch_FindsPublishedSnapshot` — an `archiveId`-scoped `/search` query returns the published snapshot.
- `TestArchivePages_PaginatesCapturedPages` — `/archives/{id}/pages` paginates with a cursor and each page resolves through `/snapshots/{snapshotId}`.
- `TestArchiveAdmission_RepeatedSubmissionReturnsOriginalArchive` — repeating an admission with the same idempotency key returns the original acceptance.
- `TestArchiveSubmission_*` — five request-validation negative cases.
- `TestArchive_Rearchiving_PreservesDistinctSnapshots` — two archives of the same seed URL have distinct archive/snapshot identities and remain retrievable and searchable.
- `TestArchiveSearch_*` — focused tests for result schema, unfiltered search, collection/snapshot/capture-time filters, and cursor pagination; `TestArchiveSearch_FindsPublishedSnapshot` covers the `archiveId` filter.
- `TestArchiveSearch_SnippetIsSafeHtml` — search snippets strip captured script and event-handler markup while retaining the matching text.
- `TestArchive_GatewayRestart_PreservesRun` — a run reached from the same status URL completes and remains searchable after the gateway is restarted.
- `TestArchive_CompetingConsumers_CaptureEachPageOnce` — three competing capture workers commit one snapshot per logical page and counters match the fixture.

## Implemented scenarios

Scenarios 1–9, 11, and 13–18 now have end-to-end tests in `tests/tests/`; no ready scenarios remain.

1. `TestArchive_DurableAdmission_IsImmediatelyReadable` (ADR-0010) — **test added**
   - Given a valid archive request and generated idempotency key.
   - When the client submits `POST /archives`.
   - Then the response is `202` with `Location`, `archiveId`, `statusUrl`, and `status=ACCEPTED`; an immediate `GET` on `statusUrl` returns `200` with the same `archiveId` and `replay.status=NOT_READY`.

2. `TestArchive_Polling_ShowsLifecycleProgression` (ADR-0010, ADR-0014) — **test added**
   - Given an admitted three-page archive.
   - When the client polls the status resource until it reaches a terminal state.
   - Then the observed statuses progress in lifecycle order to `COMPLETED`; `capture.captured` does not decrease; `decision=PUBLISH`; and `replay.status=READY`. The current implementation exposes `ACCEPTED`, `FINALIZING`, and `COMPLETED`; `RUNNING` is only a page-level status.

3. `TestArchive_CrawlLimit_AdmitsOnlyAllowedPages` (ADR-0013, ADR-0022) — **test added**
   - Given the three-page fixture site and a request with `maxPages=2`.
   - When the archive completes.
   - Then exactly two pages are captured, page URLs and snapshot IDs are unique, and status is `COMPLETED` rather than `COMPLETED_WITH_ERRORS`.
   - Implementation fix: manifest finalization reads snapshots from the strongly consistent base table using the closed frontier's snapshot IDs instead of an eventually consistent GSI, so a just-completed page cannot be omitted from the manifest.

4. `TestArchive_Wacz_ContainsPublishedRecords` (ADR-0023, ADR-0026, ADR-0027) — **test added**
   - Given a completed three-page archive.
   - When the client downloads `GET /archives/{id}/wacz` and opens it as a ZIP.
   - Then the package contains `datapackage.json` and gzip-compressed WARC entries whose `WARC-Target-URI` headers match every captured page.

5. `TestArchive_Wacz_DeliveryMetadataIsStable` (ADR-0027) — **test added**
   - Given a completed archive.
   - When the client issues `HEAD` and repeated `GET` requests for the WACZ.
   - Then `HEAD` returns `Accept-Ranges: bytes`, `Content-Length`, and an `ETag`; repeated `GET` responses return identical bytes and the same `ETag`.

6. `TestArchive_Rearchiving_PreservesDistinctSnapshots` (ADR-0011, ADR-0023, ADR-0029) — **test added**
   - Given two separate archives created from the same seed URL in one test.
   - When both archives complete.
   - Then their `archiveId` and `snapshotId` values differ, their `capturedAt` values differ, their `url` values match, and both snapshots remain retrievable and searchable after the second run.

7. Search query scopes and pagination (ADR-0007, ADR-0029) — **test added as focused scenarios**
   - `TestArchiveSearch_ResultsUseDocumentedSchema` verifies the documented result fields.
   - `TestArchiveSearch_UnfilteredQueryFindsPublishedPage` verifies an unfiltered query.
   - `TestArchiveSearch_FiltersByCollection` verifies `collectionId`; `TestArchiveSearch_FindsPublishedSnapshot` verifies `archiveId`.
   - `TestArchiveSearch_FiltersBySnapshot` verifies `snapshotId`.
   - `TestArchiveSearch_FiltersByCapturedFrom` and `TestArchiveSearch_FiltersByCapturedTo` verify inclusive and exclusive capture-time bounds on one-page archives.
   - `TestArchiveSearch_PaginatesPublishedResults` verifies a complete multi-result page, `limit`, and a stable `nextCursor` across two one-page archives in one collection sharing a phrase.

8. `TestArchiveSearch_SnippetIsSafeHtml` (ADR-0029) — **test added**
   - Given a fixture page containing `<script>` and `<img onerror=...>` text plus the search phrase.
   - When the client searches for the phrase.
   - Then the result snippet contains no executable HTML while still matching the query.

9. `TestArchive_CompetingConsumers_CaptureEachPageOnce` (ADR-0003, ADR-0016, ADR-0021) — **test added**
   - Given three `capture-worker` replicas consuming the same queue and a multi-page fixture.
   - When an archive completes.
   - Then each logical page has one committed snapshot, page URLs are unique, and capture counters match the fixture.
   - Harness support: the test Compose overlay starts three replicas with dynamic host ports; bootstrap waits for every replica to be healthy and for three consumers on `castellani.capture.page`. The test asserts the public page and status contracts rather than reading Capture-private frontier rows.

11. `TestArchive_GatewayRestart_PreservesRun` (ADR-0002, ADR-0005) — **test added**
    - Given an admitted archive that has not completed.
    - When the Gateway container is restarted in place by the harness.
    - Then status queries and `/search` continue through the same gateway URL and the run reaches `COMPLETED` without re-admission.
    - Harness support: restartable services use suite-owned fixed host ports; `TestEnv.RestartService` stops and starts the resolved container, waits for its health endpoint, and verifies the published URL is unchanged. The public archive status endpoint does not emit `RUNNING` in the current implementation, so the restart happens immediately after admission instead.

13. `TestArchive_OutboxDrainsAfterBrokerOutage` (ADR-0018 F6, ADR-0020) — **test added**
    - Given a website to archive while RabbitMQ is unavailable.
    - When the client admits the archive and the broker is restored.
    - Then admission returns `202`, the run reaches `COMPLETED` after recovery without re-admission, and every logical page is committed once.
    - Harness support: RabbitMQ uses a suite-owned fixed host port; `TestEnv.WithServiceStopped` stops the resolved container, runs the admission, restarts the same container, and waits for it to become healthy. The test uses only the public admission, status, and page contracts.

14. `TestArchiveSearch_StatusReportsIndexingCompletion` (ADR-0014, ADR-0019, ADR-0020) — **test added; implementation added**
    - Given a completed three-page archive.
    - When the client polls the status resource for aggregate search progress.
    - Then `search.status=READY`, `search.indexed=3`, and `search.expected=3`.
    - Implementation: Search writes a deterministic `SearchIndexingCompleted` entry to its transactional outbox after manifest reconciliation and a matching `SearchReady` entry once publication authorization is durable. Readiness is re-checked after both manifest and publication writes, so either ordering emits exactly one `SearchReady`. Coordinator applies both to the public status.

15. `TestArchiveSearch_ResultsAreNotVisibleWhileIndexingIsPending` (ADR-0019, ADR-0027) — **test added; implementation added**
    - Given a completed one-page archive.
    - When a published snapshot becomes searchable.
    - Then the status resource eventually reports one indexed of one expected snapshot and no longer reports `search.status=PENDING`.
    - The test waits for aggregate progress rather than requiring `SearchReady` before per-snapshot visibility, preserving ADR-0027's publication-before-aggregate-readiness rule.

16. `TestArchive_CrawlScope_ExcludesUnlistedOrigins` and `TestArchive_CrawlScope_AllowsConfiguredOrigins` (ADR-0022, ADR-0025) — **test added; implementation added**
    - Given a seed page linking to an origin outside the requested scope.
    - When a client archives with and without that origin in `allowedOrigins`.
    - Then the unlisted origin is excluded and the explicitly allowed origin is captured.
    - Implementation: Capture derives the run scope from `seedUrl` plus stored `allowedOrigins`, filters discovered links and rejects out-of-scope redirects before committing a snapshot.

17. `TestArchive_CrawlDepth_StopsAtSeed` (ADR-0013, ADR-0025) — **test added; implementation added**
    - Given a seed page with navigational links.
    - When a client archives it with `maxDepth=0`.
    - Then only the seed page is captured.
    - Minimum-depth correction for later shorter paths remains a separate gap.

18. `TestArchiveSubmission_RejectsUnsupportedNormalizerVersion` (ADR-0022, ADR-0025) — **test added; implementation added**
    - Given an archive request with an unsupported URL identity normalizer version.
    - When the client submits it.
    - Then admission returns an invalid archive problem instead of accepting a run that Capture would dead-letter.
    - Implementation: `normalizerVersion` is an optional public request field, Coordinator validates and fingerprints it, and it is propagated in `StartCrawl`.

## Parked

10. `TestArchive_DuplicateMessageId_HasOneEffect` (ADR-0018 F3, ADR-0020) — **parked**
    - Given a broker client able to republish a logical message with the same `messageId`.
    - When the same `StartCrawl` or `PageCaptured` message is delivered five times.
    - Then only one run, frontier task, or indexed document is committed, and counters are not inflated.
    - Parked for now: this needs a broker client or a dedicated fault-injection hook, and the scenario does not add enough coverage to justify that harness.

## Blocked by `TRACKING.md`

- A client-facing indexing failure reason separate from capture failures (ADR-0019): blocked by section 2; aggregate `SearchIndexingCompleted` and `SearchReady` are now emitted and covered by scenarios 14 and 15.
- Session lifecycle, `WAITING_FOR_AUTH`, renewal, authenticated capture, and profile protection (ADR-0015, ADR-0028): functional implementation is in place, but a live e2e scenario is still blocked by section 2; `capture-login` is deployed but is not resolved or health-checked by `infra.Start` yet.
- Per-host politeness/rate limiting and minimum-depth correction (ADR-0022, ADR-0025): blocked by section 2. Seed-origin and redirect scope are now covered by scenarios 16 and 17, and unsupported normalizer versions by scenario 18.
- Fine-grained `COMPLETED_WITH_ERRORS` outcomes (ADR-0014, ADR-0022): partially blocked by section 2; generic capture failure accounting and an explicit `auth_declined` reason exist, but unsupported-content and partial-with-missing-dependencies reasons do not.
- ReplayWeb.page URL resolution, offline replay navigation, and snapshot navigation (ADR-0023, ADR-0027, ADR-0029): blocked by section 2. Gateway byte-range delivery is already covered; the gap is replay-engine consumption.
- Full F1–F8 fault scripts, metrics, queue-based autoscaling, DLQ business reconciliation, and container/broker-outage recovery matrices (ADR-0017, ADR-0018, ADR-0020, ADR-0021): blocked by sections 2 and 3. Scenario 13 covers one harness-level broker outage through the public contracts.
