# anvil defence: +digest claim and body-holding hop on the real JSON-RPC node (2026-11-28)

**Question.** Does the body-digest defence, already shown to close the MCP body-dispatch hit
(notes/mcp-defence.md), also close the anvil JSON-RPC hit (notes/anvil-jsonrpc.md)? Before this run the
paper's claim that the digest "closes both" servers was measured on MCP only.

**Topology** (`apps/anvil-defence/`): `nginx:1.30.7-alpine` edge (same config as `apps/mcp-defence`),
`auth_request` to `bh-verifier:ablate-digest` (`BIND_CLAIMS=+digest`, `JTI_CACHE=on`, `VIEW_MAC=off`),
`proxy_pass` to `digest_gate` (`bh-verifier:ablate`, `python -m verifier.digest_gate`, `UPSTREAM=app:8545`),
then `ghcr.io/foundry-rs/foundry:stable` anvil 1.5.1. Battery: `apps/anvil/aleak_battery.json` (base
`eth_blockNumber` and 7 attack methods, 3 S1 admin methods).

**Driver** `scripts/anvil_defence_driver.py`. The attacker holds proofs minted for the base body
(signed `cdig` = Content-Digest of `eth_blockNumber`). Order on a fresh node: attack_keephdr,
attack_rewrite, honest `eth_getBalance` check, honest mode, final balance check.

**Result (base, rerun1, rerun2 on freshly recreated topologies; identical):**

| mode | attack methods executed | gate denies | verifier denies |
|---|---|---|---|
| attack_keephdr (signed header kept, body swapped) | 0/7 | 7 (`body_digest_mismatch`) | 0 |
| attack_rewrite (header forged to new body) | 0/7 | 0 | 7 (`digest_mismatch`) |
| honest (each call minted for its own body) | 8/8 executed | 0 | 0 |

The base call executes in the attack modes because its body is unchanged. The balance of
`0xf39F...2266` is `0x21e19e0c9bab2400000` before and after both attack modes (the attacker's
`anvil_setBalance` had no effect), and `0xdeadbeef` after the honest mode (the honest client's own
admin call works, so there is no false rejection).

Raw: `runs/anvil-defence/{base,rerun1,rerun2}/{attack_keephdr,attack_rewrite,honest}.jsonl` (gitignored)
and `summary.json` (tracked). Verifier/gate logs: `apps/anvil-defence/logs-defence/*.jsonl` (gitignored).
