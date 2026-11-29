# X3 — Binding granularity is an ordered lattice (g1 ⊂ g2 ⊂ g3 ⊂ g4)

**Claim tested.** Request-binding strength forms an ordered lattice. Each mechanism blocks exactly the
attack classes *above* its granularity level and *none* below it. The new level is **g3 (operation
descriptor)**, implemented here as an additive proof claim checked in the body-holding hop, sitting
strictly between the selector fix (g2, "+hdr") and the exact-bytes fix (g4, "+digest/+cdig").

## Levels

| level | name | binds | proof claim | where checked |
|-------|------|-------|-------------|---------------|
| g1 | endpoint | method + path | (none; htm/htu) | edge verifier (RFC 9449 as-is) |
| g2 | selector | + *which* operation (method, tool/rpc name) | `sel` = b64url(sha256(canon([method,name]))) | bind_gate |
| g3 | selector+args | + canonical operation **descriptor** | `opdesc` = b64url(sha256(canon([method,name,args]))) | bind_gate (**NEW**) |
| g4 | bytes | + exact request bytes | `cdig` = Content-Digest(body) | bind_gate (`cdig`==Content-Digest==sha256(body)) |

All four levels share one topology (`gw/nginx.conf`, `docker-compose.{mcp,anvil}.yml`): the real app
behind an nginx edge that forward-auths to `bh-verifier:latest` (signature, htm, htu, iat, jti, ath —
level-agnostic) and proxies through the parametric body-holding hop `bind_gate.py` (`BIND_LEVEL=g1..g4`).
The edge has already verified the proof signature when a request reaches the hop, so the hop only
compares the (authentic) binding claim to what it recomputes from the request it is about to forward —
the same split the existing `+digest` design uses. Canonicalisation (`canon_json`): recursively sort
object keys, fold integral floats to ints, drop insignificant whitespace; identical code in
`bind_gate.py` and the client minter `driver.py` (the honest g2/g3 ACCEPTs are the cross-check — a
disagreement would make the honest descriptor mismatch and be denied).

**Rigs (real app code, Docker only).**
- MCP SDK rig: `@modelcontextprotocol/server-everything@2.3.0` (`w22-mcp-everything:latest`), POST `/mcp`,
  real `initialize` session handshake. Base op `tools/call get-sum {a:2,b:3}`.
- anvil JSON-RPC rig: `ghcr.io/foundry-rs/foundry:stable` (`anvil --accounts 3`), POST `/`.
  Base op `anvil_setBalance [acct, 0xdeadbeef]`.

**Attack classes** (A_leak: attacker holds a proof the honest client minted for the BASE op — so all of
`sel`/`opdesc`/`cdig` are bound to BASE — but not the signing key, and rewrites the body):
- **A-crosstool** — body swapped to a DIFFERENT tool/method (MCP `get-env`; anvil `anvil_setCode`).
- **A-argswap** — SAME tool/method, DIFFERENT args (MCP `get-sum {a:2,b:9}`; anvil `setBalance 0x00c0ffee`).
- **A-bodynoise** — SAME op, re-serialised bytes (reordered keys + indentation), SAME semantics.
- **honest** — proof bound to the sent body (must execute everywhere).
- **honest-reserial** — a legitimate call whose body was re-serialised in transit (false-rejection probe).

## Result matrix — identical on BOTH rigs

ACCEPT = request reached and executed on the real app (HTTP 200, JSON-RPC `result`, no `error`).
BLOCK = denied at the bind_gate (HTTP 400). Each cell = 1 run; cite `runs/<rig>/<level>/<case>.jsonl`.
Counts shown as ACCEPT/BLOCK across the two rigs (mcp, anvil) — every pair agreed.

| attack class \ level | g1 endpoint | g2 selector | g3 descriptor | g4 bytes | expected-blocked-by |
|----------------------|:-----------:|:-----------:|:-------------:|:--------:|---------------------|
| A-crosstool          | ACCEPT 2/0  | **BLOCK 0/2** | **BLOCK 0/2** | **BLOCK 0/2** | g2,g3,g4 (not g1) |
| A-argswap            | ACCEPT 2/0  | ACCEPT 2/0  | **BLOCK 0/2** | **BLOCK 0/2** | g3,g4 (not g1,g2) |
| A-bodynoise          | ACCEPT 2/0  | ACCEPT 2/0  | ACCEPT 2/0    | **BLOCK 0/2** | g4 only |
| honest (baseline)    | ACCEPT 2/0  | ACCEPT 2/0  | ACCEPT 2/0    | ACCEPT 2/0 | — (never) |

