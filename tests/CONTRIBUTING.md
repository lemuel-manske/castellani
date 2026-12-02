# Rules

- Start a fresh Compose stack for every E2E test; tear it down, including volumes, before the next test starts.
- Keep E2E tests serial. A per-test stack uses a shared Compose project name and suite-owned host ports, so it cannot safely run concurrently.
- Let per-test stack teardown discard service state. Add explicit cleanup only for resources outside the Compose stack lifecycle.
- Write Gherkin headers as behavior proposals: `Given a valid website ...`.
- Describe observable domain outcomes: admitted archive, captured pages, published WACZ, searchable snapshot.
- Isolate mutable state with generated, test-specific idempotency keys and IDs.
- Never use loops or branching (`if`, `switch`) in tests; put that work in `internal/testutil` helpers.
- Assert through documented APIs and message contracts; do not import service internals.
- Keep each scenario readable and focused on one behavior.
- Restart a service only through `TestEnv.RestartService`, and create a service outage only through `TestEnv.WithServiceStopped`.
- Keep restartable services on suite-owned fixed host ports; only scaled services may use ephemeral ports.
- Keep `pull_policy: build` on every locally built service in `tests/compose.yaml` so the suite runs current source instead of a stale image.
- Treat the capture-worker replica count as a per-stack constant; do not rescale it from individual tests.
