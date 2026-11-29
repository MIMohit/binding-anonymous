#!/usr/bin/env bash
# X3 binding-granularity driver harness. For each rig (mcp, anvil): bring up edge+bind_gate+app,
# then for each level g1..g4 recreate the bind_gate with that BIND_LEVEL and run the attack battery.
# Reuses the real @modelcontextprotocol/server-everything 2.3.0 and foundry anvil images. Ports 18410/18420.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-python3}"

wait_http () {  # url
  for _ in $(seq 1 60); do
    if curl -s -o /dev/null -m 2 "$1"; then return 0; fi
    sleep 1
  done
  echo "timeout waiting for $1" >&2; return 1
}

run_rig () {
  local rig="$1" compose="$2" port="$3" logdir="$4" appc="$5"
  echo "########## RIG: $rig ##########"
  mkdir -p "$logdir"; : > "$logdir/verifier.jsonl"; : > "$logdir/bind_gate.jsonl"
  BIND_LEVEL=g1 docker compose -f "$compose" up -d
  wait_http "http://127.0.0.1:${port}/" || true
  sleep 3
  for level in g1 g2 g3 g4; do
    echo "---- $rig / $level ----"
    BIND_LEVEL="$level" docker compose -f "$compose" up -d --force-recreate bindgate
    sleep 2
    "$PY" driver.py "$rig" "$level" "$port" "$logdir" "$appc" "$(pwd)/runs"
  done
  docker compose -f "$compose" down -v
}

run_rig mcp   docker-compose.mcp.yml   18410 "$(pwd)/logs-mcp"   x3-mcp-app
run_rig anvil docker-compose.anvil.yml 18420 "$(pwd)/logs-anvil" x3-anvil-app
echo "DONE"