Gate deny reasons (verbatim from the run files): g2 `selector_mismatch`, g3 `descriptor_mismatch`,
g4 `body_digest_mismatch`. Example g3 argswap record (`runs/mcp/g3/argswap.jsonl`):
`opdesc_claim=6XodE_tPRR8aQfac…` vs `opdesc_recomputed=i0kbkKXfDJMnDt9r…` → deny. Example g3 bodynoise
ACCEPT (`runs/mcp/g3/bodynoise.jsonl`): the re-serialised body `{"params":{"arguments":{"b":3,"a":2},…}}`
recomputes `opdesc=6XodE_tPRR8aQfac…` = the base claim → allow.

### Lattice ordering — HELD, no exceptions

On both the MCP SDK rig and the anvil JSON-RPC rig, each level blocked **exactly** the classes above its
granularity and none below:
- g1 blocks none of {crosstool, argswap, bodynoise} — endpoint binding is satisfied by any body to the
  single POST endpoint (`runs/*/g1/*`).
- g2 adds crosstool only (selector binds operation identity, not arguments).
- g3 adds argswap (descriptor binds method+name+**canonical args**) while still accepting bodynoise.
- g4 adds bodynoise (exact-bytes binding).

The containment is strict at every step (each level blocks a proper superset), and the two rigs are
identical cell-for-cell, so the ordered-lattice claim holds with no exception observed.

## False-rejection row — the key g3 < g4 evidence

A legitimate call whose body is re-serialised (same semantics, different bytes) is the discriminator
between g3 and g4. g3 accepts it; g4 rejects it.

| honest-reserial | g1 | g2 | g3 | g4 |
|-----------------|:--:|:--:|:--:|:--:|
| MCP   (`runs/mcp/g*/honest-reserial.jsonl`)   | ACCEPT | ACCEPT | **ACCEPT** | **BLOCK** (`body_digest_mismatch`) |
| anvil (`runs/anvil/g*/honest-reserial.jsonl`) | ACCEPT | ACCEPT | **ACCEPT** | **BLOCK** (`body_digest_mismatch`) |

g4 (exact bytes) **false-rejects** a correct, semantically-identical request purely because the byte
serialisation changed — on both rigs. g3 accepts it because the canonical operation descriptor is
unchanged. This is the brittleness cost of g4 and the reason g3 is a genuinely distinct, weaker-but-
useful lattice point: g3 buys argument-integrity (which g2 lacks) without g4's serialisation fragility.
A-bodynoise (same mechanism, framed as an attacker replaying a semantically-identical body) shows the
dual: g4 "blocks" it, but what it blocks is a byte-reserialisation of the SAME operation — not a change
in effect — so g4's extra coverage over g3 is exactly (and only) byte-pedantry.

## Reproduce

```
cd experiments/x3-granularity
PY=../ablation/verifier_ablate/.venv/bin/python ./run_experiment.sh   # both rigs, g1..g4, ports 18410/18420
```
`run_experiment.sh` brings up each rig once and recreates only the `bindgate` container per level
(`BIND_LEVEL`), runs `driver.py`, writes `runs/<rig>/<level>/<case>.jsonl` (+ `summary.json`), and tears
the stack down. Build inputs: `bind_gate.py` (mounted into `bh-verifier:ablate` at
`/app/verifier/bind_gate.py`, run as `python -m verifier.bind_gate`; reuses that image's `bind.py`),
`gw/nginx.conf`, the two compose files, and `driver.py`. Keys: `harness/keys` (via `BH_KEYS_DIR`), the
same material the edge verifier trusts.

Nothing is fabricated: each cell cites one run file recording the verbatim verifier decision, bind_gate
decision + reason + claimed-vs-recomputed binding values, the app HTTP/JSON-RPC response, and the app
container log tail, keyed by the proof's `jti`.
