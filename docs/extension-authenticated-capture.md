# Backend plan: authenticated capture from a browser extension

Status: proposed. This would replace the remote login flow in [ADR-0015](adr/0015-interactive-authenticated-capture.md) and [ADR-0028](adr/0028-interactive-auth-infrastructure.md).

## User flow

1. The user signs in on the target site in their own browser and chooses **Crawl with this session**. The extension sends the seed URL and explicitly approved site cookies to Castellani's Gateway. The first version supports cookie-based authentication for one approved hostname.
2. Once Capture binds the imported state to the run, workers start at the seed and continue through link discovery, capture, WACZ generation, and publication automatically.
3. If a page hits a recognizable rejection, the user can refresh the session or keep the pages already captured, subject to the existing mandatory-seed rule. A `200` login page or a redirect ending at one can still go undetected; the first version assumes the imported session works and adds no site-specific detection.

## Gateway and contracts

- Use `POST /archives` for both kinds of crawl. The existing request starts a public crawl; an optional `browserSession` field with a non-empty list of cookie records selects authenticated admission. Reject an empty import rather than starting a public crawl. Apply authorization and payload limits to the credential-bearing branch. Keep the request body out of logs and return the existing archive admission shape and `202` once admission is durable.
- Replace public `authGeneration` input with server-managed generations. Require an idempotency key for admission and an authenticated caller for requests that include credentials. Bind credential-bearing retries to the caller and original request; changed input with the same key must conflict.
- Add an archive-scoped refresh operation (proposed `PUT /archives/{archiveId}/auth`). Keep the existing auth-wait read and continue operations. Use the current generation to fence concurrent refreshes.
- Gateway sends raw cookie records only to Capture over the protected internal HTTP path. Coordinator, RabbitMQ, logs, traces, API responses, and problems carry no credentials. Regenerate the public OpenAPI contract and update message contracts only where the new admission reference requires it.

## Coordinator and admission

Today, [Coordinator allocates the archive ID and writes the `StartCrawl` outbox entry during admission](../services/coordinator/adapters/persistence/dynamodb/archive.go#L21). [Capture's existing renewal store requires a run to exist](../services/capture/src/adapters/persistence/dynamodb/session.py#L122). Therefore, the initial import needs a staging step separate from renewal.

1. **Stage:** Gateway asks Capture to validate and encrypt the cookie snapshot. Capture returns an opaque import reference bound to the caller, seed, approved scope, and admission key. The client does not get the reference. Capture keeps idempotency metadata separately from the expiring credentials so a retry after a lost response can still recover the original admission.
2. **Admit:** Gateway submits the crawl options and the opaque reference to Coordinator. Coordinator records one archive and one outbox command using its existing idempotent admission transaction. The authenticated start command carries the reference, not a caller-supplied generation number.
3. **Bind:** Capture consumes the reference for that archive and initializes the run, first generation, and seed work as a recoverable operation. Replaying the command for the same archive is safe; using the reference for another archive fails. An expired or missing reference must leave the authenticated run awaiting a fresh import, with no anonymous seed attempt. Sweep credentials staged for admissions that never reach Coordinator.

Keep the current publication/compensation decision and mandatory-seed rule. Once Capture has bound the import, the seed follows the ordinary worker path.

## Capture and crawler

- Extract profile storage and generation activation from the remote login manager. Continue using encrypted profile storage and isolated Playwright contexts. For authenticated tasks, missing or unreadable state must pause or fail explicitly: [the existing loader](../services/capture/src/application/capture/auth.py#L11) defaults to an anonymous context when it finds no profile.
- Write the encrypted profile before atomically activating its generation and recording durable work to resume eligible pages. Make refresh retryable, reject stale concurrent refreshes, and fence discovery and artifact commits against the generation used by the worker. Previously committed captures remain valid; attempts still running on the replaced generation cannot commit.
- Keep `401`/`403` as automatic rejection signals and use the existing page-level wait for renewal. Admit discovered links as part of ordinary worker processing.
- Validate cookie attributes without widening their scope. Start with a single HTTPS hostname and reject cookie scopes the crawler cannot faithfully and safely reproduce. Keep authenticated navigation in scope; apply redirect, subresource, and private-network policy at actual egress. Keep secret material out of diagnostics and delete profiles on expiry, cancellation, or completion once workers can no longer use them.
- Session import and refresh accept cookies only. Importing `localStorage`, `sessionStorage`, IndexedDB, or whole browser profiles is out of scope.

## Search, replay, and deployment

- Preserve the existing capture/indexing and WACZ publication pipeline. Search results, replay, downloads, and raw artifacts must share the authenticated archive's access boundary; enforce this before enabling the feature. If existing endpoints are reachable without that boundary, gate or disable them for authenticated archives until access is implemented. Replay should use an isolated origin and stay offline from the live target.
- Keep diagnostic metrics and audit events to identifiers, outcomes, and timing. Treat raw WARC/WACZ as potentially credential-bearing; public export is out of scope until a safe export policy is tested.
- Drain or explicitly cancel live remote login sessions before cutover. Preserve existing archive data and handle in-flight runs and old queued commands during rollout. Then remove `/sessions` and its browser proxy, the `capture-login` process, noVNC assets/config, and session-only storage and reconciliation paths. Keep the auth profile bucket, keys, and metadata needed by active imported runs.

## Implementation order and verification

1. Extend the archive admission contract and define refresh, including deployment access control and the staged-import lifetime.
2. Implement staged imports and restart-safe admission across Gateway, Coordinator, and Capture. Verify timeout/retry at each handoff, duplicate commands, expired imports, concurrent refresh, and no anonymous fallback.
3. Verify that a protected seed and linked page are captured automatically and included in WACZ. Exercise renewal after a mid-run rejection and continue without renewal. Verify public crawls still follow their existing path through the same endpoint.
4. Verify that secrets cannot appear in RabbitMQ, logs, or errors, that credentials are never sent off scope, and that unauthorized clients cannot retrieve indexed text, replay, or downloads. Then remove the remote login path and switch clients over.
