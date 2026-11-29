# X5 — Do real gateways rewrite request-body bytes by default? (results)

Pre-registered in `PREREG.md` (frozen before testing). Outcome was open. This file reports what ran.

## Method

For each of the paper's six gateways (Envoy 1.39.6, Traefik 3.7.19, NGINX 1.30.7, Kong OSS 3.9.5,
APISIX 3.21.0, HAProxy 3.2.27), in the **default** and **recommended** profile, fixed JSON request
bodies were POSTed through the gateway to a byte-echo upstream and the bytes the upstream received
were compared, by sha256, to the bytes sent.

- **Reused the paper's own gateway configs.** Each gateway was rendered by the harness renderer
  `harness/gateways/<gw>/render.py` at `placement=origin` (plain reverse proxy, no verifier), so the
  routing and every profile knob — NGINX `proxy_http_version`/`client_max_body_size`, Envoy
  `normalize_path`/`merge_slashes`, HAProxy `normalize-uri`, Kong/APISIX injected nginx directives,
  Traefik entrypoint options — is exactly what the paper deploys. Images are the pinned tags in
  `harness/gateways/README.md`. The gateway routes `/api/` to the upstream `executor`.
- **Echo upstream** (`harness/echo_upstream.py`): a raw-socket HTTP/1.1 server that parses the
  request framing itself (dechunks `Transfer-Encoding: chunked`, else reads `Content-Length` bytes)
  and returns the sha256 + length of the **entity body** plus the framing/encoding headers it saw.
  Not built on `http.server`, so the hashed bytes are exactly what crossed the wire into the process.
- **Harness**: `harness/run_survey.py`. Ports 18700 (echo) / 18701 (gateway, one at a time), docker
  network `x5net`. All containers and the network are torn down at the end.
- **Raw evidence**: `harness/results.json` (every case: sent sha256, received sha256, lengths,
  received `Transfer-Encoding` / `Content-Length` / `Content-Encoding`, and all received headers).
- **Baseline**: every case was first sent straight to the echo (no gateway); all 8 round-tripped
  byte-identical, confirming the rig neither rewrites nor mis-reads the bodies.

### Body cases (bytes sent, sha256)

| case | sent bytes (len) | sent sha256 | what varies |
|---|---|---|---|
| `canonical` | 60 | `b9f44c64101d0c39d9a99fee76eb0da58250f7e37993505627c3f86eb0c43c87` | baseline compact JSON, Content-Length |
| `reordered_keys` | 60 | `380213c664b6a00799a3c78fbf361b28b28d69e1dbb43e937fd6bed0cf521f09` | same object, keys permuted |
| `odd_whitespace` | 80 | `8393b41d4924ca7b95883d7df2f4c2df73f6d5c74ebe07469a3e80ad5a1185e6` | irregular whitespace / tabs / newlines |
| `unicode_escapes` | 53 | `a3008bb4bef4cfe76aca9e16332d38f345bbe9ae95ec1e1ff68b3e10141f9928` | JSON `\uXXXX` escapes incl. surrogate pair |
| `big_numbers` | 111 | `6aca1967145433acbe0bb9f1ccc98ad08d0650da939c3c44b710c0f7e9e32270` | large int / high-precision / exp / tiny decimal |
| `nested` | 63 | `aac1c7862b89e92ddfcdc4a1efda70725788ac0f268b7e8677e594372629c480` | deeply nested objects and arrays |
| `chunked` | 60 | `b9f44c64101d0c39d9a99fee76eb0da58250f7e37993505627c3f86eb0c43c87` | canonical body sent with chunked transfer-encoding |
| `gzip` | 74 | `7b8c34526c67a73c1051bb3b129adafbc09d8b78d7bd88aa43d12dff4ce10373` | canonical body gzipped, `Content-Encoding: gzip` (entity = gzip bytes) |

Note `chunked` carries the same entity as `canonical` (same sha256); it differs only in wire framing.

## Results — entity body identical? (sha256 of received entity vs sent)

