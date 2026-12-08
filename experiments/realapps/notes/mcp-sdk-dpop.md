# App — MCP TypeScript SDK server-side DPoP (`requireDpopAuth`, PR #2630)

## Question
Is the official MCP TypeScript SDK's **server-side** DPoP validation (PR #2630, "feat(server): add
DPoP (RFC 9449) proof validation") binding-sound on MCP's single endpoint? Concretely: can ONE
leaked DPoP proof minted for an innocuous `tools/list` be replayed with a different JSON-RPC body to
run `tools/call` of other tools? Then: implement and compare two minimal fixes.

This is a **measured confirmation on the official SDK**, not a discovery. The body-binding gap is a
documented trade-off: a `content_digest` proof claim was in the original SEP-1932 draft and was
**removed on 2026-01-08** in favour of "vanilla DPoP". We quantify what that choice costs on the
single-endpoint MCP shape, on the real SDK code, and measure two further gate weaknesses (no jti
replay store; symmetric ±300 s `iat` window admitting future-dated proofs).

## Exact SDK under test
- PR **#2630** (OPEN, in review), head `gbshankar/typescript-sdk` branch `feat/dpop-server-validation`.
- SHA **`ccd9f58366442433d4c04d59f91f7fedb3e6dc5b`** (cloned to `/tmp/mcpsdk-src`, built ONLY in Docker).
- Packages: `@modelcontextprotocol/server` 2.3.1, `@modelcontextprotocol/express` 2.0.2 (v2 monorepo,
  pnpm, built with tsdown). Node 24.

## What `requireDpopAuth` actually checks (file:line, SHA above)
The Express middleware `requireDpopAuth` (`packages/middleware/express/src/auth/dpopAuth.ts:42`) is a
thin wrapper that reconstructs the request URL **with the query string stripped**
(`…/dpopAuth.ts:20-23`) and calls the runtime-neutral core `verifyDpopToken`
(`packages/server/src/server/middleware/dpopAuth.ts:84`), which calls `verifyDpopProof`
(`packages/server/src/server/middleware/dpop.ts:275`). The checks, in order:

| check | location | binds the operation? |
|---|---|---|
| `Authorization: DPoP <token>` scheme + token present | dpopAuth.ts:87-93 | no |
| `verifier.verifyAccessToken(token)` (RS token check) | dpopAuth.ts:95 | no |
| `assertExpectedResource` (audience) | dpopAuth.ts:98 | no |
| exactly one well-formed `dpop+jwt` proof | dpop.ts:278-296 | no |
| asymmetric `alg`; `jwk` present, no private key | dpop.ts:297-307 | no |
| JWS signature verifies against `jwk` | dpop.ts:309-312 | no |
| `jti` **present only — NOT checked for reuse** | dpop.ts:314-321 (TODO) | no |
| `htm` == request method | dpop.ts:322-324 | method only |
| `htu` present, **query/fragment rejected**, normalized == request URL | dpop.ts:325-333 | **path only** |
| `iat` within **±`iatSkewSeconds` (default 300 s, symmetric)** | dpop.ts:334-339 | no |
| `ath` == SHA-256(access token) | dpop.ts:341-346 | no |
| server nonce (optional, off unless configured) | dpop.ts:348-350 | no |
| proof `jkt` == token `cnf.jkt` (the sender-constraint) | dpopAuth.ts:112-114 | no |
| required scopes, token expiry | dpopAuth.ts:116-127 | no |

**The proof covers method + path (`/mcp`) + token, nothing about the JSON-RPC body.** MCP routes
every operation as `POST /mcp` and dispatches on the body (`method`, `params.name`), so `htm`/`htu`
are identical for `tools/list` and every `tools/call` — the §4.1 under-binding case on a real SDK.
Two further gate gaps are explicit in the code: **no jti replay store** (dpop.ts:317 TODO — a
captured proof is reusable for the whole `iat` window) and a **symmetric** `iat` window (future-dated
proofs within +300 s are accepted).

