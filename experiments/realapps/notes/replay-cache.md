# W22 — replay-cache precondition: the jti cache is not a reliable replay defence when scaled

**Date:** 2026-11-28. **Topology** (`apps/replay/`): nginx 1.30.7 round-robins the verifier
`auth` subrequest over an upstream pool. Two `bh-verifier:latest` replicas (verA, verB, JTI_CACHE=on,
each its own in-memory cache, separate log files). Driver `scripts/replay_driver.py` presents ONE
leaked proof (one jti) repeatedly; attempt 1 is the client's honest use, attempts 2.. are the attacker
replaying the SAME proof. Host port 127.0.0.1:18130.

## Result (base run + 2 reruns, identical)
| pool | caches | honest | replays accepted | then |
|------|--------|--------|------------------|------|
| /pool1 (1 replica) | 1 shared | accept | **0** | all later replays `jti_replay` (401) |
| /pool2 (2 replicas, round-robin) | 2 independent | accept (verA) | **1** (verB) | later replays `jti_replay` (401) |

With R replicas holding independent in-memory jti caches, one leaked proof is accepted R times: each
replica rejects a jti only after it has itself seen it. The honest client's first use lands on verA;
the attacker's first replay round-robins to verB, which has never seen the jti, and is **accepted**
(HTTP 200, `allow`). Per-replica logs confirm each replica recorded exactly one `allow` for the jti.

## Why it matters
This is the A_leak replay precondition made concrete: the RFC 9449 jti/replay cache stops replay only
within one verifier process. A horizontally scaled verifier (the normal production shape) needs a
*shared* replay store; without it, a leaked proof is good once per replica. It also explains the §6.1
measurement where re-presented proofs slip through behind a multi-hop edge. The defence is a shared
cache (or short-lived proofs plus body/view binding), not the per-process cache alone.

## Provenance
`runs/replay/replay.json`, `reruns/replay/rep{1,2}.json`; per-replica decisions in
`apps/replay/logs-replay/{verA,verB}.jsonl`. Gitignored like all data.
