# X2 — Report: predicted vs observed (selector-coverage criterion generalisation)

Does the selector-coverage criterion H1 (`PREDICTIONS.md`, frozen frozen before testing) predict binding
soundness on targets it was NOT built from? Four targets tested behind the reference DPoP verifier
(`harness/verifier`, image `bh-verifier:latest`); SigV4 (T4) tests its own scheme. Every cell cites
a run file under `runs/`. No number is hand-written.

## Confusion matrix (predicted vs observed g1 soundness)

Predicted = from the frozen H1 criterion; Observed = measured.

|                      | Observed SOUND | Observed UNSOUND |
|----------------------|----------------|------------------|
| **Predicted SOUND**  | T3, T4         | —                |
| **Predicted UNSOUND**| —              | T1, T2           |

4/4 correct. **0 misses. H1 not falsified on any target.**

## Per-target table

| # | Target | Predicted sound | Observed sound | Predicted resolution | Observed resolution | Match? |
|---|---|---|---|---|---|---|
| T1 | graphql-yoga `POST /graphql` | UNSOUND | UNSOUND | >= #root fields | 6 (3 query + 3 mutation) | yes |
| T2 | JSON-RPC 2.0 batch `POST /rpc` | UNSOUND | UNSOUND | = batch length | 5 (batch length) | yes |
| T3 | Envoy grpc_json_transcoder -> gRPC | SOUND (control) | SOUND | 1 | 1 (cross-path denied, htu_mismatch) | yes |
| T4 | MinIO / SigV4 | SOUND at g4 (control) | SOUND at g4 | 1 | 1 (PUT/DELETE/path replay -> 403) | yes |

## Interpretation
- **T1, T2 (single endpoint, body selects op):** sigma reads request-body fields (GraphQL document;
  JSON-RPC method array) outside method+path. DPoP covers only (htm, htu). One proof -> N operations.
  Exactly the under-binding H1 predicts for single/layered endpoints. The two controls rule out the
  trivial explanation that the verifier is simply permissive:
- **T3 (positive control):** here sigma reads the URL *path* (`auto_mapping` puts the gRPC method in
  the path). htu covers the path, so proof(A)@B is denied (`htu_mismatch`); the same verifier that
  allowed every GraphQL/JSON-RPC body refuses a cross-path gRPC replay. Soundness tracks *where the
  selector reads*, not the verifier.
- **T4 (cross-scheme control):** SigV4 binds method + path + payload hash, so it is sound at g4
  (bytes) -- a captured GET cannot become a PUT/DELETE or move objects. Confirms the lattice placement.

No misses to explain. No unmodelled transformation was needed.

## Caveats / scope
- `JTI_CACHE=off` (T1-T3) so one proof can be reused across separate requests to expose the gap.
  The jti replay cache is orthogonal and does not close it: T1's mutation multi-field body and T2's
  5-call batch each drive N operations under a *single* jti in one request (see run files).
