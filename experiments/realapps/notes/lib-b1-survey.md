# B1 (`#` fragment) across real DPoP resource-server verifiers — library survey

**Date:** 2026-11-28 (W24). **Goal:** show the B1 `#`-fragment differential is not an artifact of our
reference verifier or of one anecdotal library, by replaying the exact same three cases against several
widely used, independently maintained DPoP resource-server verifiers, each pinned to a current release.
Everything ran inside Docker only (containers `w24-lib-*`, mem ≤1g, one at a time, removed after).

## The three cases (identical for every library)

A client mints an **ES256 DPoP proof for `htm=GET`, `htu=https://api.test/r/1`** (no fragment, as a
client naturally does), bound to a **DPoP-bound access token** (`cnf.jkt` = the proof key's thumbprint,
`ath` = hash of the token). The proof is then presented for three request targets:

1. **control same** — request target `/r/1` → expect **accept**.
2. **B1 fragment** — request target `/r/1#/sub` → record accept/reject + reason.
3. **control other** — request target `/r/2#/sub` → expect **reject** (htu mismatch), proving the htu
   check is live and that *only* the fragment is in play.

RFC 9449 §4.3 (point 9) says to compare `htu` "ignoring any query and fragment parts." A verifier that
obeys this strips `#/sub` and **accepts** case 2 (the proof minted for `/r/1`), while a backend that keeps
`#/sub` in the path routes to a different nested operation — the B1 differential. The question this survey
answers: do real verifiers strip the fragment (→ B1 verifier-half reproduced), keep it, or reject it?

## Results

| Library | Version | Ecosystem | How the request URI is obtained | same `/r/1` | B1 `/r/1#/sub` | other `/r/2#/sub` | Reason for the B1 outcome |
|---|---|---|---|---|---|---|---|
| panva **oauth4webapi** | 3.8.9 (jose 5.10.0) | Node/JS | Caller builds a `Request`; verifier reads `request.url` | ACCEPT | **ACCEPT** | REJECT | `normalizeHtu` sets `url.search=''; url.hash=''` before compare — **strips fragment** (RFC-conformant) |
| Nimbus **oauth2-oidc-sdk** | 11.26 | Java | Caller passes `java.net.URI` to `verify(method, httpURI, …)` | ACCEPT | **ACCEPT** | REJECT | Compares htu against the base URI with query+fragment removed — **strips fragment**. Other-path error: "must be https://api.test/r/2" (fragment already dropped) |
| Axis **go-dpop** | v1.1.2 (golang-jwt v5.2.1) | Go | Caller passes `*url.URL` (net/http `r.URL`) to `Parse` | ACCEPT | **ACCEPT** | REJECT | `Parse` sets `httpURL.RawQuery=""; httpURL.Fragment=""` (cites RFC 9449 §4.3 pt 9) before compare — **strips fragment** |
| IdentityPython **idpyoidc** | 5.0.0 | Python | Caller-supplied `http_info["url"]` dict | ACCEPT | **REJECT** | REJECT | Resource path compares `htu != url.split('?')[0]` — strips the **query only**, **keeps the fragment** → htu mismatch (not RFC-§4.3-conformant, but blocks B1) |
| **Spring Security** (resource server) | 6.5.1 | Java | Caller-supplied `resourceUri`; verifier does **not** strip | ACCEPT | **REJECT** | REJECT | `htu` validator is exact `targetUri::equals`; `DPoPProofContext.Builder.build()` **throws** if the URI has a query/fragment ("targetUri cannot contain query or fragment parts") → caller must pre-strip |

All five accept the same-path control and reject the other-path control, so the htu check is live in every
case and only the fragment distinguishes them.

## Discussion — three distinct behaviours

**(a) Verifiers that strip the fragment themselves → B1 verifier-half reproduced (3/5).**
oauth4webapi, Nimbus SDK, and go-dpop each normalise the *request* URI by deleting query **and** fragment
before the `htu` string compare, exactly as RFC 9449 §4.3 point 9 instructs. Consequently a proof minted
for `/r/1` is **accepted** on a request whose raw target is `/r/1#/sub`. These are three independent
implementations across three ecosystems (Node, Java, Go) — the acceptance is a property of
**RFC-9449-conformant DPoP verification**, not of our reference verifier. go-dpop even cites the RFC
clause in a comment at the stripping line. The verifier never sees `#/sub`; whether the request is
dangerous is then decided entirely by the backend's path handling (the uvicorn/Go-net-http/FrankenPHP
"keeps `#/sub` in the path" measurement in §6) — which is the whole point of B1: the proof check and the
routing disagree about what the request target is.

**(b) A verifier that keeps the fragment → rejects B1, but is non-conformant (idpyoidc).**
idpyoidc's resource path (`userinfo_post_parse_request`) compares `htu` against `url.split('?')[0]`: it
removes the query but **not** the fragment. So `/r/1#/sub` fails the htu match and is rejected. This
happens to block B1, but it is *not* RFC-§4.3 conformant (the RFC says ignore the fragment too), and it
only "protects" because the caller handed it a URL that still contained the `#` — i.e. it depends on the
fragment surviving into `http_info["url"]`. (idpyoidc also computes `ath` as a hex SHA-256 digest rather
than base64url — another spec deviation; we matched it so the proof verified.)