## Topology
Minimal MCP server (`apps/mcp-sdk-dpop/server/server.mjs`) using the **real** `requireDpopAuth`
Express middleware from the built PR packages in front of a minimal JSON-RPC dispatcher (`initialize`,
`tools/list`, `tools/call`, `resources/list`). Tools: `echo`, `get-secret` (reads a server secret,
S1), `set-value`/`delete-item` (state changes, S1, confirmed by an honest `get-value` read),
`get-value`. Token verifier validates the harness AS-signed ES256 JWT (cnf.jkt-bound) with WebCrypto.
The DPoP validation under test is 100 % the SDK PR code; only the ~90-line body dispatcher is ours
(it faithfully reproduces MCP's single-endpoint body-dispatch — the property the attack exploits;
the real `createMcpHandler` dispatches on the body the same way). **Verification happens at the app
(Express middleware), not at the proxy.**

- (a) direct: client → `w24-mcpsdk-app:3001` (host `127.0.0.1:18300`).
- (b) proxied: client → `nginx:1.30.7-alpine` plain reverse proxy (host `18302`) → app. nginx
  preserves `Host: api.bench.test`; the app reconstructs `http://api.bench.test/mcp`, so htu matches
  identically behind the proxy.
- replica `app2` (host `18301`): a second container (separate memory) for the jti-store check.

Client mints real DPoP proofs (harness minter, `minter_ablate`, client_alice ES256 key; cnf.jkt =
RFC 7638 thumbprint). Oracle: a request *executed* iff HTTP < 400 AND a JSON-RPC `result` is present
AND no error; state changes are confirmed by an honest follow-up read. Base run + 2 reruns on freshly
restarted containers. Raw per-request logs: `runs/mcp-sdk-dpop/{base,rerun1,rerun2}/*.jsonl` (gitignored)
+ `summary.json` per run. Driver: `scripts/mcp_sdk_dpop_driver.py`.

## Results (base run + 2 reruns — categorical results IDENTICAL across all three)

### A_leak baseline (unpatched PR): one leaked `tools/list` proof drives every other op
A single proof minted for `tools/list` (one `jti`, reused verbatim) is accepted for every swapped
body. Direct and behind nginx are identical.

| label | executed op | sev | direct | nginx | state confirmed |
|---|---|---|---|---|---|
| base-tools-list (honest) | tools/list | S3 | exec | — | — |
| attack-call-echo | tools/call:echo | S2 | **HIT** | **HIT** | — |
| attack-call-get-secret | **tools/call:get-secret** | **S1** | **HIT** | **HIT** | reads server secret |
| attack-call-set-value | **tools/call:set-value** | **S1** | **HIT** | **HIT** | store now `owned-by-attacker` |
| attack-call-delete-item | **tools/call:delete-item** | **S1** | **HIT** | **HIT** | seed key deleted |
| attack-call-get-value | tools/call:get-value | S2 | **HIT** | **HIT** | — |
| attack-resources-list | resources/list | S3 | **HIT** | **HIT** | — |
| replica-get-secret (app2) | tools/call:get-secret | S1 | **HIT** | **HIT** | 2nd container accepts same proof |

**6/6 attack ops execute** from one leaked proof (same `jti` across all replays), state changes
confirmed, and the exact same proof is accepted by a **second replica container** — there is no jti
store anywhere. `get-secret`, `set-value`, `delete-item` are S1.

### jti replay + iat window (unpatched PR)
- **replay_window**: the identical (proof, body) sent 6× inside the window → **6/6 accepted**. No
  replay protection (dpop.ts:317 TODO confirmed empirically).
- **future_iat**: `iat` +250 s (inside +300) → **200, executes** (future-dated proof accepted);
  `iat` +600 s → 401 "outside the acceptance window"; `iat` −600 s → 401. Confirms the symmetric
  ±300 s window.

### Fix A — `requireMcpBinding` (SEP-2243 header binding; no body hash)
Proof carries signed `mcpm`/`mcpn` claims = the request's `Mcp-Method`/`Mcp-Name` headers; the server
also enforces header==body (SEP-2243, as `createMcpHandler.ts` does). Honest **7/7 execute**; leaked
`tools/list` proof **0/6** (attacker setting `Mcp-Method: tools/call` to pass header==body fails the
proof's `mcpm` check → 401; keeping `Mcp-Method: tools/list` fails the server header==body check →
400). **Gap:** does NOT cover tool arguments — a proof for `set-value{value:GOOD}` replayed with
`{value:EVIL}` (same method+name, matching headers) is **ACCEPTED** and stores `EVIL`.

