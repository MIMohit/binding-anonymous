#!/bin/bash
# W24 driver (replaces task3_run.sh, which needs bash 4 `declare -A`; macOS ships bash 3.2).
# ONE topology up at a time. Run from anywhere.  Usage: w24_run_all.sh [phase ...]
#   phases: frr (dbpm/dapm x 4 fw x 6 scenarios, scenario maps), e7 (dbpm/dapm x 8 nginx sources),
#           ctrl (bedge/da/db x 4 fw, all scenarios in one topology, same-day controls),
#           idmap (dbpm/dapm x 4 fw, all scenarios, IDENTITY map: isolates the encoder fixes from the map)
set -uo pipefail
cd ${BH_ROOT}/harness
G=../experiments/gaps/pathmap; S=$G/scripts; M=$G/maps
FWS="fastapi express spring aspnet"
LOG=$G/w24_progress.log
log(){ echo "[$(date +%H:%M:%S)] $*" | tee -a $LOG; }
mapfor(){ case $1 in S1-*) echo S1-strip-prefix.json;; S2-*) echo S2-version-rewrite.json;; *) echo identity.json;; esac; }
lc(){ echo "$1" | tr 'A-Z' 'a-z'; }
for phase in "${@:-frr e7 ctrl idmap}"; do for ph in $phase; do
log "PHASE $ph START"
case $ph in
frr)
  for cfg in dbpm dapm; do for fw in $FWS; do
    for scen in S0-identity S1-strip-prefix S2-version-rewrite S3-trailing-slash S4 S5-h2-to-h1; do
      d=$G/runs/frr/$cfg/w23-frrpm-$cfg-$fw-$(lc $scen)
      if grep -q "ok=" $d/status.txt 2>/dev/null && [ -s $d/frr.jsonl ]; then log "skip done $cfg $fw $scen"; continue; fi
      $S/run_frr_pm.sh "$cfg" "$fw" "$scen" "$M/$(mapfor $scen)" >>$LOG 2>&1
      log "FRR $cfg $fw $scen -> $(cat $d/status.txt 2>/dev/null)"
    done
  done; done;;
e7)
  for cfg in dbpm dapm; do for fw in $FWS; do for ov in ovoff ovon; do
    src=ngx-$fw-$ov
    $S/run_e7_pm.sh "$cfg" "$fw" "$src" >>$LOG 2>&1
    log "E7 $cfg $src -> $(cat $G/runs/e7/$cfg/w23-e7pm-$cfg-$src/status.txt 2>/dev/null)"
  done; done; done;;
ctrl)
  for cfg in bedge db da; do for fw in $FWS; do
    $S/run_frr_pm.sh "$cfg" "$fw" S "$M/identity.json" >>$LOG 2>&1
    log "CTRL $cfg $fw -> $(cat $G/runs/frr/$cfg/w23-frrpm-$cfg-$fw-s/status.txt 2>/dev/null)"
  done; done;;
idmap)
  for cfg in dbpm dapm; do for fw in $FWS; do
    # cfg dir must differ from the scenario-map runs: run as scenario prefix "S" (all) with identity map
    $S/run_frr_pm.sh "$cfg" "$fw" S "$M/identity.json" >>$LOG 2>&1
    log "IDMAP $cfg $fw -> $(cat $G/runs/frr/$cfg/w23-frrpm-$cfg-$fw-s/status.txt 2>/dev/null)"
  done; done;;
esac
log "PHASE $ph DONE"
done; done
log "ALL DONE"
