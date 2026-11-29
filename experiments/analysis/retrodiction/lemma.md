# The selector-coverage lemma (X1)

## Setup

A request `r` carries fields. A proof `π` is minted for a base op and binds the
claim set `C(π)` — the fields the verifier checks against its view `v(r)`. For
DPoP (`harness/verifier/core.py`, RFC 9449 §4.3):

- `C(π) = {method, path-without-query-fragment}` at granularity g1 (endpoint);
  `htm != view.method → htm_mismatch`, and `canon.compare(htu, v.url())` ignores
  query and fragment → `htu_mismatch`.

The executor selects the operation it runs with a **selector** `σ_g(r)`: the
concrete bytes of `r` it reads to decide `(op_id, path_params)` at granularity
`g`. Compose the gateway/verifier→executor path into a transformation `T` so that
the executor sees `T(r)` while the verifier saw `v(r)`.

## Lemma (selector-coverage criterion)

> A deployment is **binding-sound at granularity g** iff every request field that
> the executor's selector `σ_g` reads on `T(r)` is **either covered by `C(π)`**
> (so the verifier checked it) **or fixed by the verifier's view** (so the
> attacker cannot vary it without the verifier noticing), after composing the
> verifier→executor transformation `T`.
>
> Equivalently: binding resolution `res_D(π) > 1` (two distinct operations run
> under one accepted proof) iff `σ_g` reads at least one field `f` with
> `f ∉ C(π)` and `f` not fixed by `v`, whose value the executor accepts.

### Explicit assumptions

- **(A1) Attacker control.** The attacker holds one leaked, valid proof and
  controls every field outside `C(π)`; it mints nothing and alters no signed
  claim. (This is the A_leak threat model, `CONTRACT.md` §6; realised by the
  mutator keeping method+path and varying everything else.)
- **(A2) Permissive executor.** The executor accepts any *well-formed* value of
  those fields and dispatches on them — it does not run an independent
  validity/existence guard that rejects the attacker's value.
- **(A3) Verifier admits the matching request.** The composed `T` lets a request
  whose `v(r)` matches `C(π)` reach the executor (the verifier returns `allow`).

The three assumptions are exactly where the model can slip; §"Scope" of each
corollary and the Gitea mismatch in `CONFUSION.md` §4 show A2 and A3 breaking.

### Proof sketch

(⇐, unsoundness) Suppose `σ_g` reads `f ∉ C(π)` not fixed by `v`. By A1 the
attacker produces `r'` equal to the proof's canonical request on `C(π)` but with
`f` set to a second well-formed value selecting op `o' ≠ op(π)`. By A3 the
verifier allows `r'` (its view still matches `C(π)`). By A2 the executor accepts
`f` and runs `o'`. Together with the honest request that runs `op(π)`, two
operations execute under one proof, so `res_D(π) ≥ 2` — unsound. This is the
oracle's hit definition (`oracle_spec.md` §4: accepted ∧ different op ∧ status
< 400).

(⇒, soundness) Suppose every field `σ_g` reads is in `C(π)` or fixed by `v`. Any
`r'` the verifier allows agrees with `op(π)` on all of `C(π)`; the fixed fields
cannot differ without a view change (a `deny`). Hence `σ_g(T(r')) = σ_g(T(r))`
for every allowed `r'`, so only `op(π)` runs: `res_D(π) = 1` — sound. ∎

Two consequences the data lives on: soundness is a property of *which fields the
selector reads*, not of the primitive catalogue; and fixing it means either
widening `C(π)` (bind more fields — corollary C5) or making the verifier and
executor agree on `T` (same granularity / canonical view — corollaries C3, C4).

## Retrodiction result

Applied field-by-field to every topology, the criterion reproduces all existing
binding-soundness outcomes: **256/256** layered topologies on sound-vs-vulnerable,
**68/68** on the G2 class, and it independently lands on the ddmin-corrected RC7
label (20 topologies). On the real servers it is correct for MCP and anvil (G1)
and for both body-digest defence runs; the single divergence (Gitea) is an A2
failure, documented in `CONFUSION.md` §4. Counts cross-checked against
`paper/numbers.tex` (`\NumVulnTopologies{230}`, `\NumGTwoTopologies{68}`,
`\NumHitsRCSeven{36}`). Per-row evidence: `classification.csv`.

