# X1 retrodiction — confusion matrix (selector-coverage criterion vs. observed)

Scope: the 256 layered topologies (kill 48 + ext-gw 96 + ext-fw 80 + ext-routes 32)
and the 3 real single-endpoint/REST A_leak servers (Gitea, MCP server-everything,
anvil), plus the 2 body-digest defence runs and the 1 DPoP-library check as
corroborators. Per-row data is `classification.csv`.

Outcome unit = binding-soundness of the deployment measured by the oracle
(`harness/oracle/oracle_spec.md` §4): **vulnerable** iff `res_hat > 1` for some
base op (`analysis/resolution.csv`), **sound** otherwise. Class = the failure
class the criterion assigns (G1 under-binding / G2 interpretation differential),
compared against the reports' mechanism classification (not the raw oracle
primitive tag — see "RC7" below).

The verifier binds `C(π) = {method, path without query/fragment}`
(`harness/verifier/core.py`: `htm != view.method` → `htm_mismatch`;
`canon.compare(htu, vurl)` ignores query+fragment → `htu_mismatch`). This is the
rule's `C(π)` for DPoP at granularity g1 (endpoint).

## 1. Sound vs. vulnerable — 256 topologies

Transformation-aware prediction (the composed verifier→executor transforms in
each topology, including the deny-all artefacts, are modelled):

```
                     observed vulnerable   observed sound
predicted vulnerable        230                  0
predicted sound               0                 26
```

**256 / 256 correct.** Matches `numbers.tex` exactly:
`\NumVulnTopologies{230}` and the 26 complement
("24 A3 artefacts + 2 aspnet v2 ovoff", `numbers.tex` L153).

The 26 predicted-and-observed sound topologies (verified in
`analysis/resolution.csv`, max `res_hat == 1`):

| group | count | why the criterion predicts sound | source |
|---|---|---|---|
| nginx-origin, ovon, 8 fw | 8 | composed transform = verifier deny-all: nginx default rewrites upstream Host→`executor:8080`, so every proof-matching request fails `htu_mismatch`; nothing reaches the executor | ext-fw §A3.2 |
| nginx-both, ovon, 8 fw | 8 | deny-all: `placement=both` calls the one `JTI_CACHE=on` verifier twice; the origin leg is always `jti_replay` | ext-fw §A3.3 |
| envoy-both, ovon, 8 fw | 8 | deny-all: same `jti_replay` on the second leg | ext-fw §A3.3 |
| nginx/envoy × aspnet × ovoff (v2) | 2 | genuine: ASP.NET Core normalises `./` and rejects `#`, override is off, and the v2 corpus carries no query/body dispatch op → the selector reads only the canonical path+method, all in `C(π)` | ext-routes §2, resolution.csv |

The first 24 are **vacuously** sound (the deployment denies legitimate traffic
too; ext-fw §A3.2–A3.3 label them harness artefacts, not defences). The last 2
are **genuinely** sound: the executor's selector reads nothing outside `C(π)`.

## 2. Class — 68 G2 topologies

The criterion marks a topology G2 iff a gateway forwards a representation the
executor interprets into a different selector than the verifier's canonical view
read (raw `#` kept in path; APISIX decoded-view `%2f`; dot-segment into a
catch-all). Derived purely from (gateway, framework, placement, corpus):

```
predicted-G2 topologies: 68   (kill 4 + ext-gw 28 + ext-fw 8 + ext-routes 28)
```

Matches `numbers.tex` `\NumGTwoTopologies{68}` and its stated split
"(kill 4, ext-gw 28, ext-fw 8, ext-routes 28)" line-for-line. Every one of these
68 also has `g2 > 0` in `analysis/hits_per_topology.csv` (verified), and every
topology the criterion calls G1-only has `g2 == 0` **after the RC7 correction**.

### RC7: criterion agrees with ddmin, disagrees with the raw oracle tag (20 topologies)

20 topologies carry `g2 = 1` in the raw oracle output but the criterion labels
them G1: traefik×fastapi (kill, 4), apisix×{fastapi,laravel} (ext-gw, 8),
traefik×{go-chi,laravel} (ext-fw, 8). These are the `?op=freeze#frag` cases where
`#` lands in the **query**, not the path. The oracle statically tags the
`g2-fragment` primitive G2, but ddmin reduces every one to a single extra byte in
the `op` query value — i.e. query dispatch (G1):
kill RC7 (G1_REPORT.md §3, §7, 8 hits), ext-gw §7 "Correction from ddmin"
(12 hits), ext-fw §6 RC7 row (16 hits) = `\NumHitsRCSeven{36}` hits.
The criterion reads the uncovered field as the **query**, so it independently
reaches the reports' corrected label. These 20 topologies are **not** sound/vuln
mismatches (all are G1-vulnerable regardless); the divergence is only against the
un-minimised oracle tag, and the criterion lands on the same side as the paper.

