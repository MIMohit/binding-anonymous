# X2 — Pre-registered blind predictions (selector-coverage criterion)

**Frozen before any target is built or tested.** Committed by the integrator; the test worker
MUST NOT edit this file. Observed outcomes go in `OBSERVED.md` and are compared in `REPORT.md`.

## Criterion under test (H1)
A deployment is binding-sound at granularity *g* iff every request field the executor's
selector σ_g reads is either covered by the proof's claims C(π) or fixed by the verifier's
view, after composing the verifier→executor transformations. DPoP covers only method and
query-less path (g1 = endpoint). So: if σ_g reads any field outside method+path, predict
**unsound** at that g; if σ_g reads only method+path, predict **sound**.

Granularity levels: g1 endpoint (method+path) · g2 selector (operation name) · g3 selector+args · g4 bytes.

## Target selection rule
Most-starred open-source implementation per API style that (a) exposes a single/few HTTP
endpoints and (b) can run behind the reference DPoP verifier (NGINX `/authz/orig` or Envoy
`/authz/envoy` adapter). One positive control (operation in path) and one cross-scheme control
(a scheme that binds the body) are included on purpose.

## Predictions

| # | Target | API style | Where σ reads the operation | Predicted g1 sound? | Predicted resolution (one proof) | Rationale |
|---|---|---|---|---|---|---|
| T1 | graphql-yoga (single `POST /graphql`) | GraphQL | request body: operation type + root field | **UNSOUND** | ≥ #root fields reachable (query+mutation) | body selects op; htu is the one endpoint |
| T2 | minimal JSON-RPC 2.0 server, batch enabled (`POST /rpc`) | JSON-RPC batch | request body: array of method names | **UNSOUND** | = batch length (distinct methods in one array) | one proof authorises an N-call batch |
| T3 | Envoy gRPC-JSON transcoder → gRPC backend | gRPC transcoding | **URL path** maps to the gRPC method | **SOUND** (control) | 1 | method is in the path, which htu covers |
| T4 | MinIO (SigV4), object GET vs PUT vs DELETE | S3 / SigV4 | method + path + payload hash, all signed | **SOUND at g4** (cross-scheme control) | 1 | SigV4 canonical request covers body hash; places SigV4 at g4 on the lattice |

### Secondary (only if T1–T4 finish): 
- T5 OData `$batch` (body carries sub-requests) → predict **UNSOUND**, resolution = sub-request count.
- T6 a second MCP SDK with DPoP support, **if one exists** (to verify — may not) → predict **UNSOUND** like the TS SDK.

## Falsification
H1 is falsified by any target where predicted and observed soundness differ, unless the miss is
explained by an unmodelled transformation that is then reported. T3 and T4 are the controls: if a
predicted-sound target tests unsound, that is a genuine miss and must be reported, not hidden.

## What counts as "executed"
An operation counts as executed only on a success response with a confirming read-back
(matching the existing oracle's rule; `isError`/JSON-RPC error results are excluded).
No number in REPORT.md is written by hand — each cites a recorded run file.

---

## Extension (round 2) — frozen before building/testing the new targets

Eight further targets, to take the blind set to twelve. Same criterion, same
rule, same falsification condition. Predictions below are committed before any
of these is built or run.

| # | Target | API style | Where σ reads the operation | Predicted g1 sound? | Predicted resolution |
|---|---|---|---|---|---|
| T5 | OData v4 `$batch` | OData batch | body: array of sub-requests | **UNSOUND** | = sub-request count |
| T6 | OpenSearch/Elasticsearch `_bulk` | NDJSON bulk | body: newline-delimited ops | **UNSOUND** | = bulk op count |
| T7 | tRPC HTTP batch link | tRPC batch | body/query: procedure list | **UNSOUND** | = batch length |
| T8 | SOAP 1.1 endpoint | SOAP | `SOAPAction` header / body element | **UNSOUND** | ≥ #operations exposed |
| T9 | generic JSON-RPC single-call (distinct impl) | JSON-RPC | body: `method` | **UNSOUND** | ≥ #methods exposed |
| T10 | Twirp (or ConnectRPC) | RPC-over-HTTP | **URL path** carries the method | **SOUND** (control) | 1 |
| T11 | gRPC-Web | gRPC-Web | **URL path** carries the method | **SOUND** (control) | 1 |
| T12 | HTTP Message Signatures (RFC 9421), `content-digest` covered | signature scheme | method+path+body digest signed | **SOUND at g4** (cross-scheme control) | 1 |

Priority order for the worker: T5, T6, T9 (cheap, predicted-unsound), T10/T11
(predicted-sound path controls), T12 (cross-scheme control), then T7, T8. Build
as many as feasible in Docker; report honestly which could not be built rather
than guessing. A predicted-sound target that tests unsound is a real miss and
must be reported.
