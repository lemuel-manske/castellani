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

Register endpoints beside their handlers with `transport.Register`. Use typed inputs and outputs for generated schemas, and `transport.HTTP` when a handler needs the native response writer.

Commit the regenerated spec with public API changes. CI checks that it matches the Gateway source.
Health probes, replay assets, and the browser's VNC transport are outside the public API contract.

## Configuration

| Variable |  Description |
|---|---|
| `GATEWAY_PORT` | Listen port |
| `GATEWAY_COORDINATOR_URL` | HTTP(S) origin of the Archive Coordinator |
| `GATEWAY_CAPTURE_URL` | HTTP(S) origin of the Capture service |
| `GATEWAY_CAPTURE_LOGIN_URL` | HTTP(S) origin of the internal Capture interactive-login manager |
| `GATEWAY_SEARCH_URL` | HTTP(S) origin of the Search service |
| `GATEWAY_UPSTREAM_TIMEOUT` | Upstream HTTP request deadline. Defaults to 5s |
| `GATEWAY_STREAM_TIMEOUT` | WACZ transfer deadline. Defaults to 30m |
| `GATEWAY_SHUTDOWN_TIMEOUT` | Graceful shutdown deadline. Defaults to 10s |
