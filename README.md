# Castellani

A self-hosted distributed system for crawling, preserving, and searching historical web content, including dynamic and authenticated pages.

Architecture and decisions: **[ADRs](docs/adr/README.md)**.

## Running it

Requires Docker Compose.

```sh
docker compose up --build
```

The Gateway is exposed at `http://localhost:8080`.

## Tracing

Open [Jaeger](http://localhost:16686) after starting Compose. Select a
`castellani-*` service and find traces to inspect HTTP calls, RabbitMQ
publication/processing and page capture. The Coordinator carries trace
context through its durable outbox; other independently dispatched work may
appear in separate traces. RabbitMQ's management interface shows current
queue depth and active consumers.

Jaeger stores traces in memory: they are lost on restart. Traces describe
completed operations, not a live worker-status dashboard. Telemetry is
best-effort and should not be needed for application readiness.
