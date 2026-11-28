# Path-map D-A / D-B: false rejection and security (W24, 2026-11-28)

## 1. Question
D-A and D-B false-reject 43.2% of legitimate traffic behind NGINX (defence/REPORT.md §5), because rewriting
gateways make the executor's internal path differ from the public URI the proof binds, and because of two
encoder seams. The paper proposes a public-to-internal **path map** as the remedy. This experiment measures
(a) how much false rejection a path map removes and (b) whether it reopens any binding hit.

## 2. What the path map changes
- **Map:** the executor rewrites its own view (route template + parameters) from internal to public path space,
  longest internal prefix first, so it is compared in the space the proof signs (D-A: the routed view sent to the
  verifier; D-B: the recomputed view MAC).
- **Encoder fixes, active even with the identity map:** `/` stays literal inside a catch-all parameter (fixes the
  catch-all `%2F` seam); the `.`/`..` guard is applied per segment; a value already holding `%2F` is not
  double-encoded (aspnet/Kestrel only).

## 3. Fixes to the W23 code made during this run
1. Topology script ran under system Python without PyYAML → venv python.
2. Topology ids contained uppercase letters (rejected by the orchestrator) → lower-cased.
3. Two scripts had wrong relative path depths (imports failed) → fixed.
4. Security re-run used ports 29600+ → moved into 29400–29549.
5. Spring `{*path}` keeps a leading `/`, so the catch-all view became `//` (one false reject per scenario) → stripped.
6. **Security bug:** the D-A path-map branch had no dot guard; all 12 dot-segment witnesses were reopened
   (116 vs 104 residual hits) → now fails closed.
7. **Security bug:** the `%25XX` collapse applied to every octet; under D-A+pm a proof for `acc%2Dalice%2D1` was
   accepted on `acc%252Dalice%252D1`, which executes a different literal id on all four frameworks (found by a
   separate probe, `scripts/probe_pct25.py`; the witness oracle does not count it because the operation name is
   unchanged) → collapse restricted to `%2F` on aspnet.

All reported numbers come from images rebuilt after these fixes. Earlier rounds are kept in `runs-prefix/` and
`runs-round2/` with their own `analysis/*_runs-*.{csv,json,md}`.

## 4. Commands (from `binding/harness`)
```
orchestrator/.venv/bin/python ../experiments/gaps/pathmap/build_pathmap.py fastapi express spring aspnet
../experiments/gaps/pathmap/scripts/w24_run_all.sh frr e7 ctrl idmap      # replaces task3_run.sh (needs bash 4)
../experiments/gaps/pathmap/scripts/run_probe_pm.sh <cfg> <fw>              # %25 collapse probe
../experiments/gaps/pathmap/scripts/run_frr_pm.sh <cfg> <fw> S maps/combined-S1-S2.json combined
python3 ../experiments/gaps/pathmap/scripts/frr_analyse_pm.py
python3 ../experiments/gaps/pathmap/scripts/e7_analyse_pm.py
```

## 5. False rejection (NGINX, 4 frameworks, n = 500 per configuration, attributable = rejected where B-edge served; Wilson 95% CI)
Same-day D-A/D-B controls reproduce the original 216/500 = 43.2% exactly, per framework identical. D-A+pm and
D-B+pm are identical in every cell. Source: `analysis/frr_pm_tables.md`, `frr_pm_summary.{csv,json}`.

| scenario | D-A / D-B | +pm, identity map | **+pm, per-scenario map** | +pm, one combined S1+S2 map |
|---|---|---|---|---|
| S0 identity | 4/68 (5.9%) | 0/68 | **0/68 [0, 5.3]** | 68/68 |
| S1 strip-prefix | 68/68 | 68/68 | **0/68 [0, 5.3]** | 64/68 |
| S2 version rewrite | 64/64 | 64/64 | **0/64 [0, 5.7]** | 0/64 |
| S3 trailing slash | 68/68 | 68/68 | **68/68 [94.7, 100]** | 68/68 |
| S4 percent-encoded ids | 8/164 | 0/164 | **0/164 [0, 2.3]** | 164/164 |
| S5 h2→h1 | 4/68 | 0/68 | **0/68 [0, 5.3]** | 68/68 |
| **all** | **216/500 = 43.2% [38.9, 47.6]** | 200/500 = 40.0% [35.8, 44.4] | **68/500 = 13.6% [10.9, 16.9]** | 432/500 = 86.4% [83.1, 89.1] |

Per framework with the per-scenario map: 13.2–14.0% (was 40.3–46.5%). Non-rewriting traffic (S0+S4+S5): 16/300 → 0/300.

**Remaining causes.**
- **All 68 remaining false rejections are S3 (trailing slash):** the proof signs `/x/`, nginx strips the slash, the
  app routes `/x`. A prefix map cannot express a suffix rewrite.
- **A static map cannot serve mixed traffic.** With one combined map for all traffic, a fixed internal→public map
  names only one public alias per internal path, so only the `/api/latest` form passes and 86.4% are rejected —
  worse than no map. The 13.6% holds only when each scenario's traffic uses its own map. A general fix needs the
  gateway to convey, per request and integrity-protected, which public path it received (the executor-view contract).
- The other 16 raw failures are the frameworks' own 404/400 on `%2F` ids (fastapi, spring), which B-edge also fails.

## 6. Security (re-run of the confirmed A_leak witnesses; NGINX sources only)
169 witnesses on 8 NGINX sources, 136 honest baselines. Source: `analysis/e7_pm_tables.md`, `e7_pm_summary.json`.
- D-A+pm and D-B+pm leave **104/169**, identical to D-A/D-B (same case ids on all 8 sources); all 104 are G1
  query/body. Override, `#` and dot-segment witnesses: 0 remain. No new hits on baselines; baselines not executed
  as intended 8/136 → 0/136.
- The paper's 146/229 additionally includes the APISIX/Kong sources (60 witnesses), not re-run here (the topology
  script builds NGINX only). Note: `defence/REPORT.md` §2.1 prints 189 NGINX witnesses; its per-source table sums
  to 169 (169 + 60 = 229).
- The security re-run used the identity map only.

## 7. Limitations
- The map must be published by the gateway; here it was installed by hand per scenario.
- Trailing-slash and mixed-alias traffic are not fixable by a static prefix map (§5).
- On aspnet, a legitimate id containing `%252F` is now rejected (not part of the S4 set).
- One laptop, shared; NGINX only.

## 8. Outputs
- `analysis/frr_pm_{summary.csv,summary.json,tables.md,long.csv}`, `analysis/e7_pm_{summary.json,tables.md,long.csv}`
- `runs/frr/`, `runs/e7/`, `runs/probe/`, `runs-prefix/`, `runs-round2/` (raw `*.jsonl` gitignored)
- `w24_progress.log` (full run log); new scripts `w24_run_all.sh`, `frr_analyse_pm.py`, `e7_analyse_pm.py`,
  `probe_pct25.py`, `run_probe_pm.sh`; map `maps/combined-S1-S2.json`.
