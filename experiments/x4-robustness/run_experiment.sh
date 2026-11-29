#!/usr/bin/env bash
# X4 robustness harness. For each rig (mcp, anvil): bring up app+edge+bind_gate+gateway+intermediary,
# then for each body-rewriting intermediary (TRANSFORM in meta,reserialize,trace) and each body-binding
# level (BIND_LEVEL in g3,g4) recreate those two containers and run the N-honest + attack battery.
# Reuses the real server-everything and foundry anvil images. Ports 18510/18511 (mcp), 18520/18521 (anvil).
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-python3}"
export KEYS_DIR="${KEYS_DIR:-$(cd ../../harness/keys && pwd)}"
export N_HONEST="${N_HONEST:-200}"
export N_ATTACK="${N_ATTACK:-20}"
TRANSFORMS="${TRANSFORMS:-meta reserialize trace}"
LEVELS="${LEVELS:-g3 g4}"
echo "KEYS_DIR=$KEYS_DIR  N_HONEST=$N_HONEST  N_ATTACK=$N_ATTACK"

wait_http () {  # url  (any HTTP response, incl 4xx, means the listener is up)
  for _ in $(seq 1 60); do
    if curl -s -o /dev/null -m 2 "$1"; then return 0; fi
    sleep 1
  done
  echo "timeout waiting for $1" >&2; return 1
}

run_rig () {
  local rig="$1" compose="$2" pproxy="$3" pgw="$4" logdir="$5" appc="$6"
  echo "########## RIG: $rig ##########"
  mkdir -p "$logdir"; : > "$logdir/verifier.jsonl"; : > "$logdir/bind_gate.jsonl"; : > "$logdir/proxy.jsonl"
  BIND_LEVEL=g3 TRANSFORM=reserialize docker compose -f "$compose" up -d
  wait_http "http://127.0.0.1:${pgw}/" || true
  wait_http "http://127.0.0.1:${pproxy}/" || true
  sleep 3
  for transform in $TRANSFORMS; do
    TRANSFORM="$transform" docker compose -f "$compose" up -d --force-recreate intermediary
    wait_http "http://127.0.0.1:${pproxy}/" || true
    sleep 2
    for level in $LEVELS; do
      echo "---- $rig / $transform / $level ----"
      BIND_LEVEL="$level" docker compose -f "$compose" up -d --force-recreate bindgate
      sleep 2
      "$PY" driver_x4.py "$rig" "$level" "$transform" "$pproxy" "$pgw" "$logdir" "$appc" "$(pwd)/runs"
    done
  done
  docker compose -f "$compose" down -v
}

run_rig mcp   docker-compose.mcp.yml   18511 18510 "$(pwd)/logs-mcp"   x4-mcp-app
run_rig anvil docker-compose.anvil.yml 18521 18520 "$(pwd)/logs-anvil" x4-anvil-app
echo "DONE"
