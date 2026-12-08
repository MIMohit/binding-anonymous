#!/usr/bin/env bash
# X4b harness. For each real gateway (apisix, envoy, kong) x rig (mcp, anvil): bring up
# app+edge(forward-auth)+bindgate + the REAL gateway in front; then for each BIND_LEVEL (g3,g4)
# recreate bindgate and run the N-honest + attack battery THROUGH the real gateway. The MCP session
# init is sent DIRECTLY to the edge (unperturbed). Honest/attack traffic goes through the gateway.
# Reuses X4's bind_gate.py, gw/nginx.conf, real app images, and driver (driver_x4b.py).
# Ports 18600-18699. Runs are sequential with `down -v`, so gateways never collide.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-../ablation/verifier_ablate/.venv/bin/python}"
export KEYS_DIR="${KEYS_DIR:-$(cd ../../harness/keys && pwd)}"
export N_HONEST="${N_HONEST:-200}"
export N_ATTACK="${N_ATTACK:-20}"
GATEWAYS="${GATEWAYS:-apisix envoy kong}"
RIGS="${RIGS:-mcp anvil}"
LEVELS="${LEVELS:-g3 g4}"
echo "PY=$PY KEYS_DIR=$KEYS_DIR N_HONEST=$N_HONEST N_ATTACK=$N_ATTACK GATEWAYS='$GATEWAYS' RIGS='$RIGS'"

wait_http () {  # url  (any HTTP response, incl 4xx, means the listener is up)
  for _ in $(seq 1 90); do
    if curl -s -o /dev/null -m 2 "$1"; then return 0; fi
    sleep 1
  done
  echo "timeout waiting for $1" >&2; return 1
}

# edge_direct + gw ports per (gateway,rig), matching gen_compose.sh
ports_for () {
  case "$1.$2" in
    apisix.mcp) echo "18600 18601";; apisix.anvil) echo "18602 18603";;
    envoy.mcp)  echo "18610 18611";; envoy.anvil)  echo "18612 18613";;
    kong.mcp)   echo "18620 18621";; kong.anvil)   echo "18622 18623";;
    *) echo "0 0";;
  esac
}

run_cell () {
  local gw="$1" rig="$2"
  read -r pedge pgw <<< "$(ports_for "$gw" "$rig")"
  local compose="docker-compose.${gw}.${rig}.yml"
  local logdir="$(pwd)/logs-${rig}" appc="x4b-${gw}-${rig}-app"
  echo "########## GATEWAY=$gw RIG=$rig  edge=$pedge gw=$pgw ##########"
  mkdir -p "$logdir"; : > "$logdir/verifier.jsonl"; : > "$logdir/bind_gate.jsonl"
  BIND_LEVEL=g3 docker compose -f "$compose" up -d
  wait_http "http://127.0.0.1:${pedge}/" || true
  wait_http "http://127.0.0.1:${pgw}/"  || true
  sleep 4
  for level in $LEVELS; do
    echo "---- $gw / $rig / $level ----"
    BIND_LEVEL="$level" docker compose -f "$compose" up -d --force-recreate bindgate
    sleep 2
    "$PY" driver_x4b.py "$rig" "$level" "$gw" "$pgw" "$pedge" "$logdir" "$appc" "$(pwd)/runs"
  done
  docker compose -f "$compose" down -v
}

for gw in $GATEWAYS; do
  for rig in $RIGS; do
    run_cell "$gw" "$rig"
  done
done
echo "DONE"