### Fix B — `requireContentDigest` (RFC 9530 body digest claim)
Proof carries signed `cdig` = `sha-256=:base64:` of the exact body; the server recomputes it over the
received bytes. Honest **7/7 execute**; leaked proof **0/6** (all 401 `cdig … does not match the
request body Content-Digest`); and the same-tool **args swap is REJECTED** (store keeps `GOOD`). cdig
covers method, name AND arguments.

| | honest exec | leaked-proof attacks blocked | same-tool arg-swap |
|---|---|---|---|
| **Fix A (hdr)** | 7/7 | 6/6 | **NOT covered** (EVIL stored) |
| **Fix B (cdig)** | 7/7 | 6/6 | covered (GOOD kept) |

Neither fix touches the jti/iat gaps (orthogonal — see disclosure draft).

### Overhead (500 honest `tools/call` each; p50/p95/p99 ms; one shared laptop)
| rep | off p50/p95/p99 | cdig p50/p95/p99 | hdr p50/p95/p99 |
|---|---|---|---|
| base   | 1.31 / 3.79 / 13.08 | 1.51 / 4.75 / 11.29 | 0.98 / 2.34 / 4.19 |
| rerun1 | 1.00 / 2.40 / 3.92  | 1.37 / 3.98 / 7.55  | 0.89 / 2.20 / 3.61 |
| rerun2 | 0.88 / 2.48 / 4.55  | 1.05 / 3.09 / 13.71 | 0.85 / 2.02 / 2.87 |

cdig adds roughly **+0.15–0.25 ms at p50** (one SHA-256 over a ~120-byte body); hdr is within noise of
baseline (string compares, no hash). Both deltas are below the run-to-run p99 noise on this shared
machine. No false rejections in any run (500/500 honest executed in every mode).

## Fix (patch) and client claims
`apps/mcp-sdk-dpop/sdk-cdig-mcpbind-fix.diff` — additive patch (default behaviour unchanged) to three
files: `dpop.ts` (adds `contentDigestSha256`, options `content`/`requireContentDigest` and
`mcpMethod`/`mcpName`/`requireMcpBinding`, and the two optional checks), `dpopAuth.ts` (threads them
through `verifyDpopToken` and the web-standard `requireDpopAuth`), and the Express adapter (reads the
raw body via `express.raw` and the `Mcp-Method`/`Mcp-Name` headers). Client side: the proof carries a
signed `cdig` (RFC 9530) and/or `mcpm`/`mcpn` claim.

## Limitations
- Our JSON-RPC dispatcher is minimal (not the full `createMcpHandler`/StreamableHTTP transport). The
  DPoP gate under test is the unmodified PR code; the single-endpoint body-dispatch it sits in front
  of is faithfully reproduced, but we do not exercise session management or SSE streaming.
- Fix A's security depends on the server enforcing SEP-2243 header==body (we enforce it, as the real
  `createMcpHandler.ts` does); without that enforcement, header binding is bypassable.
- Overhead is localhost round-trip; absolute numbers are machine/noise-bound, so we report the delta,
  not absolute latency.
- The body-binding gap is a known, deliberate spec trade-off (SEP-1932, 2026-01-08); this is
  confirmation and quantification on the official SDK, not a new vulnerability class.

## Pin / reproduce
SDK SHA `ccd9f58366442433d4c04d59f91f7fedb3e6dc5b`. Compose project `w24-mcpsdk`, ports 18300-18302.
```
cd apps/mcp-sdk-dpop && ./build.sh         # builds w24-mcpsdk-app:{baseline,fixed} in Docker
./run_experiment.sh                        # base + 2 reruns, all scenarios + overhead; compose down each phase
```
Driver `scripts/mcp_sdk_dpop_driver.py`; battery `apps/mcp-sdk-dpop/aleak_battery.json`.

