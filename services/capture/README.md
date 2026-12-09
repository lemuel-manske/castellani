# Capture

Capture executes page-level web captures for Castellani using `libs/crawler` for browser execution, WARC recording, and WACZ packaging. Its distributed frontier remains the authority for URL admission, task ownership, retries, and crawl completion; browser execution does not schedule work independently.

## Development

> [!NOTE]
> On Linux, `certutil` from `libnss3-tools` must be available so Chromium can trust the attempt-local recorder CA without disabling TLS verification. Each capture attempt owns its recorder process, browser profile, and output directory.

Install the matching Playwright browser with `uv run playwright install chromium`.

- `make install`: download dependencies.
- `make test-infra-up`: start isolated DynamoDB Local, MinIO, and RabbitMQ.
- `make test-infra-down`: stop local dependencies.
- `make run-capture-worker`: start the Capture worker API and background worker runtime.
- `make run-login-worker`: start the dedicated interactive-login manager.
- `make fmt`: format and lint the Python service.
- `make test-unit`: run unit tests.
- `make test-integration`: run tests requiring local infra.
- `make test`: runs both unit and integration tests.
- `make check`: run static analysis.

The crawler library uses pywb as an HTTP(S) recording proxy. The runtime uses a durable RabbitMQ command queue and a DynamoDB-backed transactional outbox; publisher confirms are required before an outbox record is marked as published.

## Configuration

| Variable | Description |
|---|---|
| `CAPTURE_AWS_REGION` | AWS SDK region |
| `CAPTURE_AWS_ACCESS_KEY_ID` | AWS SDK access key |
| `CAPTURE_AWS_SECRET_ACCESS_KEY` | AWS SDK secret key |
| `CAPTURE_DYNAMODB_ENDPOINT_URL` | DynamoDB endpoint |
| `CAPTURE_S3_ENDPOINT_URL` | S3 endpoint |
| `CAPTURE_RABBITMQ_URL` | RabbitMQ endpoint |
| `CAPTURE_CONTRACTS_DIR` | Directory containing JSON Schema contracts |
| `CAPTURE_BROWSER_SLOT_COUNT` | Maximum concurrent browser slots. Defaults to 10 |
| `CAPTURE_HOST_REQUEST_INTERVAL_SECONDS` | Minimum deployment-wide interval between page captures for the same host. Defaults to 1 second; set to 0 to disable |
| `CAPTURE_FAULT_INJECTION_LATENCY_SECONDS` | Adds latency before page capture for failure demonstrations. Defaults to 0 |
| `CAPTURE_FAULT_INJECTION_FAILURE_RATE` | Probability from 0 to 1 that the selected capture fault point fails. Defaults to 0 |
| `CAPTURE_FAULT_INJECTION_ARCHIVE_ID` | Optional archive ID to limit injected faults to one archive. Empty applies them to every archive |
| `CAPTURE_FAULT_INJECTION_POINT` | `capture.page` fails before capture; `capture.artifact_persisted` fails after the WARC artifact is staged, for compensation demonstrations. Defaults to `capture.page` |
| `CAPTURE_LEASE_DURATION_SECONDS` | Capture lease duration. Defaults to 60 seconds |

For a deterministic partial-effect failure in a local Compose deployment, configure
`CAPTURE_FAULT_INJECTION_FAILURE_RATE=1`,
`CAPTURE_FAULT_INJECTION_POINT=capture.artifact_persisted`, and set
`CAPTURE_FAULT_INJECTION_ARCHIVE_ID` to the target archive. To add latency instead,
set `CAPTURE_FAULT_INJECTION_LATENCY_SECONDS` (for example, `90`). Restart the
Capture worker after changing these variables. Leave the failure rate and latency
at `0` to disable injection.
| `CAPTURE_OUTBOX_LEASE_SECONDS` | Outbox lease duration. Defaults to 30 seconds |
| `CAPTURE_OUTBOX_POLL_SECONDS` | Outbox polling interval. Defaults to 0.5 seconds |
| `CAPTURE_OUTBOX_RETRY_SECONDS` | Outbox retry delay. Defaults to 5 seconds |
| `CAPTURE_ARTIFACT_DIRECTORY` | Local artifact staging directory. Defaults to `/tmp/castellani/capture` |
| `CAPTURE_AUTH_PROFILE_KEY` | Base64-encoded 32-byte application key used to protect authenticated browser profiles for the login manager and capture workers |
| `CAPTURE_LOGIN_PORT` | Interactive-login manager listen port. Defaults to 8010 |
| `CAPTURE_SESSION_TTL_SECONDS` | Interactive session lifetime. Defaults to 1800 seconds |
| `CAPTURE_LOGIN_MAX_SESSIONS` | Concurrent interactive browsers per manager. Defaults to 4 |
