# X4b — g3 vs g4 under REAL production body-transforming gateway components

**Question (pre-registered, `PREREG.md`, frozen before testing).** X4 showed that a byte digest (**g4**)
false-rejects honest traffic while the semantic descriptor (**g3**) does not, when a body-rewriting
intermediary sits in front of the body-holding hop — but X4 used *our own* rewrite proxy. X4b replaces
that proxy with **stock components of real gateways**, configured only with their **documented
body-transformation features** (no custom proxy code), and asks the same question:

> **H4b:** wherever a stock gateway feature changes body bytes before the body-holding hop, g4
> false-rejects honest traffic and g3 does not; both still block the argument swap. If a feature turns
> out NOT to alter bytes (or not to apply to JSON-RPC bodies), that is reported as a finding.

## Topology

The edge/hop/app stack is **identical to X4** (reused verbatim: `bind_gate.py`, `gw/nginx.conf`, the
`bh-verifier` RFC 9449 forward-auth edge, and the real app images). The only change: X4's custom
`rewrite_proxy.py` is **replaced by a real gateway placed in front of the edge**:

```
client --operations--> REAL GATEWAY (stock body-transform) --> nginx edge --(forward-auth)--> bh-verifier (RFC 9449)
                                                                      \--(proxy_pass)--> bind_gate [g3|g4] --> real app
client --init (direct, unperturbed)--> nginx edge
```

The MCP `initialize` handshake is sent **directly to the edge** (bypassing the gateway), so the
experiment measures what the gateway+hop do to *operation* traffic, not to session setup. The gateway
changes the JSON-RPC **body** and fixes **Content-Length**; being stock, none of these features is
digest-aware, so **none recomputes `Content-Digest`** — the client's proof/`Content-Digest` was minted
over the base body, and the hop now sees bytes that differ from it. Host is preserved (`pass_host`/
`preserve_host`/Envoy default) so the edge's DPoP `htu` check still matches.

### Real gateways and their documented body-transform feature

1. **APISIX** `apache/apisix:3.21.0-debian`, standalone — stock **`body-transformer`** plugin, a request
   template (`gateways/apisix/apisix.yaml`) that decodes the JSON body, adds one top-level field `_gw`,
   and re-encodes.
2. **Envoy** `envoyproxy/envoy:v1.39.6` — stock **Lua HTTP filter** (`gateways/envoy/envoy.yaml`),
   `envoy_on_request` buffers the body and adds one top-level JSON field `_gw`, Envoy recomputes
   Content-Length.
3. **Kong OSS** `kong:3.9.5`, DB-less — stock **`request-transformer`** plugin, `config.add.body`
   (`gateways/kong/kong.yml`) adds `_gw` to the body.

**Rigs** (real app code, Docker only): MCP `@modelcontextprotocol/server-everything`
(`w22-mcp-everything`), base op `tools/call get-sum {a:2,b:3}`; anvil `ghcr.io/foundry-rs/foundry:stable`,
base op `anvil_setBalance [acct,0xdeadbeef]`. Ports 18600–18623 (within the 18600–18699 budget).

**Metric (pre-registered).** Honest false-rejection = fraction of **N=200** legitimate base calls the
**hop** (`bind_gate`) blocks, Wilson 95% CI. Security = replay the same-tool **argument-swap** attack
(plus cross-tool), 20× each, through the gateway; confirm g3 **and** g4 still block. Bytes-changed is
**measured, not assumed**: the hop records `sha256` of the body it received, compared per call to the
client-sent body `sha256` (`bind_gate.py` + `driver_x4b.py`). Every number cites a run file under
`runs/<gateway>/<rig>/<level>/{honest,attack}.jsonl` + `summary.json`.

## Did the gateways actually rewrite the bytes? (premise under test)

**Yes — all three, on both rigs, 200/200 honest calls** (`summary.json` `honest.bytes_changed=200`).
The literal body each gateway forwarded upstream (captured with a throwaway echo in place of the edge,
`capture/`), client having sent
`{"jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"get-sum","arguments":{"a":2,"b":3}}}`:

| gateway | body the hop receives | how it changed |
|--|--|--|
| APISIX | `{"method":"tools/call","params":{"arguments":{"b":3,"a":2},"name":"get-sum"},"jsonrpc":"2.0","_gw":"apisix-x4b","id":10}` | `_gw` added + full re-encode (key reorder) |
| Envoy | `{"_gw":"envoy-x4b","jsonrpc":"2.0","id":10,"method":"tools/call","params":{"name":"get-sum","arguments":{"a":2,"b":3}}}` | `_gw` inserted after first `{` (rest byte-identical) |
| Kong | `{"params":{"name":"get-sum","arguments":{"a":2,"b":3}},"_gw":"kong-x4b","id":10,"method":"tools/call","jsonrpc":"2.0"}` | `_gw` added + full re-encode (key reorder) |

In every case `params` (the operation `name` + `arguments`) is preserved — so the g3 operation
descriptor `[method,name,args]` is unchanged (APISIX's reordering of the `arguments` keys canonicalises
identically) — and none recomputes `Content-Digest`. **Kong `request-transformer` `add.body` DOES rewrite
the JSON-RPC body for `application/json`** (the open question in `PREREG.md` §3): it is not a no-op here.

## Results — honest false-rejection (hop-blocked / 200), Wilson 95% CI