- T4 isolates SigV4's own binding; it does not involve the DPoP verifier (noted distinction).
- Oracle: an operation counts as executed only on a success + confirming read-back; JSON-RPC/GraphQL
  error results and `isError` are excluded (matches the existing study's rule).

## Reproduce

Prereqs: Docker; images `bh-verifier:latest`, `nginx:1.30.7-alpine`, `node:22-alpine`,
`envoyproxy/envoy:v1.39.6`, `cgr.dev/chainguard/minio:latest`; matching keypair in `harness/keys`
(`as_priv.jwk`, `as_pub.jwk`, `client_alice.jwk`); Python venv `/tmp/harnessvenv/bin/python`
(cryptography, requests). Run all commands from the repo root `binding/`. Env for drivers:

```
export HARNESS=$PWD/harness
export SCRIPTS=$PWD/experiments/realapps/scripts
export BH_KEYS_DIR=$PWD/harness/keys
PY=/tmp/harnessvenv/bin/python
```

### T1 -- graphql-yoga (ports 19020 gw / 19021 app)
```
cd experiments/x2-generalisation/apps/graphql-yoga && docker compose build && docker compose up -d && cd -
VLOG=$PWD/experiments/x2-generalisation/apps/graphql-yoga/logs/verifier.jsonl \
OUT=$PWD/experiments/x2-generalisation/runs/graphql-yoga/t1.jsonl GW_PORT=19020 APP_PORT=19021 \
  $PY experiments/x2-generalisation/apps/graphql-yoga/driver.py
```

### T2 -- JSON-RPC batch (ports 19010 gw / 19011 app)
```
cd experiments/x2-generalisation/apps/jsonrpc-batch && docker compose up -d && cd -
VLOG=$PWD/experiments/x2-generalisation/apps/jsonrpc-batch/logs/verifier.jsonl \
OUT=$PWD/experiments/x2-generalisation/runs/jsonrpc-batch/t2.jsonl GW_PORT=19010 APP_PORT=19011 \
  $PY experiments/x2-generalisation/apps/jsonrpc-batch/driver.py
```

### T3 -- Envoy gRPC transcoding (port 19030)
```
# one-off: generate the proto descriptor Envoy loads
docker run --rm -v "$PWD/experiments/x2-generalisation/apps/envoy-grpc/proto":/proto -w /proto \
  python:3.12-slim sh -c "pip install -q grpcio-tools==1.68.1; \
  python -m grpc_tools.protoc -I. --include_imports --descriptor_set_out=bank.pb bank.proto"
cd experiments/x2-generalisation/apps/envoy-grpc && docker compose build && docker compose up -d && cd -
VLOG=$PWD/experiments/x2-generalisation/apps/envoy-grpc/logs/verifier.jsonl \
OUT=$PWD/experiments/x2-generalisation/runs/envoy-grpc/t3.jsonl GW_PORT=19030 \
  $PY experiments/x2-generalisation/apps/envoy-grpc/driver.py
```

### T4 -- MinIO / SigV4 (port 19040; no DPoP verifier)
```
cd experiments/x2-generalisation/apps/minio-sigv4 && docker compose up -d && cd -
OUT=$PWD/experiments/x2-generalisation/runs/minio-sigv4/t4.jsonl MINIO_PORT=19040 \
  $PY -I experiments/x2-generalisation/apps/minio-sigv4/driver.py
```

### Teardown
```
for d in graphql-yoga jsonrpc-batch envoy-grpc minio-sigv4; do \
  (cd experiments/x2-generalisation/apps/$d && docker compose down -v); done
```

---

# X2 — Report: predicted vs observed (ROUND 2)

Does the SAME selector-coverage criterion H1 (`PREDICTIONS.md` round-2 table T5–T12, frozen at
(pre-registered) BEFORE any of these targets was built or run) predict binding soundness on eight more
targets it was NOT built from? Six are DPoP-gated behind the reference verifier
(`bh-verifier:latest`, `/authz/orig`); two are controls — Twirp/gRPC-Web put the method in the URL
path, and RFC 9421 is a cross-scheme control that binds the body (like SigV4/T4). Every cell cites a
run file under `runs/`. No number is hand-written.

## Confusion matrix (predicted vs observed g1 soundness)

|                      | Observed SOUND | Observed UNSOUND |
|----------------------|----------------|------------------|
| **Predicted SOUND**  | T10, T11, T12  | —                |
| **Predicted UNSOUND**| —              | T5, T6, T7, T8, T9 |

8/8 correct. **0 misses. H1 not falsified on any round-2 target.**
(Combined with round 1: 12/12 correct across the full blind set T1–T12.)

## Per-target table

| # | Target | Predicted sound | Observed sound | Predicted resolution | Observed resolution | Match? |
|---|---|---|---|---|---|---|
| T5 | OData v4.01 `$batch` | UNSOUND | UNSOUND | = sub-request count | 4 (sub-request count) | yes |
| T6 | OpenSearch `_bulk` (real image) | UNSOUND | UNSOUND | = bulk op count | 5 (bulk op count) | yes |
| T7 | tRPC v10 httpBatchLink | UNSOUND | UNSOUND | = batch length | 3 (batch length) | yes* |
| T8 | SOAP 1.1 | UNSOUND | UNSOUND | >= #operations | 4 | yes |
| T9 | generic JSON-RPC single-call (Python) | UNSOUND | UNSOUND | >= #methods | 5 | yes |
| T10 | Twirp (method in path) | SOUND (control) | SOUND | 1 | 1 (cross denied, htu_mismatch) | yes |
| T11 | gRPC-Web (method in path) | SOUND (control) | SOUND | 1 | 1 (cross denied, htu_mismatch) | yes |
| T12 | RFC 9421, content-digest covered | SOUND at g4 (control) | SOUND at g4 | 1 | 1 (method/body/path replay → 401) | yes |

\* T7 matches on both soundness (UNSOUND) and resolution (batch length); see the honest nuance below.

## Interpretation
- **T5, T6, T8, T9 (single/layered endpoint, body selects op):** σ reads request-body fields (OData
  sub-request array; NDJSON bulk ops; SOAPAction/Body element; JSON-RPC `method`) outside method+path.
  DPoP covers only (htm, htu). One proof → N operations, exactly the under-binding H1 predicts. T6 is
  the real OpenSearch image, so this is not an artefact of a mock: OpenSearch itself executed the 5
  bulk ops under one DPoP proof (direct read-back confirms doc 1 deleted, docs 2–5 written).
- **T7 (tRPC batch — real @trpc/server):** UNSOUND at g1 and resolution = batch length (3), as
  predicted. Honest nuance, reported not hidden: tRPC places the procedure NAMES in the URL path, so
  a proof for `/trpc/a,b,c` cannot be replayed against a *different* procedure set (`htu_mismatch`),
  unlike the fully body-selected batches. The under-binding is still real — one endpoint path bundles
  N procedures (one proof drives all N), and the per-call ARGS (g3) are unbound (same proof + same
  path, inputs `{amount:999999}` → balance 40 → 999998, allowed). This is an unmodelled *strengthening*
  of the binding at the set level, not a soundness flip; the criterion's g1 prediction (UNSOUND) holds.
- **T10, T11 (positive controls):** here σ reads the URL *path* (Twirp `/twirp/svc/Method`, gRPC-Web
  `/svc/Method`). htu covers the path, so proof(A)@B is denied (`htu_mismatch`, 401); the same verifier
  that allowed every body-selected batch refuses a cross-path replay. Soundness tracks *where the
  selector reads*, not verifier permissiveness.
- **T12 (cross-scheme control):** RFC 9421 with the full profile binds method + target-uri +
  content-digest, so it is sound at g4 (bytes): a GET-read signature cannot be replayed as a POST
  transfer, nor with a tampered body, nor as a different path — every replay → 401
  `content_digest_mismatch`. Confirms the lattice placement alongside SigV4 (T4).

## Misses
None. No predicted-sound target tested unsound and no predicted-unsound target tested sound. The only
nuance requiring explanation is T7's path-level set-binding (above), which strengthens rather than
breaks the binding and does not change the g1 soundness verdict.

## Caveats / scope
- `JTI_CACHE=off` (same as round 1) so one proof can be reused across separate requests to expose the
  gap; the jti replay cache is orthogonal and does not close it — T5/T6/T7's multi-op bodies each drive
  N operations under a *single* jti in one request (see run files).
- T12 isolates RFC 9421's own binding; it does not involve the DPoP verifier (noted distinction, like
  T4). It runs as a local process because the signer/verifier is our own trusted harness code.
