# API Gateway

The API Gateway is the stateless public HTTP entry point for the application.

It routes client requests to the services that own their operations and state.

## Development

Requires Go 1.25.4. From `services/gateway`:

- `make install`: download dependencies.
- `make run`: start the Gateway.
- `make fmt`: format Go code.
- `make test`: run service-local tests.
- `make check`: verify the OpenAPI artifact, run static analysis, and build the Gateway.
- `make openapi`: regenerate [`contracts/openapi/api.yaml`](../../contracts/openapi/api.yaml) from the Gateway's route registrations.

## Configuration

| Variable |  Description |
|---|---|
| `GATEWAY_PORT` | Listen port |
| `GATEWAY_COORDINATOR_URL` | HTTP(S) origin of the Archive Coordinator |
| `GATEWAY_CAPTURE_URL` | HTTP(S) origin of the Capture service |
| `GATEWAY_SEARCH_URL` | HTTP(S) origin of the Search service |
| `GATEWAY_PRIVATE_PASSWORD` | Enables cookie imports and requires HTTP Basic auth (`castellani` and this password) on the main Gateway, except health checks |
| `GATEWAY_REPLAY_ORIGIN` | Separate origin for inline replay in private mode. Compose defaults to `http://replay.localhost:${GATEWAY_PORT}` |
| `GATEWAY_UPSTREAM_TIMEOUT` | Upstream HTTP request deadline. Defaults to 5s |
| `GATEWAY_STREAM_TIMEOUT` | WACZ transfer deadline. Defaults to 30m |
| `GATEWAY_SHUTDOWN_TIMEOUT` | Graceful shutdown deadline. Defaults to 10s |