| gateway | rig | bytes changed? | **g3** hop-FRR (CI) | **g4** hop-FRR (CI) | attack blocked (g3 & g4)? |
|--|--|:--:|:--:|:--:|:--:|
| APISIX `body-transformer` | mcp | **yes** (200/200) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] | yes (20/20 each) |
| APISIX `body-transformer` | anvil | **yes** (200/200) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] | yes (20/20 each) |
| Envoy Lua filter | mcp | **yes** (200/200) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] | yes (20/20 each) |
| Envoy Lua filter | anvil | **yes** (200/200) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] | yes (20/20 each) |
| Kong `request-transformer` | mcp | **yes** (200/200) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] | yes (20/20 each) |
| Kong `request-transformer` | anvil | **yes** (200/200) | **0.000** [0.000, 0.019] | **1.000** [0.981, 1.000] | yes (20/20 each) |

g4 deny reason in every rejecting cell: **`body_digest_mismatch`** (HTTP 400), 200/200. g3 never rejected
a single honest call in any of the six gateway×rig cells (0/200 each).

### Security preserved — attack still blocked under every real gateway

Same-tool argument-swap **and** cross-tool, 20 replays each, through each gateway, at g3 and g4:

| | g3 blocks (reason) | g4 blocks (reason) |
|--|:--:|:--:|
| **argswap**, all 6 gateway×rig | **20/20 `descriptor_mismatch`** | **20/20 `body_digest_mismatch`** |
| **crosstool**, all 6 gateway×rig | **20/20 `descriptor_mismatch`** | **20/20 `body_digest_mismatch`** |

`security_preserved=true` in all 12 `summary.json`; **0 attack calls executed anywhere**. The gateway
rewrites envelope/whitespace/field-order but never the `arguments`, so the g3 descriptor still reflects
the swapped args and denies; g4 denies on the byte mismatch.

## How H4b resolved

**H4b HELD, in its strong form, in every one of the six gateway×rig cells.** Using nothing but the
documented body-transform feature of three real, widely-deployed gateways:

- all three gateways **actually rewrote the body bytes** before the hop (200/200, both rigs — measured
  by hash compare, with the literal transformed bodies captured above);
- **g4 false-rejected 100%** of honest traffic (FRR=1.000, CI lower bound 0.981) — the entire honest
  stream — on `body_digest_mismatch`;
- **g3 false-rejected 0%** (FRR=0.000, CI upper bound 0.019) while still parsing and matching the
  operation descriptor;
- **both g3 and g4 blocked** the argument-swap and cross-tool attacks 20/20 (0 executed).

No gateway feature turned out to be a no-op on this content type — including Kong's `request-transformer`,
which the prereg flagged as uncertain. So X4b **confirms X4's result with stock production components,
not our own proxy**: an exact-bytes binding (g4, `content_digest`-style) is false-rejected by ordinary
gateway body-transforms, and the g3 semantic descriptor pays none of that cost while keeping full attack
coverage.

### Secondary observation — app envelope strictness (not a hop metric, `executed`=0)

The headline metric is **hop** false-rejection (what `bind_gate` blocks), per the prereg. Separately,
`executed` is **0/200** in every honest cell, for a reason **orthogonal to the binding hop**: all three
gateways add `_gw` as a **top-level** JSON member (that is what `request-transformer add.body` and a
generic body-transform do), and both strict JSON-RPC parsers reject an unknown top-level member —
MCP server-everything answers `-32700 "Parse error: Invalid JSON-RPC message"`, anvil answers
`-32600 "Invalid request"` (`runs/*/g3/honest.jsonl`). This is the *app* rejecting the envelope, **not
the binding hop false-rejecting** (the hop `gate_decision=allow`, FRR still 0). It is the same
app-tolerance axis X4 flagged for its anvil/top-level `trace` case, here generalised: real gateway
add-a-field features operate at the top level, which strict JSON-RPC apps reject at the application layer
— independent of, and downstream of, the g3/g4 binding decision this experiment measures.

## Reproduce

```
cd binding/experiments/x4b-real-gateways
./run_experiment.sh                       # all 3 gateways x {mcp,anvil} x {g3,g4}; N_HONEST=200 N_ATTACK=20
# knobs: GATEWAYS="apisix envoy kong" RIGS="mcp anvil" LEVELS="g3 g4" N_HONEST=200 N_ATTACK=20
# PY defaults to ../ablation/verifier_ablate/.venv/bin/python ; KEYS_DIR defaults to ../../harness/keys
```

`gen_compose.sh` emits the six `docker-compose.<gateway>.<rig>.yml` files (same edge/hop/app as X4, with
the real gateway in front). `run_experiment.sh` brings up each stack, recreates `bindgate` per
`BIND_LEVEL`, runs `driver_x4b.py`, writes `runs/<gateway>/<rig>/<level>/{honest,attack}.jsonl` +
`summary.json`, and tears the stack down (`down -v`). Gateway configs: `gateways/apisix/{config,apisix}.yaml`,
`gateways/envoy/envoy.yaml`, `gateways/kong/kong.yml`. The transformed-body capture:
`docker compose -f docker-compose.<gw>.mcp.yml -f capture/override.yml up -d edge gateway` then
`docker logs x4b-<gw>-mcp-edge`. Nothing is fabricated: each cell cites run files recording the verbatim
verifier decision, the `bind_gate` decision + reason + recomputed-vs-claimed binding values + the
`sha256` of the body the hop received, the client-sent `sha256`, and the app's HTTP/JSON-RPC response.