- Faithfulness notes: T6 and T7 use the real OpenSearch and real @trpc/server images. The gRPC-Web
  (T11) server implements exact gRPC-Web framing and path routing but carries a JSON payload rather
  than compiled protobuf; T5's OData and T8's SOAP are minimal but contract-faithful fixtures
  (OData v4.01 JSON batch envelope; SOAP 1.1 envelope + SOAPAction/body dispatch). The property under
  test — where the operation selector is read — is unaffected by payload encoding.
- Oracle unchanged: an operation counts as executed only on success + confirming read-back; error
  results / faults are excluded.

## Reproduce (round 2)

Prereqs: Docker; images `bh-verifier:latest`, `nginx:1.30.7-alpine`, `node:22-alpine`,
`python:3.12-slim`, `opensearchproject/opensearch:2.17.1`; keypair in `harness/keys`; Python venv
`/tmp/harnessvenv/bin/python` (cryptography, requests). Run all commands from `binding/`. Env:

```
export HARNESS=$PWD/harness
export SCRIPTS=$PWD/experiments/realapps/scripts
export BH_KEYS_DIR=$PWD/harness/keys
PY=/tmp/harnessvenv/bin/python
X2=experiments/x2-generalisation
```

### T5 — OData $batch (gw 19100 / app 19101)
```
(cd $X2/apps/odata-batch && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/odata-batch/logs/verifier.jsonl OUT=$PWD/$X2/runs/odata-batch/t5.jsonl \
  GW_PORT=19100 APP_PORT=19101 $PY $X2/apps/odata-batch/driver.py
```

### T6 — OpenSearch _bulk (gw 19110 / app 19111); wait for cluster green before the driver
```
(cd $X2/apps/opensearch-bulk && mkdir -p logs && docker compose up -d)
until curl -s http://127.0.0.1:19111/_cluster/health | grep -q '"status":"green"'; do sleep 3; done
VLOG=$PWD/$X2/apps/opensearch-bulk/logs/verifier.jsonl OUT=$PWD/$X2/runs/opensearch-bulk/t6.jsonl \
  GW_PORT=19110 APP_PORT=19111 $PY $X2/apps/opensearch-bulk/driver.py
```

