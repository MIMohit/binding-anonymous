# X5 — Do real gateways rewrite request-body bytes by default? (pre-registered survey)

**Frozen before running. Outcome open.**

Question: X4/X4b show g4 breaks when an intermediary changes body bytes. How common is that in
practice? For each gateway in the harness (Envoy, Traefik, NGINX, Kong OSS, APISIX, HAProxy) plus
any additional widely used proxy runnable in Docker, send fixed JSON bodies (with unusual but
valid encodings: key order, whitespace, unicode escapes, large numbers, nested objects, chunked
vs content-length, gzip Content-Encoding) through (a) the **default** profile and (b) the
**recommended** profile used in the paper, and record whether the bytes reaching the upstream
differ from the bytes sent (byte-for-byte hash comparison at an echo upstream).

Prediction (stated, may be wrong): default and recommended profiles of all six gateways forward
body bytes unchanged for identity Content-Encoding; changes occur only when a body-transform
feature is explicitly enabled, or for transfer-level changes (chunked -> content-length) that do
not alter the entity body. If any gateway rewrites body bytes by default, report it.

Output: a table gateway x profile x encoding case -> bytes identical? (with hashes), so the paper
can state precisely when a body digest is safe to deploy. Ports 18700-18799; echo upstream only.
