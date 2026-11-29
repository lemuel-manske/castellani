# TODO

## Rule

FINISH THIS PROJECT. Close only the items below, verify them, and stop. Do not open new gaps or keep improving things after this list is empty. Anything outside this list goes in `FUTURE.md`.

- [x] ADR-0019: expose a client-facing indexing failure reason separate from capture failures.
- [x] ADR-0022: persist outcomes for blocked auth, unsupported content, and partial captures.
- [x] ADR-0014: add a general pre-publication abort trigger beyond seed failure and manifest mismatch.
- [x] ADR-0022: add per-host politeness/rate limiting.
- [ ] Resolve the remaining ADR contradictions: DLQ business reconciliation (0020), pywb/acceptance-gate ordering (0026), and stack-level F5 100-contender coverage (0021/0018).
- [ ] ADR-0023/0027/0029: deploy self-hosted ReplayWeb.page with replay URL resolution, byte ranges, and snapshot navigation.
- [ ] ADR-0026: complete the capture acceptance gate: authenticated JS-rendered recording, WACZ replay, interrupted-write test, and Browsertrix comparison.
- [ ] ADR-0009: complete the cross-service async, container-failure, broker-outage, and recovery matrix.
- [ ] Run one full live e2e pass.

Later:

- [ ] ADR-0018: add fault injection, F1–F8 scenarios, metrics, and structured fault/correlation logging.
