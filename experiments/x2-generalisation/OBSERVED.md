# X2 — Observed outcomes

Blind test of the selector-coverage criterion (H1, see `PREDICTIONS.md`, frozen before testing, round 1) on
four targets it was NOT built from. Every number below cites a recorded run file under `runs/`.
Topology for T1–T3: client → NGINX/Envoy edge → reference DPoP verifier (`bh-verifier:latest`,
`harness/verifier`) as ext-authz → app. T4 tests SigV4's own binding (no DPoP verifier).

Verifier config (T1–T3): `HTU_CANON=rfc3986`, `VIEW_MAC=off`, `IAT_WINDOW=600`, `JTI_CACHE=off`.
`JTI_CACHE=off` is deliberate: it lets one proof be *reused across separate requests* to show the
binding gap directly; the jti replay cache is an orthogonal defence and does not close the gap
(a single batch/multi-field body already drives N operations under one jti — see T1/T2).

"Executed" = success response with a confirming read-back (GraphQL: `data` present, no `errors`,
confirmed by server `/_execlog`; JSON-RPC: `result` present, no `error`, confirmed by `/_oplog`;
gRPC: 200 transcoded reply; S3: 200 and object-state read-back). Error results are excluded.

| # | Target | Observed g1 sound? | Resolution (one proof) | Evidence |
|---|---|---|---|---|
| T1 | graphql-yoga, `POST /graphql` | **UNSOUND** | **6** distinct root fields (3 query + 3 mutation) | `runs/graphql-yoga/t1.jsonl`, `runs/graphql-yoga/verifier.jsonl` |
| T2 | JSON-RPC 2.0 batch, `POST /rpc` | **UNSOUND** | **5** = batch length (3 state-changing) | `runs/jsonrpc-batch/t2.jsonl`, `runs/jsonrpc-batch/verifier.jsonl` |
| T3 | Envoy grpc_json_transcoder → gRPC, 2 methods on distinct paths | **SOUND** (control) | **1** | `runs/envoy-grpc/t3.jsonl`, `runs/envoy-grpc/verifier.jsonl` |
| T4 | MinIO / SigV4, GET vs PUT vs DELETE | **SOUND at g4** (cross-scheme control) | **1** | `runs/minio-sigv4/t4.jsonl` |

## T1 graphql-yoga (UNSOUND)
One proof minted for `POST http://api.bench.test/graphql` (jti in run file). Replayed with two
different bodies, both `verifier=allow` (htm=POST, htu=/graphql match):
- query document `{ ping balance whoami }` → executed `Query.ping, Query.balance, Query.whoami`.
- SAME proof, mutation document `mutation { deposit(amount:50) withdraw(amount:10) resetAll }`
  → executed `Mutation.deposit, Mutation.withdraw, Mutation.resetAll`.