### T7 — tRPC batch (gw 19170 / app 19171)
```
(cd $X2/apps/trpc-batch && mkdir -p logs && docker compose build && docker compose up -d)
VLOG=$PWD/$X2/apps/trpc-batch/logs/verifier.jsonl OUT=$PWD/$X2/runs/trpc-batch/t7.jsonl \
  GW_PORT=19170 APP_PORT=19171 $PY $X2/apps/trpc-batch/driver.py
```

### T8 — SOAP 1.1 (gw 19160 / app 19161)
```
(cd $X2/apps/soap && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/soap/logs/verifier.jsonl OUT=$PWD/$X2/runs/soap/t8.jsonl \
  GW_PORT=19160 APP_PORT=19161 $PY $X2/apps/soap/driver.py
```

### T9 — generic JSON-RPC single-call (gw 19120 / app 19121)
```
(cd $X2/apps/jsonrpc-single && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/jsonrpc-single/logs/verifier.jsonl OUT=$PWD/$X2/runs/jsonrpc-single/t9.jsonl \
  GW_PORT=19120 APP_PORT=19121 $PY $X2/apps/jsonrpc-single/driver.py
```

### T10 — Twirp (gw 19130 / app 19131)
```
(cd $X2/apps/twirp && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/twirp/logs/verifier.jsonl OUT=$PWD/$X2/runs/twirp/t10.jsonl \
  GW_PORT=19130 APP_PORT=19131 $PY $X2/apps/twirp/driver.py
```

### T11 — gRPC-Web (gw 19140 / app 19141)
```
(cd $X2/apps/grpc-web && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/grpc-web/logs/verifier.jsonl OUT=$PWD/$X2/runs/grpc-web/t11.jsonl \
  GW_PORT=19140 APP_PORT=19141 $PY $X2/apps/grpc-web/driver.py
```

### T12 — RFC 9421 (local app on port 19150; no DPoP verifier)
```
HARNESS=$PWD/harness BH_KEYS_DIR=$PWD/harness/keys ORIGIN=http://127.0.0.1:19150 PORT=19150 \
  $PY -I $X2/apps/rfc9421/server.py &   # starts the signature-protected app
OUT=$PWD/$X2/runs/rfc9421/t12.jsonl APP_PORT=19150 $PY -I $X2/apps/rfc9421/driver.py
kill %1   # stop the app
```

### Teardown
```
for d in odata-batch opensearch-bulk trpc-batch soap jsonrpc-single twirp grpc-web; do \
  (cd $X2/apps/$d && docker compose down -v); done
```

---

# Round 3 (adversarial) — predicted vs. observed

Predictions frozen in `PREDICTIONS.md` "Extension (round 3) — ADVERSARIAL set" (committed
`(pre-registered)`), designed to **stress or falsify** the selector-coverage criterion. Eight targets
built and run behind the reference verifier; full per-target evidence in `OBSERVED.md`.

| # | Target | σ reads the op in | Predicted | Observed | Resolution | Match |
|---|---|---|---|---|---|---|
| T13 | GraphQL persisted query, hash in query | query param | UNSOUND | **UNSOUND** | 4 persisted ops | ✅ |
| T14 | GraphQL persisted query, hash in path | URL path | SOUND | **SOUND** | 1 (cross `htu_mismatch`) | ✅ |
| T15 | OData v4 bound action `/Products(1)/Rate` | path (op) + body (args) | SOUND@g1 / UNSOUND@g3 | **SOUND@g1, UNSOUND@g3** | op 1 / args ≥3 | ✅ |
| T16 | SCIM 2.0 `/Bulk` | body `Operations[]` | UNSOUND | **UNSOUND** | 4 = bulk count | ✅ |
| T17 | FHIR transaction Bundle | body `entry[]` | UNSOUND | **UNSOUND** | 4 = entry count | ✅ |
| T19 | WebSocket JSON-RPC | per-message frames | UNSOUND | **UNSOUND** | 5 ops / 1 upgrade proof | ✅ |
| T20 | JSON-RPC strict allowlist (A2-breaker) | body `method` (allowlisted) | UNSOUND (bounded) | **UNSOUND, bounded** | 2 allowlisted state-changers | ✅ |
| T21 | Content-negotiation dispatch | request header | UNSOUND | **UNSOUND** | 3 = #media types | ✅ |

**8/8 correct. No misses.** The adversarial set did not falsify H1. The three sharp/boundary
tests behaved exactly as the criterion requires:

- **T13/T14 (the sharp pair):** same persisted-query technology, opposite selector *placement*.
  Hash in the query → one proof drives 4 ops (query dropped by htu); hash in the path → cross-op
  replay is denied `htu_mismatch`, resolution 1. Placement is precisely what the criterion keys on.
