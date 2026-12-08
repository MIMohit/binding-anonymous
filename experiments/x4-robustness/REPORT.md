# X4 — Robustness of binding under body-rewriting intermediaries

**Question (pre-registered, `PREREG.md`, committed before the run).** A byte digest (**g4**) binds the exact
request body; the semantic descriptor (**g3**) binds method + operation name + canonicalised arguments.
When a legitimate intermediary rewrites the request body *without changing its meaning*, does g4
false-reject honest traffic, and does g3 avoid that while still blocking attacks?

## Topology

Identical edge/hop stack to X3 (reused verbatim: `bind_gate.py`, `gw/nginx.conf`, the real app images
and the `bh-verifier` edge), with a **body-rewriting intermediary inserted in front of the edge**:

```
client -> intermediary (rewrite_proxy.py) -> nginx edge --(forward-auth)--> bh-verifier (RFC 9449)
                                                 \--(proxy_pass)--> bind_gate [g3|g4] -> real app
```

The intermediary rewrites the JSON-RPC **body** and fixes **Content-Length** only. It is **not
digest-aware**: it does not recompute `Content-Digest` and does not hold the client's signing key -- so a
client that minted its proof/`Content-Digest` over the **base** body now emits bytes the body-holding hop
sees differ from that base. This is exactly how a real intermediary breaks an end-to-end byte digest.
The MCP `initialize` handshake is sent **directly to the edge** (unperturbed), so the experiment measures
what the hop does to *operation* traffic, not to session setup.

**Intermediaries** (`proxies/rewrite_proxy.py`, `TRANSFORM=`):
1. **`meta`** -- MCP `_meta` envelope injection. The modern SDK (2026-07-28) path adds `_meta` into the
   JSON-RPC `params` object. Object-params (MCP) -> `_meta` inserted. Array-params (anvil positional
   JSON-RPC) -> the envelope path **does not apply**, body forwarded unchanged (a genuine, recorded no-op).
2. **`reserialize`** -- parse then re-emit with sorted keys + indentation + integral-number normalisation.
3. **`trace`** -- trace-context injector adds a `traceparent` field (inside `params` for object-params;
   at the JSON-RPC top level for array-params -- in both cases outside the g3 operation descriptor).

**Rigs** (real app code, Docker only): MCP `@modelcontextprotocol/server-everything` (`w22-mcp-everything`),
base op `tools/call get-sum {a:2,b:3}`; anvil `ghcr.io/foundry-rs/foundry:stable`, base op
`anvil_setBalance [acct,0xdeadbeef]`. Ports 18510/18511 (mcp), 18520/18521 (anvil).

**Metric.** As pre-registered: honest false-rejection = fraction of N=200 legitimate calls the **hop**
(bind_gate) blocks, with Wilson 95% CI. Security = replay the same-tool **argument-swap** attack (plus a
cross-tool attack) N=20x through the intermediary; confirm g3 **and** g4 still block. Every number cites a
run file under `runs/<rig>/<transform>/<level>/{honest,attack}.jsonl` (+ `summary.json`).

## Results -- honest false-rejection (hop-blocked / 200), Wilson 95% CI

| intermediary | rig | bytes changed? | **g3** hop-FRR (CI) | **g4** hop-FRR (CI) |
|--------------|-----|:---:|:---:|:---:|
| `meta` (`_meta` envelope) | mcp | yes (`_meta` injected) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] |
| `meta` (`_meta` envelope) | anvil | **no** (array params -> no-op) | **0.000** [0.000, 0.019] | **0.000** [0.000, 0.019] |
| `reserialize` (sort+indent) | mcp | yes | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] |
| `reserialize` (sort+indent) | anvil | yes | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] |
| `trace` (traceparent) | mcp | yes | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] |
| `trace` (traceparent) | anvil | yes | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] |

g4 deny reason in every rejecting cell: **`body_digest_mismatch`** (HTTP 400), 200/200. g3 never rejected a
single honest call in any of the six cells (0/200 each). "bytes changed?" is measured, not assumed, from the
intermediary's own log (`logs-<rig>/proxy.jsonl`, 480 operation requests/transform): `meta` on anvil is a
true no-op (`"note":"meta_na_array_params_noop","changed":false` x480); every other cell is `"changed":true`.

### Security preserved -- attack still blocked under every intermediary

Same-tool argument-swap **and** cross-tool, 20 replays each, through each intermediary, at g3 and g4:

| | g3 blocks (reason) | g4 blocks (reason) |
|--|:--:|:--:|
| **argswap**, all 6 intermediary x rig | **20/20 `descriptor_mismatch`** | **20/20 `body_digest_mismatch`** |
| **crosstool**, all 6 intermediary x rig | **20/20 `descriptor_mismatch`** | **20/20 `body_digest_mismatch`** |

