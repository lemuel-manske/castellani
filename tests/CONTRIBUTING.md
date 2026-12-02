# Rules

- Start a fresh Compose stack for every E2E test; tear it down, including volumes, before the next test starts.
- Keep E2E tests serial. A per-test stack uses fixed host ports and cannot safely run concurrently.
- Write Gherkin headers as behavior proposals: `Given a valid website ...`.
- Describe observable domain outcomes: admitted archive, captured pages, published WACZ, searchable snapshot.
- Isolate mutable state with generated, test-specific idempotency keys and IDs.
- Clean up only the data owned by the test before the stack is torn down.
- Never use loops or branching (`if`, `switch`) in tests; put that work in `internal/testutil` helpers.
- Assert through documented APIs and message contracts; do not import service internals.
- Keep each scenario readable and focused on one behavior.
- Restart a service only through `TestEnv.RestartService`, and create a service outage only through `TestEnv.WithServiceStopped`.
- Keep restartable services on suite-owned fixed host ports; only scaled services may use ephemeral ports.
- Keep `pull_policy: build` on every locally built service in `tests/compose.yaml` so the suite runs current source instead of a stale image.
- Treat the capture-worker replica count as a per-stack constant; do not rescale it from individual tests.