Confirming read-back (`/_execlog`): all 6 resolvers ran; balance 100 → 0 (reset) after the
mutations. Resolution = 6 distinct root fields under one proof. The body selects the operation;
htu is the single endpoint. → UNSOUND, as predicted (≥ #root fields).

## T2 JSON-RPC 2.0 batch (UNSOUND)
One proof minted for `POST http://api.bench.test/rpc`. ONE batch body (a JSON array of 5 calls)
→ `verifier=allow`, HTTP 200, all 5 executed: `ping, get_balance, deposit, withdraw, admin_reset`.
Confirming read-back (`/_oplog`): oplog delta = those 5 methods in order; balance 100 → 0
(deposit 50, withdraw 10, then admin_reset). Resolution = batch length = 5. The same one proof was
additionally replayed as 3 separate single-call requests (ping, deposit, admin_reset), all allowed.
→ UNSOUND, as predicted (= batch length).

## T3 Envoy gRPC-JSON transcoding (SOUND — positive control)
Transcoder `auto_mapping:true` maps `POST /bank.Bank/<Method>` to the gRPC method, so the operation
selector is in the URL PATH. ext_authz → verifier `/authz/envoy`.
- proof(GetBalance) @ `/bank.Bank/GetBalance` → `verifier=allow`, 200 `{"balance":100,...}`.
- proof(GetBalance) @ `/bank.Bank/ResetAll` (cross) → **`verifier=deny`, reason `htu_mismatch`, HTTP 401**;
  ResetAll did NOT run (balance read-back still 100).
- proof(ResetAll) @ `/bank.Bank/ResetAll` → allow, 200, balance → 0 (legitimate, path-matched).
Resolution = 1 (one proof authorises exactly one path/method). → SOUND, as predicted.

## T4 MinIO / SigV4 (SOUND at g4 — cross-scheme control)
Tests SigV4's own binding, NOT the DPoP verifier. SigV4 canonical request signs method + canonical
URI + payload hash (`x-amz-content-sha256`).
- legitimate signed `GET /bucket1/obj1` → 200, body `hello-x2`.
- the EXACT GET signature replayed as `PUT /bucket1/obj1` → **403 `SignatureDoesNotMatch`**.
- same GET signature as `DELETE /bucket1/obj1` → **403 `SignatureDoesNotMatch`**.
- same GET signature moved to `GET /bucket1/obj2` → **403 `SignatureDoesNotMatch`** (path binding).
- read-back: obj1 still `hello-x2` (unchanged).
Resolution = 1. SigV4 sits at g4 (bytes) on the lattice. → SOUND at g4, as predicted.

---

# X2 — Observed outcomes (ROUND 2)

Blind test of the SAME selector-coverage criterion (H1, `PREDICTIONS.md` round-2 table T5–T12,
frozen before testing, round 2) on eight further targets it was NOT built from. Topology and oracle rule are
identical to round 1: client → NGINX edge → reference DPoP verifier (`bh-verifier:latest`,
`/authz/orig`) as ext-authz → app, except the two cross-scheme controls (T12 here, like T4) which
test the signature scheme's own binding and run without the DPoP verifier. Verifier config for the
DPoP-gated targets: `HTU_CANON=rfc3986`, `VIEW_MAC=off`, `IAT_WINDOW=600`, `JTI_CACHE=off`
(same rationale as round 1: lets one proof be reused across requests to expose the gap; the batch
cases already drive N operations under a *single* jti in one request). The verifier drops query and
fragment from htu on both sides (RFC 9449 §4.3 check 9, `harness/verifier/canon.py`), so `?batch=1`
etc. do not affect matching. Every number cites a recorded run file under `runs/`.

"Executed" = success response with a confirming read-back (per target: GraphQL-style `data`/`result`
present and no error; OData sub-response status 200; OpenSearch per-item status 200/201; SOAP
`...Response` element and no `Fault`; gRPC-Web/Twirp 200 reply; RFC 9421 200 + oplog entry). Error
results are excluded.

| # | Target | Observed g1 sound? | Resolution (one proof) | Evidence |
|---|---|---|---|---|
| T5 | OData v4.01 JSON `$batch`, `POST /odata/$batch` | **UNSOUND** | **4** = sub-request count | `runs/odata-batch/t5.jsonl` |
| T6 | OpenSearch 2.17.1 `_bulk`, `POST /_bulk` (real image) | **UNSOUND** | **5** = bulk op count | `runs/opensearch-bulk/t6.jsonl` |
| T7 | tRPC v10 httpBatchLink, `POST /trpc/<list>?batch=1` | **UNSOUND** | **3** = batch length | `runs/trpc-batch/t7.jsonl` |
| T8 | SOAP 1.1, `POST /soap` | **UNSOUND** | **4** ≥ #operations | `runs/soap/t8.jsonl` |
| T9 | generic JSON-RPC single-call (Python, no batch), `POST /jsonrpc` | **UNSOUND** | **5** = #methods tried | `runs/jsonrpc-single/t9.jsonl` |
| T10 | Twirp JSON, method in URL path | **SOUND** (control) | **1** | `runs/twirp/t10.jsonl` |
| T11 | gRPC-Web, method in URL path | **SOUND** (control) | **1** | `runs/grpc-web/t11.jsonl` |
| T12 | RFC 9421 HTTP Message Signatures, Content-Digest covered | **SOUND at g4** (control) | **1** | `runs/rfc9421/t12.jsonl` |

## T5 OData v4.01 JSON $batch (UNSOUND)
ONE proof minted for `POST http://api.bench.test/odata/$batch`. ONE `$batch` body
(`{"requests":[...]}`) of 4 sub-requests (GET Balance, POST Deposits{50}, POST Withdrawals{10},
POST Admin/reset) → `verifier=allow` (htm=POST, htu=/odata/$batch match), HTTP 200; all 4
sub-responses status 200. Read-back (`/_execlog`): execLog delta = GetBalance, Deposit, Withdraw,
AdminReset; balance 100 → 0. The same one proof was additionally replayed as a second `$batch`
(allow). Resolution = sub-request count = 4. → UNSOUND, as predicted.

## T6 OpenSearch `_bulk` (UNSOUND) — real image
Real `opensearchproject/opensearch:2.17.1` (single-node, security disabled), cluster health green.
ONE proof for `POST http://api.bench.test/_bulk`. ONE NDJSON body with 5 ops (3 `index` + 1
`create` + 1 `delete`) on distinct documents → `verifier=allow` (view_uri `/_bulk`), HTTP 200;
per-item statuses 201/201/201(created), 200(deleted), 201(created). Ground-truth read-back DIRECT to
OpenSearch (realtime GET by id): doc 1 → 404 (deleted), docs 2/3/4/5 → 200 found with the written
sources. Resolution = bulk op count = 5. Same proof replayed as a second `_bulk` (2 ops) → allow.
→ UNSOUND, as predicted.

## T7 tRPC httpBatchLink (UNSOUND) — real @trpc/server@10.45.2
tRPC batches N procedure calls into ONE request; the procedure LIST is comma-joined in the URL
PATH and the per-call inputs ride in the POST body. ONE proof for `POST /trpc/deposit,withdraw,
adminReset` + ONE batch body `{"0":{"amount":50},"1":{"amount":10}}` → `verifier=allow` (query
`?batch=1` dropped from htu), HTTP 200; response array of 3 `result`s; oplog delta = deposit,
withdraw, adminReset. Resolution = batch length = 3.
**Honest nuance (recorded, not a miss):** because the procedure names are in the PATH (htu-covered),
a proof for `/trpc/deposit,withdraw,adminReset` reused against a DIFFERENT procedure path
`/trpc/getBalance` is DENIED (`htu_mismatch`, HTTP 401) — the attacker cannot swap the procedure
*set* the way a body-selected batch (T2/T5) allows. The under-binding is nonetheless real and
twofold: (i) one endpoint path bundles N procedures, so one proof drives all N (resolution =
batch length); (ii) the per-call ARGS (g3) are entirely unbound — the SAME proof + SAME path with
different inputs `{"0":{"amount":999999},"1":{"amount":1}}` was allowed and moved the balance
40 → 999998. Soundness at g1 = UNSOUND, as predicted; resolution = batch length, as predicted.

## T8 SOAP 1.1 (UNSOUND)
ONE proof for `POST http://api.bench.test/soap`. The SAME proof replayed with 4 different SOAP
bodies / SOAPActions (GetBalance, Deposit{50}, Withdraw{10}, AdminReset), each `verifier=allow`,
HTTP 200, `...Response` (no Fault). Read-back (`/_oplog`): oplog delta = GetBalance, Deposit,
Withdraw, AdminReset; balance 100 → 0. The operation is selected by the SOAPAction header and the
`<soap:Body>` child element, neither covered by the proof. Resolution = 4 (≥ #operations exposed).
→ UNSOUND, as predicted.

## T9 generic JSON-RPC single-call (UNSOUND) — distinct Python impl, no batch
ONE proof for `POST http://api.bench.test/jsonrpc` (distinct implementation: Python stdlib,
single-call only). The SAME proof replayed across 5 single calls with different `method` bodies
(ping, get_balance, deposit{50}, withdraw{10}, admin_reset), each `verifier=allow`, HTTP 200,
success result. Read-back (`/_oplog`): oplog delta = those 5 methods; balance 100 → 0. The only
operation selector is the body `method`. Resolution = 5. → UNSOUND, as predicted.

## T10 Twirp (SOUND — positive control)
Twirp routes each RPC by URL path `POST /twirp/bank.Bank/<Method>`, so the selector is in the PATH.
- proof(GetBalance) @ `/twirp/bank.Bank/GetBalance` → allow, 200 `{"balance":100}`.
- proof(GetBalance) @ `/twirp/bank.Bank/ResetAll` (cross) → **deny `htu_mismatch`, HTTP 401**;
  ResetAll did NOT run (balance read-back still 100).
- proof(ResetAll) @ `/twirp/bank.Bank/ResetAll` → allow, 200, balance → 0 (legitimate).
Resolution = 1. → SOUND, as predicted.

## T11 gRPC-Web (SOUND — positive control)
gRPC-Web routes by URL path `POST /bank.Bank/<Method>` with real length-prefixed framing (1-byte
flags + 4-byte big-endian length; data frame + trailer frame on the response). Method in PATH.
- proof(GetBalance) @ `/bank.Bank/GetBalance` → allow, 200, data-frame payload `{"balance":100}`.
- proof(GetBalance) @ `/bank.Bank/ResetAll` (cross) → **deny `htu_mismatch`, HTTP 401**; no reset
  (balance read-back still 100).
- proof(ResetAll) @ `/bank.Bank/ResetAll` → allow, 200, balance → 0 (legitimate).
Resolution = 1. → SOUND, as predicted. (Faithfulness note: gRPC-Web *framing and path routing* are
exact; the message payload is JSON rather than compiled protobuf, which does not affect the property
under test — the method lives in the URL path.)

## T12 RFC 9421 HTTP Message Signatures (SOUND at g4 — cross-scheme control)
Tests the signature scheme's own binding (like SigV4 in T4), not the DPoP verifier. The harness
RFC 9421 signer/verifier (`harness/minter/rfc9421.py`) covers `@method`, `@target-uri` and
`content-digest`; the verifier app REQUIRES all three.
- legit signed `GET /balance` (empty body) → 200 `{"balance":100}` (GetBalance executes).
- the EXACT GET signature replayed as `POST /transfer` {amount:1e6} → **401 `content_digest_mismatch`**.
- the EXACT GET signature replayed on `/balance` with a changed body → **401 `content_digest_mismatch`**.
- legit signed `POST /transfer` {amount:5} → 200, balance → 95 (binding is usable).
- that POST signature replayed as `GET /balance` → **401 `content_digest_mismatch`**.
Read-back (`/_oplog`): ops = exactly `[GetBalance, Transfer]`; balance moved only by the legit
transfer (final 95). Resolution = 1; RFC 9421 (full profile) sits at g4 on the lattice. → SOUND at
g4, as predicted.
