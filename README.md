# Binding soundness of sender-constrained API requests: artifact

Anonymous artifact for the submission *"Proof ≠ Execution: Sender-Constrained Proofs Do Not Bind the Operation in
Single-Endpoint and Layered APIs"*. It contains the
differential harness, every experiment's configuration, scripts, analysis and raw logs, and the
scripts that regenerate every figure. Every number in the paper is a LaTeX macro in
[`provenance/numbers.tex`](provenance/numbers.tex). Each macro's comment names the file in this
repository that produced it.

All experiments ran against software we deployed ourselves, in local containers built from public
release images with locally generated test keys. No third-party system was tested.

## Layout

| Path | Contents | Paper |
|---|---|---|
| `harness/` | test AS and DPoP minter, reference RFC 9449 verifier, mutation catalogue (`harness/mutator/primitives/`, each primitive with its source), raw-socket runner, binding oracle, topology orchestrator, configs for the six gateways, eight bench-API executors with their conformance suite, PDP, D-B (view MAC) implementations and shared test vectors | Sections 3, 4, 6 |
| `prevalence/` | E1 (API-description detectors) and E2 (framework method override) pipelines, pins and outputs | Appendix C |
| `experiments/kill`, `ext-gw`, `ext-fw`, `ext-routes`, `gaps`, `g3-apisix` | A_leak binding campaigns, reruns, ground truth, delta debugging | Sections 5.1–5.2 |
| `experiments/e4` | A_client authorization-soundness reproduction | Section 5.3 |
| `experiments/realapps` | real software: the official MCP TypeScript SDK DPoP gate (`apps/mcp-sdk-dpop`, with header-binding and body-digest fixes), Gitea, MCP reference server, anvil (JSON-RPC), body-digest defence on MCP and anvil, two-replica replay test, B1 survey of five DPoP libraries (`libcheck/`) | Sections 3.5, 5.1, 5.4, 9 |
| `experiments/gaps/pathmap` | path-map variant of D-A/D-B: false rejection and security re-run (`REPORT.md`) | Section 6 |
| `experiments/analysis/retrodiction` | X1: the selector-coverage criterion applied to every measured case (`classification.csv`, `CONFUSION.md`, `lemma.md`) | Sections 3.4, 8 |
| `experiments/x2-generalisation` | X2: blind prediction on 20 deployments across 13 API styles (rounds 1–3; round 3 chosen adversarially). `PREDICTIONS.md` was written before any target was built; `OBSERVED.md` and `REPORT.md` compare | Section 8, Table 7 |
| `experiments/x3-granularity` | X3: binding-granularity lattice g1–g4 (parametric body-holding hop, argument descriptor) on the MCP reference server and anvil | Section 8 |
| `experiments/x4-robustness` | X4: g3 vs g4 false rejection under three body-rewriting intermediaries. `PREREG.md` was written before the run | Section 8 |
| `experiments/x4b-real-gateways` | X4b: X4 repeated with stock production gateway features (APISIX body-transformer, Envoy Lua, Kong request-transformer) | Section 8 |
| `experiments/x5-body-rewrite-survey` | X5: do the six gateways rewrite request-body bytes by default? (byte survey, 6 gw × 2 profiles × 8 cases) | Section 8 |
| `experiments/defence`, `perf-server` | D-A / D-B / D-C security, false rejection, latency | Section 6 |
| `experiments/ablation` | claim ablation (A1), primitive and profile ablations (A4, A5), `+query`/`+digest` verifier and minter | Section 7 |
| `figures/` | figure scripts (`make_figs.py`, `make_figs2.py`) and `aggregate.json` | all figures |
| `analysis/` | shared statistics (bootstrap CI, Wilson, Cliff's δ) and figure style | Section 6, figures |
| `provenance/numbers.tex` | every reported number with its source file | all |

Each experiment folder has a `README.md` and/or `REPORT.md` describing its design and outputs.

## Raw logs

The bulky raw folders (runner, verifier and executor logs per run) are packed as `.tar.xz` next to
where they belong. [`RAW_ARCHIVES.txt`](RAW_ARCHIVES.txt) lists them. To extract them all in place:

```sh
./scripts/unpack_raw.sh
```

Analysis outputs (`*/analysis/`, `REPORT.md`, `summary.json`, CSV tables) are unpacked and can be
read directly.

## Setup

Requirements: Docker (with Compose v2), Python 3.12, Node.js 20+ (only for the library check).
Experiments were run on one 16 GB laptop.

```sh
export BH_ROOT="$(pwd)"                 # scripts and compose files resolve paths from here
cd harness
python3.12 -m venv .venv && .venv/bin/pip install -r orchestrator/requirements.txt -r minter/requirements.txt
.venv/bin/python -m minter.keys         # generates fresh test keys in harness/keys/
docker build -f verifier/Dockerfile -t bh-verifier:latest .   # bakes in keys/as_pub.jwk
```

The ablation verifier images (`bh-verifier:ablate`, `bh-verifier:ablate-<variant>`) are built by
`experiments/ablation/scripts/build_images.sh`. Executor and gateway images are built by the
orchestrator (`harness/orchestrator/README.md`).

## Quick start: the MCP binding hit and its fix (about 5 minutes)

```sh
cd experiments/realapps
export BH_KEYS_DIR="$BH_ROOT/harness/keys"
PY="$BH_ROOT/harness/.venv/bin/python"   # needs cryptography: pip install -r $BH_ROOT/harness/minter/requirements.txt
# baseline: one leaked tools/list proof drives other MCP operations
docker compose -f apps/mcp-everything/docker-compose.yml up -d
PYTHONPATH=$BH_ROOT/harness $PY scripts/mcp_aleak.py          # prints HIT per attack op
docker compose -f apps/mcp-everything/docker-compose.yml down
# defence: +digest claim and body-holding hop block every swapped body
docker compose -f apps/mcp-defence/docker-compose.yml up -d
PYTHONPATH=$BH_ROOT/harness:$BH_ROOT/experiments/ablation $PY scripts/mcp_defence_driver.py
docker compose -f apps/mcp-defence/docker-compose.yml down
```

Expected: the baseline prints a HIT for each attack operation. The paper reports 6 because in
the recorded runs `resources/read` returned a JSON-RPC error (its seeded URI did not resolve).
A fresh reproduction may show it executing too. The defence run's summary should show all 7 swapped bodies
denied (at the gate when the signed header is kept, at the verifier when it is forged) and 8/8
honest calls executed. `mcp_defence_driver.py` writes to `runs/mcp-defence/`; copy the recorded
files aside first if you want to keep them.

`experiments/realapps/notes/*.md` describe each real-application run (topology, driver, expected
output, and the recorded results). The anvil, replay and Gitea runs follow the same pattern.

## The MCP SDK experiment

`experiments/realapps/apps/mcp-sdk-dpop` tests the server-side DPoP gate of the official MCP TypeScript SDK
(pull request #2630, head `ccd9f58366442433d4c04d59f91f7fedb3e6dc5b`, open at the time of writing). The SDK is
not vendored; fetch the exact commit first, then build (the build runs only inside Docker):

```sh
git clone https://github.com/gbshankar/typescript-sdk /tmp/mcpsdk-src
git -C /tmp/mcpsdk-src checkout ccd9f58366442433d4c04d59f91f7fedb3e6dc5b
experiments/realapps/apps/mcp-sdk-dpop/build-full.sh          # images on the SDK's full request handler
experiments/realapps/apps/mcp-sdk-dpop/run_experiment_full.sh # battery, replay, fixes, overhead (paper)
```

`build.sh` / `run_experiment.sh` reproduce the earlier run behind a minimal JSON-RPC dispatcher; the paper
reports the full-handler run (`createMcpHandler`, `runs/mcp-sdk-dpop-full/`), whose results are identical.

`sdk-cdig-mcpbind-fix.diff` is the additive patch (header-binding and body-digest options);
`notes/mcp-sdk-dpop.md` gives the checks, results and limitations.

## Regenerating the figures

```sh
python3.12 -m venv /tmp/figvenv && /tmp/figvenv/bin/pip install -r figures/requirements.txt
./scripts/unpack_raw.sh                 # figures read the raw hit files
/tmp/figvenv/bin/python figures/make_figs.py    # writes figures/aggregate.json
/tmp/figvenv/bin/python figures/make_figs2.py   # writes the figure PDFs into figures/
```

## Not included

- **The written paper.**
- **Third-party downloads used by `prevalence/`** (the APIs.guru corpus at commit `f04b8d0b`,
  pinned framework sources and release tarballs, about 0.9 GB). They are not ours to redistribute.
  `prevalence/README.md` gives the pins and fetch scripts, and all derived outputs are in
  `prevalence/e1/out` and `prevalence/e2/out`.
- **Private test keys.** Generate fresh ones as above.
- **Raw k6 latency dumps and build logs** (about 270 MB). The latency summaries behind the paper are in
  `experiments/defence/analysis/perf_latency.csv`.
- **Unsent vulnerability-report drafts.** They are withheld until the affected projects have been
  notified (see the paper's Appendix A, Ethical Considerations).

Paths in recorded logs have the local working directory replaced by `${BH_ROOT}`.