`security_preserved=true` in all 12 `summary.json` files: 0 attack calls executed anywhere. The intermediary
does **not** reopen the gap -- it rewrites envelope/whitespace/trace fields, never the `arguments`, so the g3
descriptor still reflects the swapped args and denies; g4 denies on the byte mismatch.

## How H4 resolved

**H4 (pre-registered):** under an intermediary that changes the body's bytes but not its meaning, g4 has
non-zero false rejection while g3 has zero, and both still block the argument swap.

**H4 HELD** in every cell where the intermediary actually rewrote the bytes (5 of 6 intermediary x rig
combinations): g4 false-rejected **100%** of honest traffic (FRR=1.000, CI lower bound 0.981), g3
false-rejected **0%** (FRR=0.000, CI upper bound 0.019), and both g3 and g4 blocked the argument-swap
(and cross-tool) attack 20/20. The g3 advantage over g4 here is not marginal -- it is the entire honest
request stream.

**The one no-op cell is the prereg's explicitly-anticipated valid exception, not a failure.** On the anvil
rig the `_meta` envelope path does not apply to positional (array) params, so the intermediary forwarded the
body **unchanged** -- and g4's false-rejection was therefore **0/200** (and honest traffic executed, 200/200).
As `PREREG.md` states verbatim, "if an intermediary does not actually change the bytes the hop sees, g4 FRR
may be 0, which is a valid and important result": where no intermediary alters the body, the byte digest is
robust at no honest cost -- direct evidence (for that transport) that an exact-bytes binding could be used
without false rejection. g3 is also 0 here, so this cell does not distinguish them; it simply confirms g4 is
only fragile *when* an in-path component rewrites the body, which is the whole point.

**Net:** this is **not a null result for g3 and not a failure for H4.** g3's semantic descriptor is robust
to all three real body-rewriting transforms on both rigs (0% false rejection, tight CI) while preserving the
full attack coverage; g4's byte digest false-rejects the entire honest stream the moment any of these
intermediaries touches the body. The result quantifies the robustness cost of an exact-bytes binding
(`content_digest`-style, cf. SEP-1932) under ordinary production intermediaries, and shows g3 pays none of it.

### Secondary observation -- app envelope-tolerance (not a hop metric)

The headline metric is **hop** false-rejection (what `bind_gate` blocks), per the prereg. Separately recorded
`executed` flags show one app-level nuance independent of the binding hop: on anvil, the `trace` injector
places `traceparent` at the JSON-RPC **top level** (array params leave no object to host it), and anvil's
strict JSON-RPC parser answers `-32600 "Invalid request"` -- so `runs/anvil/trace/g3/honest.jsonl` shows
`gate_decision=allow` (**hop FRR still 0**) but `executed=false`. This is the *app* rejecting an unknown
envelope member, not the binding hop false-rejecting. On MCP (object params) `traceparent`/`_meta` sit inside
`params` and the server executes normally (`runs/mcp/*/g3/honest.jsonl`: 200/200 executed); anvil `reserialize`
and `meta` likewise execute 200/200. We report hop-FRR as the binding result and flag this as an orthogonal
transport-tolerance detail.

## Reproduce

```
cd binding/experiments/x4-robustness
PY=../ablation/verifier_ablate/.venv/bin/python ./run_experiment.sh
# both rigs x {meta,reserialize,trace} x {g3,g4}; N_HONEST=200 N_ATTACK=20; ports 18510/18511, 18520/18521
```

`run_experiment.sh` brings up each rig (`docker-compose.{mcp,anvil}.yml`), then for each `TRANSFORM` and
`BIND_LEVEL` recreates the `intermediary` and `bindgate` containers and runs `driver_x4.py`, writing
`runs/<rig>/<transform>/<level>/{honest,attack}.jsonl` (one line per call) + `summary.json`, and tears the
stack down (`down -v`). Build inputs: `proxies/rewrite_proxy.py` (the intermediary, mounted into
`bh-verifier:ablate`), `bind_gate.py` + `gw/nginx.conf` (copied verbatim from X3), the two compose files,
`driver_x4.py`. Keys: `binding/harness/keys` via `KEYS_DIR` (the material the edge verifier trusts and the
driver mints with -- consistent, so every honest g3 ACCEPT is itself the client/hop canonicalisation
cross-check). Nothing is fabricated: each cell cites run files recording the verbatim verifier decision,
bind_gate decision + reason + claimed-vs-recomputed binding values, the app HTTP/JSON-RPC response, and the
intermediary's per-request transform log (`logs-<rig>/proxy.jsonl`).