**(c) A verifier that refuses a `#` outright → pushes the decision to the caller (Spring Security).**
Spring Security 6.5's DPoP verifier does an **exact** `htu.equals(targetUri)` and performs no stripping;
instead `DPoPProofContext.Builder.build()` throws `IllegalArgumentException` if `targetUri` contains a
query or fragment, and `DPoPAuthenticationToken`'s contract states `resourceUri` must be supplied
"without query and fragment parts." So Spring **forces the caller** (the DPoP authentication converter
that reads the `HttpServletRequest`) to strip the fragment before verification. Spring's own exposure to
B1 therefore reduces to: *does that converter / the servlet container strip `#/sub` when reconstructing
the request URI?* If it strips to `/r/1`, Spring accepts the `/r/1` proof (B1 realised one layer up); if
the `#` survives into `resourceUri`, Spring hard-errors. Either way the fragment-handling decision has
simply moved from the verifier to the framework's request plumbing — the same disagreement B1 exploits.

### Takeaway for the paper
Across five independent, current libraries the `htu` fragment is handled three different ways
(RFC-conformant strip, query-only strip, hard reject), and the **RFC-conformant behaviour is the one that
accepts the B1 proof** — reproduced on three separate stacks (Node, Java/Nimbus, Go), not just our
reference verifier or one anecdotal library (oauth4webapi). The libraries that "reject" B1 do so either by
violating RFC §4.3 (idpyoidc) or by delegating the strip to the caller (Spring), neither of which closes
the proof-vs-execution gap — it just relocates where the fragment is (mis)handled.

## Per-library method notes / what was and wasn't possible

- **oauth4webapi 3.8.9** (pre-existing, `libcheck/b1_oauth4webapi.mjs`): run end-to-end through
  `validateJwtAccessToken(as, request, aud)` with a real ES256 DPoP-bound AT; JWKS fetch intercepted
  offline. See `notes/lib-b1.md`.
- **Nimbus SDK 11.26** (`libcheck/nimbus/`): drove `DPoPProtectedResourceRequestVerifier.verify(...)`
  directly with a Nimbus-minted ES256 proof, DPoP-bound access token, and `JWKThumbprintConfirmation`.
  This is the engine a hand-rolled Java RS typically uses. URI is a caller-supplied `java.net.URI`.
- **go-dpop v1.1.2** (`libcheck/go-dpop/`): minted with `dpop.Create`, verified with `dpop.Parse` (htu/htm)
  + `Proof.Validate` (ath + `cnf.jkt` binding). URI is a caller-supplied `*url.URL`.
- **idpyoidc 5.0.0** (`libcheck/idpyoidc/`): drove `server.oauth2.add_on.dpop.userinfo_post_parse_request`
  (the function documented "for DPoP-protected resources"), proof minted with cryptojwt. URI is the
  caller-supplied `http_info["url"]`.
- **Spring Security 6.5.1** (`libcheck/spring-security/`): drove `DPoPAuthenticationProvider.authenticate`
  with a `DPoPAuthenticationToken` (access token resolved by a stub `AuthenticationManager` returning a
  `Jwt` carrying `cnf.jkt`; we test DPoP/htu validation, not AT signature). Source of the guard:
  `spring-security-oauth2-jose` `DPoPProofContext` and `DPoPProofJwtDecoderFactory`.
- **Authlib (Python) — NOT APPLICABLE.** Authlib 1.9.10 has **no** DPoP/RFC-9449 resource-server
  verifier (no `authlib.oauth2.rfc9449`; only RFC 6750 Bearer and RFC 7523 JWT-bearer token validators).
  Verified by import/introspection in-container. We used the maintained **idpyoidc** instead for Python.
- **PyPI `dpop` — NOT APPLICABLE.** The package named `dpop` on PyPI (0.0.2) is an unrelated GIF
  generator, not a DPoP implementation.
- **Keycloak 26.x — SKIPPED (with reason).** Keycloak only exposes DPoP validation behind an HTTP
  endpoint (e.g. userinfo), reached through its Undertow/RESTEasy stack. Testing it would be an
  HTTP-endpoint test whose `htu` outcome is dominated by how **Undertow parses the request line** (a `#`
  in the raw target is handled by the server framework, not by Keycloak's DPoP code), i.e. it measures
  the *backend half* already covered in §6 rather than a verifier library's fragment handling. Standing up
  a realm + DPoP-bound token + raw-socket userinfo request adds setup without isolating the verifier
  behaviour this survey targets, so it was skipped. (Keycloak's `DPoP` util computes `htu` from the
  server-parsed request URI, so it falls in the same class as the server-side measurements.)

## Reproduce
- `w24-lib-nimbus` — `maven:3.10.0-eclipse-temurin-21`, `mvn package` then `java -jar target/nimbus-b1.jar`.
- `w24-lib-idpyoidc` — `python:3.12-slim`, `pip install idpyoidc==5.0.0`, `python3 -I b1_idpyoidc.py`.
- `w24-lib-godpop` — `golang:1.22`, `go get github.com/AxisCommunications/go-dpop@v1.1.2`, `go run`.
- `w24-lib-spring` — `maven:3.10.0-eclipse-temurin-21`, `mvn package` then `java -jar target/spring-b1.jar`.
Transcripts: `runs/libcheck/{oauth4webapi,nimbus,go-dpop,idpyoidc,spring-security}_b1.txt`.