"yes" means the upstream's entity-body sha256 equalled the sent sha256 above.

| gateway × profile | `canonical` | `reordered_keys` | `odd_whitespace` | `unicode_escapes` | `big_numbers` | `nested` | `chunked` | `gzip` |
|---|---|---|---|---|---|---|---|---|
| envoy / default | yes | yes | yes | yes | yes | yes | yes | yes |
| envoy / recommended | yes | yes | yes | yes | yes | yes | yes | yes |
| traefik / default | yes | yes | yes | yes | yes | yes | yes | yes |
| traefik / recommended | yes | yes | yes | yes | yes | yes | yes | yes |
| nginx / default | yes | yes | yes | yes | yes | yes | yes | yes |
| nginx / recommended | yes | yes | yes | yes | yes | yes | yes | yes |
| kong / default | yes | yes | yes | yes | yes | yes | yes | yes |
| kong / recommended | yes | yes | yes | yes | yes | yes | yes | yes |
| apisix / default | yes | yes | yes | yes | yes | yes | yes | yes |
| apisix / recommended | yes | yes | yes | yes | yes | yes | yes | yes |
| haproxy / default | yes | yes | yes | yes | yes | yes | yes | yes |
| haproxy / recommended | yes | yes | yes | yes | yes | yes | yes | yes |

**12/12 gateway × profile combinations preserved the entity body byte-for-byte on all 8 cases (96/96).**
No gateway reordered keys, re-indented, re-escaped unicode, reformatted numbers, added a field, or
decompressed the gzip entity. The gzip entity reached the upstream unchanged with `Content-Encoding:
gzip` intact on all six gateways (a gateway could in principle re-compress a request body, but none
of these does by default or in the recommended profile).

## The one thing that changes: transfer-level framing (not the entity)

The `chunked` case is the only place behaviour differs between gateways, and it is a **transfer-level**
change that leaves the entity body identical:

| gateway | `chunked` body → upstream framing | entity bytes identical |
|---|---|---|
| envoy | forwarded as chunked | yes |
| traefik | forwarded as chunked | yes |
| haproxy | forwarded as chunked | yes |
| nginx | re-framed to `Content-Length: 60` | yes |
| kong | re-framed to `Content-Length: 60` | yes |
| apisix | re-framed to `Content-Length: 60` | yes |

NGINX, Kong and APISIX (all nginx-core) buffer the request and present it to the upstream with a
`Content-Length` instead of chunked; Envoy, Traefik and HAProxy forward the chunked framing. In
**every** case the reconstructed entity body is byte-identical to what was sent — the change is in
how the bytes are framed on the wire (`Transfer-Encoding: chunked` vs `Content-Length`), not in the
bytes a body digest would hash.

## Conclusion for the paper

Across all six of the paper's gateways, in both the default and the recommended profile, request
**entity-body bytes are preserved byte-for-byte** for identity `Content-Encoding` — including the
adversarial JSON shapes (reordered keys, odd whitespace, `\uXXXX` escapes, high-precision/large
numbers, deep nesting) and a gzip-encoded body. A body digest **g4 computed over the entity body is
therefore safe to deploy on every gateway × profile measured here.** The matches confirm the X5
prediction. The only cross-gateway difference is **transfer-level**: the nginx-core gateways (NGINX,
Kong, APISIX) convert a client's chunked request to `Content-Length` while Envoy, Traefik and HAProxy
forward chunking — so g4 must hash the **decoded entity body**, never the raw on-wire framing, and
must be defined after transfer decoding (dechunk) but before any content decoding (do not decompress;
gzip is part of the entity and is preserved). No gateway performed an entity-level rewrite by default
or under its recommended profile; such rewrites occur only when a body-transform feature is explicitly
enabled (consistent with X4/X4b). Caveat: this covers HTTP/1.1 cleartext and the identity/gzip
`Content-Encoding`s stated above; a profile that enables request transformation, decompression, or
JSON normalisation is out of scope and would break g4 by construction.
