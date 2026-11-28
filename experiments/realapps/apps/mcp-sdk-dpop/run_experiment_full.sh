#!/usr/bin/env bash
# W24 orchestrator (FULL request handler, createMcpHandler): base run + 2 reruns on freshly restarted containers. One topology at a time.
# Baseline (unpatched PR) attack/replay/future-iat/overhead; fixed (cdig) and fixed (hdr) batteries
# and overhead. Ports 18300-18302, containers w24-mcpsdk-*.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RA="$(cd "$HERE/../.." && pwd)"                    # experiments/realapps
RUNS="$RA/runs/mcp-sdk-dpop-full"
HARNESS=${BH_ROOT}/harness
PY="${PY:-python3}"   # needs cryptography (harness/minter/requirements.txt)
OVER_N="${OVER_N:-500}"

drive() { FULL=1 PYTHONPATH="$HARNESS" BH_KEYS_DIR="$HARNESS/keys" PORT="$1" PORT2="$2" \
          "$PY" -I "$RA/scripts/mcp_sdk_dpop_driver.py" "${@:3}"; }

compose() { ( cd "$HERE" && docker compose "$@" ); }
up()   { compose up -d "$@" >/dev/null 2>&1; sleep 3; }
down() { compose down >/dev/null 2>&1 || true; }

for REP in base rerun1 rerun2; do
  OUT="$RUNS/$REP"; rm -rf "$OUT"; mkdir -p "$OUT"
  echo "############## REP=$REP ##############"

  echo "--- baseline topology (unpatched PR) ---"
  down
  APP_IMAGE=w24-mcpsdk-full:baseline FIX_MODE=off up app app2 gw
  drive 18300 18301 attack_baseline "$OUT"
  drive 18302 18301 attack_nginx    "$OUT"     # same attack behind nginx reverse proxy
  drive 18300 18301 replay_window   "$OUT"
  drive 18300 18301 future_iat      "$OUT"
  drive 18300 18301 overhead        "$OUT" off "$OVER_N"

  echo "--- fixed topology: cdig (body digest) ---"
  down
  APP_IMAGE=w24-mcpsdk-full:fixed FIX_MODE=cdig up app app2
  drive 18300 18301 fix_cdig  "$OUT"
  drive 18300 18301 overhead  "$OUT" cdig "$OVER_N"

  echo "--- fixed topology: hdr (SEP-2243 header binding) ---"
  down
  APP_IMAGE=w24-mcpsdk-full:fixed FIX_MODE=hdr up app app2
  drive 18300 18301 fix_hdr   "$OUT"
  drive 18300 18301 overhead  "$OUT" hdr "$OVER_N"

  down
  echo "REP=$REP summary:"; cat "$OUT/summary.json"
done
echo "ALL DONE"