## 3. Real applications (A_leak)

| app | predicted | observed | match | file |
|---|---|---|---|---|
| MCP server-everything 2.3.0 | G1 (body dispatch on `/mcp`) | G1, 6/7 hits | **Y** | realapps/notes/mcp-everything.md |
| anvil 1.5.1 JSON-RPC | G1 (body `method` dispatch on `/`) | G1, 7/7 hits | **Y** | realapps/notes/anvil-jsonrpc.md |
| Gitea 1.22.6 (`#` nested route) | G2 (differential routes to nested subtree) | **sound** (0/7 hits) | **N** | realapps/notes/gitea.md |

MCP and anvil are textbook G1: the selector reads a JSON-RPC body field (`method`
/ `params.name`) that `C(π)={method,path}` does not cover and the verifier cannot
fix (htu is the single endpoint). One leaked `tools/list` / `eth_blockNumber`
proof drives 6 / 7 other operations, including S1 state mutation
(`anvil_setBalance` confirmed on-chain; MCP `get-env`, long-running op).

## 4. The genuine mismatch

**Gitea A_leak (`#` fragment).** The criterion, applied with assumption A2
(the executor accepts any well-formed value of a field outside `C(π)`), predicts a
G2 differential: nginx forwards the raw `#`, Go `net/http` keeps it in `URL.Path`,
and chi dispatches into the `/issues` subtree — the operation routing **does**
change (gitea.md: `app_saw=/api/v1/repos/alice/demo#/issues`, handler
`repoAssignment.2` vs base `func2.8`), and the verifier allows (fragment stripped).
Observed outcome is **sound**: every `#`-variant is 404, so `res_hat` stays 1.

**Unmodelled transformation:** Gitea's `repoAssignment` middleware resolves the
repo by exact `lower_name` before the handler runs, so the mangled id `demo#`
resolves to no row and the request is rejected (status ≥ 400, excluded by oracle
§7). This is exactly a **failure of assumption A2** — the executor does *not*
accept any well-formed value of the uncovered field; it runs a resource-existence
guard. The paper's own "practical severity low" caveat is the same observation
(kill §5.3, ext-routes §5.2: the `#` suffix mangles the id, and "no other existing
resource is reachable"). In the bench API the handler echoes the id without a
lookup, so A2 holds and the identical mechanism **is** a hit (kill RC6, ext-routes
X1/X2); in Gitea A2 fails and it is not. The criterion is correct at the routing
granularity (resolution > 1 among *routes*) and the discrepancy is confined to a
downstream validity check the model does not carry — the task's predicted
"unmodelled transformation."

## 5. Totals

| population | N | criterion correct (transform-aware) |
|---|---|---|
| layered topologies (sound/vuln) | 256 | **256** |
| layered topologies (G2 class) | 68 of 68 | **68** |
| real A_leak servers | 3 | **2** (Gitea is the explained A2 mismatch) |
| defence runs (MCP+digest, anvil+digest) | 2 | **2** (both sound) |
| DPoP library check (oauth4webapi) | 1 | **1** |

Naive accounting (if the environment transforms of §1 are *not* modelled): the
criterion would predict all 256 topologies vulnerable and score **230/256 + 2**
genuinely-sound = 232, treating the 24 deny-all artefacts as mismatches. Those 24
"mismatches" are precisely the two artefacts ext-fw §A3 already flags (Host
rewrite; one-time-jti double-verify), i.e. unmodelled verifier→executor
transforms, not failures of the rule.

---

## Integrator note (resolves the two flagged gaps)

The retrodiction worker ran against a checkout that was behind `main` and therefore lacked two
result sets. Both are present in `main` and back the corollaries the worker could only partly support:

- **C2 (differential), multi-library evidence.** `experiments/realapps/notes/lib-b1-survey.md`
  surveys **5** real DPoP verifiers (panva oauth4webapi, Nimbus oauth2-oidc-sdk, go-dpop, idpyoidc,
  spring-security). **3 of 5 strip the fragment** (RFC-9449-conformant), reproducing the B1 `#`
  verifier half. Macros: `\LibSurveyN{}=5`, `\LibSurveyStrip{}=3`.
- **C3 (static-map-iff-injective), path-map figures.** `experiments/gaps/pathmap/REPORT.md`:
  per-scenario map **13.6%** FRR [10.9, 16.9]; one combined map **86.4%**; **all 68 residuals are
  S3 trailing-slash** (a non-injective suffix rewrite a prefix map cannot express). Macros:
  `\PMFRR{}`, `\PMFRRCI{}`, `\PMCombinedFRR{}`. This is exactly C3's prediction: a static map
  restores D-B iff the gateway rewrite is injective on selector-relevant path components.

Both are therefore **confirmed**, not gaps. The worker's core result (261/262 cases classified
correctly; the single Gitea mismatch explained by assumption A2) stands unchanged.
