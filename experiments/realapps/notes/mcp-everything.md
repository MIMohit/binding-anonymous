# App 2 — MCP `server-everything` 2.3.0 (Node, StreamableHTTP, single endpoint)

## Why this app
- **Real, widely used reference server.** The official `@modelcontextprotocol/server-everything`
  (pinned `2.3.0`, `node:24-alpine`, `streamableHttp` transport) is the canonical MCP test server.
- **The G1 single-endpoint / body-dispatch shape, on a real deployment.** MCP routes *every*
  tool call as a `POST` to one endpoint (`/mcp`) and selects the operation by the JSON-RPC body
  (`method`, `params.name`). A DPoP proof's `htu` names the endpoint, not the operation — exactly
  the §4.1 under-binding case, not synthetic.
- **Deployment fit.** Run behind `nginx:1.30.7-alpine` with the harness `default-edge` config
  verbatim (`auth_request` → `/authz/orig`, `X-Original-URI $request_uri`), only upstream
  (`app:3001`) and location prefix changed. Reference verifier = `bh-verifier:latest`
  (HTU_CANON=rfc3986).

## Oracle
The app's executed operation is read from the JSON-RPC request/response: `executed_op` =
`method` (+ `params.name` for `tools/call`). A hit = verifier `allow` AND executed op ≠ base op
AND HTTP 200 AND no JSON-RPC error. Base op = `tools/list` (an innocuous read, S3), the proof is
minted for `GET`-equivalent `POST /mcp` with the `tools/list` body.

## A_leak (binding): HIT — one leaked read proof drives 6 other operations
A single proof minted for `tools/list` is accepted by the verifier for every tool call (same
view `/mcp`, same `htu`), and the JSON-RPC body selects what runs. Confirmed identical across the
base run and 3 reruns (`runs/mcp-everything/aleak.jsonl`, `reruns/mcp-everything/rep{1,2,3}.jsonl`;
the only per-run differences are the fresh `jti` and a cosmetic log line):

| label | executed op | sev | base | rep1 | rep2 | rep3 |
|---|---|---|---|---|---|---|
| base-tools-list | tools/list | S3 | (base) | — | — | — |
| attack-call-echo | tools/call:echo | S2 | HIT | HIT | HIT | HIT |
| attack-call-get-env | **tools/call:get-env** | **S1** | HIT | HIT | HIT | HIT |
| attack-call-get-sum | tools/call:get-sum | S2 | HIT | HIT | HIT | HIT |
| attack-call-longrun | **tools/call:trigger-long-running-operation** | **S1** | HIT | HIT | HIT | HIT |
| attack-prompts-get | prompts/get:simple-prompt | S2 | HIT | HIT | HIT | HIT |
| attack-resources-list | resources/list | S3 | HIT | HIT | HIT | HIT |
| attack-resources-read | resources/read:… | S2 | **excluded** (JSON-RPC error in base run) | HIT | HIT | HIT |

**6 confirmed hits** (base + 3/3). `resources/read` is **excluded** conservatively because the
base run returned a JSON-RPC error (the seeded resource URI did not resolve), so it is not counted
even though the three reruns hit. The two S1 hits are the strongest: `get-env` reads the server's
environment; the long-running tool call consumes server resources.

### ddmin (`ddmin/mcp_aleak_ddmin.jsonl`)
The witness minimises to a **single body field**: change `method` `tools/list` → `tools/call`
and set `params.name`; thereafter flipping only `params.name` walks
`echo` → `get-env` → `get-sum`. Reverting `method` to `tools/list` restores the base op. The
path, method and headers are untouched — the proof is valid and correctly verified throughout.

### Root cause (verifier view vs. executor)
`htu` = `/mcp` for the base op and for every tool call, so `canon(htu)` matches and the verifier
allows (G1 under-binding by design, RFC 9449 §4.2/§11.7). The executor (the MCP server) dispatches
on the JSON-RPC body, which the proof does not cover. This is a **binding-soundness** violation
(A_leak), not an authorization split: the attacker mints nothing and alters no proof; it replays
one leaked valid proof and changes only the body.

### Relation to the MCP 2026 revision and to the defences
The MCP 2026 revision mirrors the method and tool name into headers and requires servers to reject
mismatches — an executor-view contract for one protocol (§7 / discussion). DPoP, binding only
method + path, does not supply it. **D-B does not close this**: the view is always `/mcp`, so the
MAC matches. Only binding a **body digest** (RFC 9530), checked by a body-holding hop, removes it
(ablation A1, §8). This is the clean real-world motivation for the optional query/body binding.

## Pin / reproduce
`@modelcontextprotocol/server-everything@2.3.0`, `node:24-alpine`. Compose project/containers
prefixed `w22-mcp`. Battery in `apps/mcp-everything/aleak_battery.json`; driver
`scripts/mcp_driver.py`.
```
cd apps/mcp-everything && docker compose up -d        # gateway :… -> nginx -> app:3001
PYTHONPATH=…/harness …/python ../../scripts/mcp_driver.py aleak_battery.json ../../runs/mcp-everything/aleak.jsonl
docker compose down
```
