# W22 — B1 (# fragment) against a real DPoP verifier library

**Date:** 2026-11-28. **Library:** panva **`oauth4webapi` 3.8.9** (the de-facto resource-server
DPoP/JWT-access-token validator for Node; `jose` 5.10.0 for minting). Script
`libcheck/b1_oauth4webapi.mjs`, fully offline (the AS JWKS fetch is intercepted with
`oauth.customFetch`). Transcript `runs/libcheck/oauth4webapi_b1.txt`.

## Question
Is the B1 `#`-fragment differential an artifact of our reference verifier, or inherent to conformant
DPoP verification? B1: a proof minted for `GET /r/1` (htu has no fragment) is presented with a request
whose raw target is `/r/1#/sub`; the verifier strips the fragment (RFC 9449 §4.3: compare htu
"ignoring any query and fragment parts") and accepts, while a backend that keeps `#` in the path
routes to `/r/1/sub` (a different operation).

## What the real library does
`oauth4webapi` compares `normalizeHtu(proof.htu) !== normalizeHtu(request.url)`, and
`normalizeHtu(htu){ const url=new URL(htu); url.search=''; url.hash=''; return url.href }` — it
deletes the fragment (and query) before comparing (build/index.js ~L2226, L2264). Run end to end
through `validateJwtAccessToken(as, request, aud)` with a real ES256 DPoP-bound access token and proof:

| trial | proof htu | request target | result |
|-------|-----------|----------------|--------|
| B1 fragment | `/r/1` | `/r/1#/sub` | **ACCEPTED** (sub=alice) |
| control, same path | `/r/1` | `/r/1` | ACCEPTED |
| control, other path | `/r/1` | `/r/2#/sub` | REJECTED (`DPoP Proof htu mismatch`) |

The other-path control rejecting proves the htu check is live and that **only** the fragment/query is
ignored — so the `/r/1#/sub` acceptance is exactly the fragment-stripping behaviour, not a broken
check. The differential is therefore a property of RFC-9449-conformant DPoP verification, reproduced
on a real, widely-deployed library, not an artifact of our reference verifier. The remaining half of
B1 (the backend keeping `#` in the path) is the uvicorn/Go/FrankenPHP behaviour measured in §6.
