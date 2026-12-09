#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

compose=(docker compose -f docker-compose.yaml -f scripts/demo.compose.yaml)

export CAPTURE_PORT=0
export CAPTURE_BROWSER_SLOT_COUNT=10
export CAPTURE_HOST_REQUEST_INTERVAL_SECONDS=1
export CAPTURE_FAULT_INJECTION_LATENCY_SECONDS=0
export CAPTURE_FAULT_INJECTION_FAILURE_RATE=0
export CAPTURE_FAULT_INJECTION_ARCHIVE_ID=
export CAPTURE_FAULT_INJECTION_POINT=capture.page

usage() {
    cat <<'HELP'
Uso: ./scripts/demo.sh <comando>

  up       Sobe a stack da demo e aguarda os serviços ficarem prontos.
  normal   Volta a um worker, dez vagas e nenhuma falha injetada (R1/R3).
  r2       Configura três workers, duas vagas e oito segundos de latência.
  r4       Configura três workers na mesma fila, sem falha injetada.
  r5       Configura um worker com cinco segundos de latência e 100% de falha.
  r6-down  Restaura o cenário normal e para só o RabbitMQ.
  r6-up    Religa só o RabbitMQ e aguarda a recuperação.
  slots    Mostra as reservas válidas no DynamoDB; use com watch -n 1.
  status   Mostra o estado dos containers.

Termine o arquivamento anterior antes de trocar de cenário.
HELP
}

configure_workers() {
    local replicas=$1

    if [[ -z $("${compose[@]}" ps -q --status running gateway) ]]; then
        printf 'Gateway parado. Rode ./scripts/demo.sh up primeiro.\n' >&2
        return 1
    fi

    "${compose[@]}" start --wait --wait-timeout 90 rabbitmq
    "${compose[@]}" up -d --no-deps --wait --wait-timeout 90 \
        --scale "capture-worker=$replicas" capture-worker
}

if (( $# > 1 )); then
    usage >&2
    exit 2
fi

case "${1:-help}" in
    up)
        "${compose[@]}" up -d --build --wait --scale capture-worker=1
        ;;
    normal)
        configure_workers 1
        ;;
    r2)
        export CAPTURE_BROWSER_SLOT_COUNT=2
        export CAPTURE_HOST_REQUEST_INTERVAL_SECONDS=0
        export CAPTURE_FAULT_INJECTION_LATENCY_SECONDS=8
        configure_workers 3
        printf '\nPainel: watch -n 1 ./scripts/demo.sh slots\n'
        printf 'No Posting, edite a requisição R4 sem salvar: /links/5/0 e maxPages: 5.\n'
        ;;
    r4)
        export CAPTURE_HOST_REQUEST_INTERVAL_SECONDS=0
        configure_workers 3
        ;;
    r5)
        export CAPTURE_FAULT_INJECTION_LATENCY_SECONDS=5
        export CAPTURE_FAULT_INJECTION_FAILURE_RATE=1
        configure_workers 1
        ;;
    r6-down)
        if [[ -z $("${compose[@]}" ps -aq --status exited rabbitmq) ]]; then
            configure_workers 1
            "${compose[@]}" stop rabbitmq
        fi
        printf '\nEnvie agora a requisição R6 no Posting. Depois rode ./scripts/demo.sh r6-up.\n'
        ;;
    r6-up)
        "${compose[@]}" start --wait --wait-timeout 90 rabbitmq
        ;;
    slots)
        "${compose[@]}" exec -T capture-worker /app/.venv/bin/python - < scripts/demo-slots.py
        ;;
    status)
        "${compose[@]}" ps -a
        ;;
    help|-h|--help)
        usage
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
