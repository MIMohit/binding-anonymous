# W22 — D-B+digest closes the MCP body-dispatch hit on the real server

**Date:** 2026-11-28. **Server:** `@modelcontextprotocol/server-everything` 2.3.0 (image
`w22-mcp-everything:latest`, falls back to `npx -y @modelcontextprotocol/server-everything@2.3.0
streamableHttp`). **Topology** (`apps/mcp-defence/`): nginx 1.30.7 edge `--auth_request-->`
`bh-verifier:ablate-digest` (BIND_CLAIMS=+digest, QUERY_CANON=rfc3986, JTI_CACHE=on, VIEW_MAC=off)
and `proxy_pass --> digest_gate` (body-holding hop, image `bh-verifier:ablate`, `python -m
verifier.digest_gate`, UPSTREAM=app:3001) `--> MCP app:3001`. Host port 127.0.0.1:18112.
Driver `scripts/mcp_defence_driver.py`; same battery as the baseline hit
(`apps/mcp-everything/aleak_battery.json`, 1 base op + 7 attack ops).

## Threat model (unchanged from the baseline A_leak hit)
The attacker holds valid DPoP proofs for `POST /mcp` (the single view) but NOT the client's signing
key. Under +digest each proof carries a **signed** claim `cdig = Content-Digest(body)`. The leaked
proof was minted by the client for the benign base op `tools/list`, so every proof the attacker can
present has `cdig = digest(tools/list body)`. The attacker can change the JSON-RPC body freely (no
key needed) but cannot re-sign `cdig`, and the body-holding hop re-checks the `Content-Digest`
header against the actual bytes.

## Result (base run + 2 reruns, identical)
| mode | what the attacker sends | privileged ops executed | blocked where |
|------|-------------------------|------------------------:|---------------|
| honest | body + matching signed cdig + matching header | 8/8 execute | — (0 false rejection) |
| attack_keephdr | leaked proof (cdig=base) + base header, body swapped | **0/7** | digest_gate 400 `body_digest_mismatch` |
| attack_rewrite | cdig=base (signed), header forged to swapped body | **0/7** | verifier 401 `digest_mismatch` |

Baseline (no defence, `apps/mcp-everything`): one leaked `tools/list` proof drives 6 other operations
(get-env + long-running are S1). With D-B+digest **every** swapped-body operation is rejected (7/7
attack probes, covering those 6), while the honest client's own 8 calls all pass. The base
`tools/list` op — the operation the proof was actually minted for — still executes, as it must.

## Why D-B (view MAC) alone does not close it
The D-B view MAC is `HMAC(jti‖POST‖canon_path(/mcp)‖jkt)` (verifier_ablate/core.py `view_mac`): the
body is not an input, and every MCP operation is `POST /mcp`, so the MAC is identical for `tools/list`
and `get-env`. A hop checking only the view MAC cannot distinguish them. Only a body digest, checked
by a hop that holds the body, removes the hit — exactly what the discussion claims.

## Provenance
Raw: `runs/mcp-defence/{honest,attack_keephdr,attack_rewrite}.jsonl` + `summary.json`;
`reruns/mcp-defence/rep{1,2}/`; verifier/gate decisions in
`apps/mcp-defence/logs-defence/{verifier,digest_gate}.jsonl` (7 `body_digest_mismatch` gate denies,
7 `digest_mismatch` verifier denies, 19 allow). Gitignored like all `*.jsonl`.
