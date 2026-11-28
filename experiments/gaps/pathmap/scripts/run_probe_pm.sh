#!/bin/bash
# W24: run probe_pct25.py against one (cfg, fw) topology (identity map). Run from binding/harness.
# Usage: run_probe_pm.sh <cfg:dapm|dbpm|da|db> <fw>
set -uo pipefail
cfg=$1; fw=$2
G=../experiments/gaps/pathmap; PY=orchestrator/.venv/bin/python
id=w23-pmprobe-$cfg-$fw
port=$(( 29400 + $(echo "probe-$cfg-$fw" | cksum | cut -d' ' -f1) % 150 ))
Y=$G/topos/$id.yaml; out=$G/runs/probe/$cfg/$id; rm -rf "$out"; mkdir -p "$out" $G/topos
$PY $G/scripts/make_pm_topo.py "$cfg" "$fw" "$id" "$port" > "$Y"
export BH_PROJECT_PREFIX=w23-bh-
if ! $PY -m orchestrator.up $Y --stubs off --fresh-logs --timeout 300 > "$out/up.log" 2>&1; then
  echo "UP FAILED $id" | tee "$out/status.txt"; $PY -m orchestrator.down $Y >/dev/null 2>&1; rm -rf orchestrator/generated/$id; exit 1; fi
$PY $G/scripts/probe_pct25.py --port $port --logdir logs/$id --out "$out/probe.jsonl" > "$out/probe.log" 2>&1
$PY -m orchestrator.down $Y > "$out/down.log" 2>&1
cp logs/$id/*.jsonl "$out/" 2>/dev/null || true; rm -rf orchestrator/generated/$id
echo "$cfg $fw done" | tee "$out/status.txt"