---

## The five corollaries and the data each accounts for

### C1 — Under-binding (G1): a field the selector reads is simply outside `C(π)`

`C(π)` never covers the query or body, and the method after an override; whenever
the executor dispatches on one of those, the criterion predicts G1 and the data
is a hit.

- **2,582 of 2,968 pooled hits (87.0%) are G1 primitives**; by mechanism
  2,618 incl. RC7 (`experiments/ablation/REPORT.md` §A4.1 table and L175;
  `paper/numbers.tex` `\NumHitsGOneOracle{2582}`, `\NumHitsGOne{2618}`).
- Query dispatch 975, graphql body 650, `_method` body 700, content-type 101,
  header override 136, query override 20 — each a single family, each removed by
  leaving that family out (`ablation/REPORT.md` §A4.1 LOO column).
- G1 is uniform across all 6 gateways and both profiles and survives every
  path-level defence: the **146** query+body-dispatch witnesses remain under
  B-origin, B-strict, D-A, D-B and D-C (`experiments/defence/REPORT.md` §2.2
  G1-query 55+2, G1-body 89; `numbers.tex` `\NumDefResidualDA{146}`).
- Real single-endpoint confirmation: MCP server-everything **6/7** and anvil
  **7/7** (`realapps/notes/mcp-everything.md`, `anvil-jsonrpc.md`).

### C2 — Interpretation differential (G2): verifier canon = executor selector on two inputs

The verifier canonicalises `r₁` and `r₂` to the same view, but `T` makes the
executor read different selectors (raw `#` kept in path; APISIX decoded `%2f`;
dot-segment into catch-all).

- **68 topologies** carry ≥1 genuine G2 hit (kill 4, ext-gw 28, ext-fw 8,
  ext-routes 28), **350** mechanism-G2 hits
  (`numbers.tex` `\NumGTwoTopologies{68}`, `\NumHitsGTwo{350}`; the four REPORT
  §1 rows). The criterion reproduces the 68 from gateway×framework structure
  alone (`CONFUSION.md` §2).
- Each G2 class hangs on exactly one primitive family — fragment 56.6% of G2,
  encoded-slash 27.4%, dot-segment 16.0% (`ablation/REPORT.md` §A4.1).
- **The verifier half is RFC-conformant, not our artefact:** panva
  `oauth4webapi` 3.8.9 `normalizeHtu` strips `#`+query before comparing, so
  `/r/1` accepts `/r/1#/sub` but rejects `/r/2#/sub`
  (`realapps/notes/lib-b1.md`; `runs/libcheck/oauth4webapi_b1.txt`).
  **Caveat:** this checkout contains exactly **one** library check (oauth4webapi).
  The task's "`#` verifier half in 3/5 DPoP libraries" is **not** backed by any
  file present here — only the single oauth4webapi result exists
  (`experiments/realapps/libcheck/` holds one script). Reported as a gap, not
  fabricated.

### C3 — A static public→internal path map is sound iff it is injective

If a rewriting gateway hands the executor a fixed map `m`, the composed `T = m∘…`
keeps `σ_g` covered only when `m` is injective on the proof-bound path; a
non-injective map (two public paths → one internal, or one public → many) reopens
the uncovered-field case.

- Evidence present here: under D-A/D-B every **rewritten** request is rejected
  (`\FRRRewriteN{} = 200/200`), because the proof binds the public URI while the
  executor sees the internal path — i.e. without an injective map handed to the
  executor the path-only view binding is unsound/over-rejecting; on
  non-rewriting scenarios the rate falls to **5.3% (16/300)**
  (`experiments/defence/REPORT.md` §5, §0; `numbers.tex` `\FRRRewriteN{200/200}`,
  `\FRRNonRewriteDAB{5.3\%}`). The defence section states the contract directly:
  "a gateway that rewrites must hand the executor its public-to-internal path map
  or the verifier must MAC the path it forwards" (`defence.tex` L139–142).