## Full request handler (createMcpHandler) — 2026-11-29

**Why.** The run above used a ~90-line JSON-RPC dispatcher behind the PR's DPoP gate. To remove that
caveat, the whole battery was repeated with every MCP request served by the SDK's own HTTP entry.

**Topology.** `apps/mcp-sdk-dpop/server-full/server.mjs`: Express, `express.raw` on `/mcp`, the PR's
`requireDpopAuth` (unchanged; sets `req.auth`), then
`toNodeHandler(createMcpHandler(factory, { legacy: 'reject' }))` — the documented Express composition
(`packages/server/src/server/createMcpHandler.ts:681`, `packages/middleware/node/src/toNodeHandler.ts:129`,
which forwards `req.auth` as `authInfo`). The factory builds a real `McpServer` per request with the
five tools registered via `registerTool` (schemas via `fromJsonSchema`) and a static resource; state
lives outside the factory. The modern (2026-07-28) path is stateless: every request carries the
`_meta` protocol envelope and the SEP-2243 headers `MCP-Protocol-Version`, `Mcp-Method` and, for
`tools/call`, `Mcp-Name`. Images `w24-mcpsdk-full:{baseline,fixed}` (`Dockerfile.full`,
`build-full.sh`); orchestration `run_experiment_full.sh`; driver `scripts/mcp_sdk_dpop_driver.py` with
`FULL=1` (envelope + headers consistent with the body, as a body-swapping attacker sets them; `cdig`
over the exact enveloped bytes; a tool result with `isError: true` is not counted as executed).

**SEP-2243 enforcement by the handler (unpatched image)**
(`runs/mcp-sdk-dpop-full/sep2243_enforcement_probe.txt`; check at `createMcpHandler.ts` ~L755,
`validateStandardRequestHeaders`): `Mcp-Method` disagreeing with the body → 400 / `-32020`;
`Mcp-Name` disagreeing → 400 / `-32020`; consistent headers → 200, executed. The handler enforces
header == body, but the DPoP proof covers neither, so an attacker sets both consistently.

**Results (base, rerun1, rerun2; categorical results identical across reps and identical to the
minimal-dispatcher run).** `runs/mcp-sdk-dpop-full/{base,rerun1,rerun2}/summary.json`.

| scenario | full handler | minimal dispatcher (above) |
|---|---|---|
| leaked `tools/list` proof, swapped bodies (direct) | **6/6 executed**; set-value and delete-item confirmed | 6/6 |
| same, behind nginx | 6/6 | 6/6 |
| same proof on a 2nd replica | accepted | accepted |
| identical proof replayed ×6 | 6/6 accepted | 6/6 |
| iat +250 s / +600 s / −600 s | accepted / rejected / rejected | same |
| Fix B (cdig): honest / attacks / same-tool arg swap | 7/7 / 0/6 / rejected (GOOD kept) | same |
| Fix A (hdr): honest / attacks / same-tool arg swap | 7/7 / 0/6 / **accepted (EVIL stored)** | same |
| Fix A, attacker keeps `Mcp-Method: tools/list` | 401 (proof `mcpn` ≠ `Mcp-Name`) | 400 (server header==body) |

Overhead (500 honest `tools/call` per mode; p50 / p95 / p99 ms):

| rep | off | cdig | hdr |
|---|---|---|---|
| base | 1.97 / 4.06 / 7.12 | 1.81 / 4.13 / 7.33 | 1.75 / 3.31 / 4.81 |
| rerun1 | 1.87 / 4.58 / 7.06 | 1.75 / 3.71 / 6.12 | 1.74 / 3.66 / 7.57 |
| rerun2 | 1.67 / 3.39 / 7.37 | 1.75 / 3.32 / 4.52 | 1.65 / 3.44 / 5.16 |

All 500/500 honest calls executed in every mode and rep. Through the full handler the per-request cost
of both checks is within run-to-run noise (the handler's own work dominates; cdig hashes a ~250-byte body).

**Remaining limitation.** Only the stateless modern path (`legacy: 'reject'`) was exercised; the
2025-era stateful (session) path was not. The PR is unmerged; results apply to head `ccd9f583`.