- **T15 (granularity nuance):** the *same deployment* is sound at endpoint granularity (operation
  fixed by path; cross-action and cross-entity replays denied) and unsound at argument granularity
  (rating value in the uncovered body; 1/5/-999 all applied under one proof). Both reported.
- **T20 (A2-breaker):** the criterion must predict its own *boundary*. Unknown methods (`admin_reset`,
  `drop_table`, `evil_delete`) break assumption A2 and are rejected with JSON-RPC -32601; only the
  allowlisted state-changers execute, so resolution = 2 (bounded), not infinite — the Gitea-style
  boundary, confirmed rather than a failure.
- **T19:** verifier log for the whole socket session = exactly one `allow` (the GET upgrade) and
  zero per-message checks; a no-proof upgrade is denied 401. One proof authorises the session.

## Reproduce (round 3)

Prereqs as rounds 1–2: Docker images `bh-verifier:latest`, `nginx:1.30.7-alpine`, `python:3.12-slim`;
keypair in `harness/keys`; Python venv `/tmp/harnessvenv/bin/python`. Run all from `binding/`.

```
export HARNESS=$PWD/harness
export SCRIPTS=$PWD/experiments/realapps/scripts
PY=/tmp/harnessvenv/bin/python
X2=experiments/x2-generalisation

# T14 GraphQL persisted query, hash in PATH (gw 19200 / app 19201)  -> SOUND
(cd $X2/apps/graphql-persisted-path && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/graphql-persisted-path/logs/verifier.jsonl OUT=$PWD/$X2/runs/graphql-persisted-path/t14.jsonl \
  $PY $X2/apps/graphql-persisted-path/driver.py

# T13 GraphQL persisted query, hash in QUERY (gw 19210 / app 19211)  -> UNSOUND
(cd $X2/apps/graphql-persisted-query && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/graphql-persisted-query/logs/verifier.jsonl OUT=$PWD/$X2/runs/graphql-persisted-query/t13.jsonl \
  $PY $X2/apps/graphql-persisted-query/driver.py

# T20 JSON-RPC strict allowlist (gw 19220 / app 19221)  -> UNSOUND, bounded=2
(cd $X2/apps/jsonrpc-allowlist && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/jsonrpc-allowlist/logs/verifier.jsonl OUT=$PWD/$X2/runs/jsonrpc-allowlist/t20.jsonl \
  $PY $X2/apps/jsonrpc-allowlist/driver.py

# T15 OData bound action (gw 19230 / app 19231)  -> SOUND@g1, UNSOUND@g3
(cd $X2/apps/odata-bound-action && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/odata-bound-action/logs/verifier.jsonl OUT=$PWD/$X2/runs/odata-bound-action/t15.jsonl \
  $PY $X2/apps/odata-bound-action/driver.py

# T16 SCIM /Bulk (gw 19240 / app 19241)  -> UNSOUND=4
(cd $X2/apps/scim-bulk && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/scim-bulk/logs/verifier.jsonl OUT=$PWD/$X2/runs/scim-bulk/t16.jsonl \
  $PY $X2/apps/scim-bulk/driver.py

# T17 FHIR Bundle (gw 19250 / app 19251)  -> UNSOUND=4
(cd $X2/apps/fhir-bundle && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/fhir-bundle/logs/verifier.jsonl OUT=$PWD/$X2/runs/fhir-bundle/t17.jsonl \
  $PY $X2/apps/fhir-bundle/driver.py

# T21 Content-negotiation (gw 19260 / app 19261)  -> UNSOUND=3
(cd $X2/apps/content-negotiation && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/content-negotiation/logs/verifier.jsonl OUT=$PWD/$X2/runs/content-negotiation/t21.jsonl \
  $PY $X2/apps/content-negotiation/driver.py

# T19 WebSocket JSON-RPC (gw 19270 / app 19271)  -> UNSOUND=5
(cd $X2/apps/ws-jsonrpc && mkdir -p logs && docker compose up -d)
VLOG=$PWD/$X2/apps/ws-jsonrpc/logs/verifier.jsonl OUT=$PWD/$X2/runs/ws-jsonrpc/t19.jsonl \
  $PY $X2/apps/ws-jsonrpc/driver.py

# Teardown (round 3)
for d in graphql-persisted-path graphql-persisted-query jsonrpc-allowlist odata-bound-action \
         scim-bulk fhir-bundle content-negotiation ws-jsonrpc; do \
  (cd $X2/apps/$d && docker compose down -v); done
```

All eight targets in TARGETS (T13–T17, T19–T21) were built and run; none could not be built.
(T18 is not in the pre-registered round-3 set.)