- **Gap:** the dedicated path-map study the task cites
  (`experiments/gaps/pathmap/REPORT.md`, the "86.4% combined-map, 0% per-scenario
  on S0/S1/S2/S4/S5" figures) is **not committed to this checkout** — only the
  scripts exist (`experiments/gaps/pathmap/{scripts,maps,build}`), with no
  `REPORT.md` and no `runs/`. Those specific percentages therefore cannot be
  cited from a file I read, and are **not** reproduced here. C3's mechanism is
  backed by the defence FRR data above; its headline injectivity numbers are not
  present.

### C4 — Granularity: binding at a coarser granularity leaves finer selectors open

A view MAC over `(method, canon-path)` (D-B) fixes exactly the method+path
granularity: it closes cross-method/override and the G2 path-view splits, but two
operations that share the *same* method and path (a single endpoint dispatching on
the body) collapse to one MAC, so it cannot separate them; a body digest adds the
finer granularity and closes those too.

- D-B / D-A close G1 method-override (**31→0**) and both path-view G2 classes
  (`#` **28→0**, `%2f`/dot) but leave all **146** query/body-dispatch witnesses
  (`defence/REPORT.md` §2.2; §0 table).
- On the real MCP server the view MAC is identical for `tools/list` and
  `get-env` (both `POST /mcp`), so D-B cannot distinguish them; only the
  `+digest` claim with a body-holding hop removes the hit:
  **7/7 attack ops blocked, 8/8 honest ops execute** on MCP
  (`realapps/notes/mcp-defence.md`) and the same **7/7 / 8/8** on anvil, with
  `anvil_setBalance` confirmed to have no effect under attack
  (`realapps/notes/anvil-defence.md`; `numbers.tex` `\RealAppMcpDefBlocked{7}`,
  `\RealAppAnvilDefBlocked{7}`).
- In the ablation the same granularity ladder appears: header/body override is
  closed only once the method+body are bound; **all 60 G2 hits survive every
  binding variant** because covering more *fields* never fixes an *interpretation*
  differential — only canonicalisation does (`ablation/REPORT.md` §A1.3 finding 6,
  `\AblOneGTwoSurvive{60}`).

### C5 — Removing a claim from `C(π)` reopens exactly the requests that claim bound

Dropping a claim shrinks `C(π)`; the criterion then predicts new unsoundness
exactly for the fields that claim had covered.

- **Drop htu:** path no longer fixed. Hits rise **192 → 432** on the kill-style
  set (`+240`, resolution 6→10) and **720** same-method cross-op replays appear on
  the swap set (`ablation/REPORT.md` §A1.1 `no-htu` row, §A1.2;
  `numbers.tex` `\AblOneHitsNoHtu{432}`, `\AblOneSwapNoHtu{720}`). Every one is a
  single path primitive a path-only htu check otherwise rejects
  (ablation §A1.1 "other path" breakdown).
- **Drop htm:** method no longer fixed. The mutation corpus is unchanged
  (`no-htm = full = 192`), but the swap set gives **192** method-swap replays
  (a leaked proof runs the same-path sibling op under a rewritten method),
  resolution 4 (`ablation/REPORT.md` §A1.2 `no-htm` row;
  `numbers.tex` `\AblOneSwapNoHtm{192}`). htm is necessary, not redundant — the
  IETF "htm/htu optional" question answered directly.
- **Drop ath:** identical hit set to full (the attacker replays the proof's own
  token), as the criterion predicts: ath covers no request-routing field
  (`ablation/REPORT.md` §A1.3 finding 3).

## Summary of what the existing data does and does not back

| corollary | backed by present data? |
|---|---|
| C1 under-binding | **Yes** — ablation A4, defence §2.2 (146), MCP/anvil real hits |
| C2 differential | **Partly** — 68 G2 topologies + oauth4webapi reproduced; the "3/5 libraries" claim is unsupported (only 1 library present) |
| C3 static-map-iff-injective | **Partly** — defence FRR rewrite-rejection (200/200, 5.3%) backs the mechanism; the pathmap REPORT and its 86.4%/0% figures are absent from this checkout |
| C4 granularity | **Yes** — defence §2.2 ladder + MCP/anvil body-digest (7/7, 8/8) + ablation A1.3 |
| C5 claim removal | **Yes** — ablation A1.1/A1.2 (htu 192→432+720, htm 192, ath nil) |
