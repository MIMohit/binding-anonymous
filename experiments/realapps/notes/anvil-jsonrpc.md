# W22 — real single-endpoint JSON-RPC binding hit (anvil / Ethereum)

**Date:** 2026-11-28. **Server:** anvil v1.5.1 (Foundry, image `ghcr.io/foundry-rs/foundry:stable`,
`anvil --host 0.0.0.0 --accounts 3`). **Topology** (`apps/anvil/`): nginx 1.30.7 edge
`--auth_request-->` `bh-verifier:latest` (reference RFC 9449 verifier, HTU_CANON=rfc3986, JTI_CACHE=on,
VIEW_MAC=off) and `proxy_pass --> app:8545`. Host port 127.0.0.1:18120. Driver
`scripts/jsonrpc_driver.py`; battery `apps/anvil/aleak_battery.json`.

## Mechanism (G1 under-binding, same class as MCP)
Every Ethereum JSON-RPC call is one `POST /`; the body `method` selects the operation. A DPoP proof
binds only (htm=POST, htu=ORIGIN+/). One proof the client minted for the benign read
`eth_blockNumber` is accepted by the verifier for every method; the body chooses what runs.

## Result (A_leak, base run + 2 reruns, identical: 7/7 attack methods)
Oracle = the node's own JSON-RPC response (success = a `result` member, no `error`, HTTP 200, verifier
`allow`); for `anvil_setBalance` a confirmation `eth_getBalance` read.

| method | sev | executed | note |
|--------|-----|----------|------|
| web3_clientVersion | S3 | yes | info read |
| eth_accounts | S3 | yes | lists funded accounts |
| **anvil_setBalance** | **S1** | yes | **state mutation CONFIRMED**: balance -> 0xdeadbeef (eth_getBalance) |
| **anvil_impersonateAccount** | **S1** | yes | send-as-any-address primitive |
| **anvil_setCode** | **S1** | yes | overwrites account bytecode |
| evm_mine | S2 | yes | advances chain state |
| evm_setNextBlockTimestamp | S2 | yes | controls block time |

All 7 accepted by the verifier (one leaked read proof) and executed by the node, 3 of them S1
state-mutating admin methods, `anvil_setBalance` confirmed to actually change on-chain balance. Stable
across base + rep1 + rep2 (7 hits each). The base `eth_blockNumber` op also executes, as it must.
This is a second real-application binding-soundness violation, on a different protocol and community
(Ethereum JSON-RPC) from MCP, confirming the single-endpoint/body-dispatch class is not MCP-specific.

## Provenance
`runs/anvil/aleak.jsonl`, `reruns/anvil/rep{1,2}.jsonl`, verifier decisions in
`apps/anvil/logs-anvil/verifier.jsonl` (all `allow`). Gitignored like all `*.jsonl`.
