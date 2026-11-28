# MCP official DPoP work (SEP-1932, ext-auth, TS SDK #2630, conformance): research notes

Collected 2026-11-28 with `gh api` against GitHub. Every quote below is verbatim from the linked source. Working copies of the fetched files are in /tmp/mcpres (not part of the repo).

## Bottom line

**(a) Does the official DPoP profile or SDK bind the operation?** No.
- The SEP-1932 text (PR head `2489116e`) and the experimental ext-auth profile (ext-auth#38 head `eaef4110`) both say they use plain RFC 9449 "without introducing MCP-specific claims, request body digests, or additional proof material".
- The TS SDK gate (typescript-sdk#2630, head `gbshankar/typescript-sdk@feat/dpop-server-validation`, SHA `ccd9f58366442433d4c04d59f91f7fedb3e6dc5b`) checks `typ`, `alg`, `jwk`, signature, `jti` presence, `htm`, `htu`, `iat` (symmetric ±300 s), `ath`, an optional nonce and `cnf.jkt`.
- It never reads the body, and it never reads `Mcp-Method` or `Mcp-Name`. `jti` replay is **not** tracked (there is a TODO). A hook for it exists only in an unmerged follow-up PR (tkhq → gbshankar#2).
- The SDK does cross-check `Mcp-Method`/`Mcp-Name` against the body (SEP-2243), but in a separate layer (`createMcpHandler`). Those headers are not covered by the proof, so an attacker sets header and body to agree.
- The conformance scenario `auth/dpop-server-validation` has no check that replays a proof with a different body or tool.

**(b) Has the body/tool-binding gap already been raised publicly?** Yes, extensively. This is the biggest novelty risk for the paper.
- **The SEP author found it first.** The original SEP-1932 draft (Pieter Kasselman, 2025-12-05) was built around this exact gap. It required a `content_digest` claim because "an attacker who obtains a proof (and valid token) during the proof validity window could replay it with a different JSON-RPC payload, gaining unauthorized access to operations the original client never invoked."
- **Reviewers pushed back.** Brian Campbell (`bc-pi`, an RFC 9449 co-author) and Den Delimarsky (`localden`, the sponsoring maintainer, CHANGES_REQUESTED) argued the digest was not worth the cost. The digest was dropped 2026-01-08 ("Decision was to stick with 'vanilla' DPoP").
- **Raised again on ext-auth#38 (Oct–Nov 2026)** by `max-stytch`, `figitaki`, `nbarbettini` and PieterKas. The proposed (not yet committed) Security Considerations text says: "A DPoP proof binds to the HTTP method (`htm`) and target URI (`htu`), but not to the request body ... potentially with a different JSON-RPC request body."
- **Other public comments:** `PederHP` (2026-03-14) and `nickcoai` (2026-06-05) on PR #1932, and `figitaki` on typescript-sdk#2630.
- **Not found anywhere:** any proposal to bind the proof to the `Mcp-Method`/`Mcp-Name` headers. Also no experiment on a real server showing the cross-tool replay.
- **What may still be new in the paper:** the empirical demonstration on real servers, the general "single-endpoint / layered API" framing beyond MCP, the measured defences, and the observation that SEP-2243 headers exist but are not under the proof. The paper can no longer claim the MCP gap itself is unknown; it should cite these threads.

**(c) Disclosure channel.**
- Private GitHub Security Advisory on the affected repository (modelcontextprotocol/typescript-sdk, modelcontextprotocol/modelcontextprotocol, or ext-auth). Not public issues or PRs.
- A spec-level defect goes through SDK maintainers to the spec maintainers.
- Caveat: the gap is a documented, deliberate design trade-off. It is also about to appear as a stated residual risk in the experimental profile. A GHSA would most likely be triaged as "intended behaviour / known limitation".

---

## 1. SEP-1932 text and the ext-auth experimental profile

### Sources
- **SEP PR:** https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932. OPEN, Draft. Author PieterKas, sponsor D-McAdams. Head `PieterKas/modelcontextprotocol@patch-1`, `2489116e1bf604005e12fc3df1283abefada7a84`. File: `seps/1932-dpop-extension.md`.
- **Experimental profile:** https://github.com/modelcontextprotocol/ext-auth/pull/38 ("Mark DPoP as experimental extension", by pcarleton). OPEN. Head `paulc/sep3392-dpop-experimental`, `eaef4110c7b571e184c7751d068414b96255a580`. File: `specification/experimental/dpop.mdx`. It merges the `pieterkas-dpop-extension` branch with ext-auth#33, #35 and #36.

### Current SEP text: relevant quotes
- Rationale: "This SEP intentionally adopts DPoP as defined in RFC 9449, without introducing MCP-specific claims, request body digests, or additional proof material. This design choice reflects a deliberate trade-off in favor of interoperability, deployability, and alignment with existing OAuth 2.0 security models."
- Alternatives Considered, "Custom content signing extension": "An earlier draft of this SEP proposed a custom extension using the mechanisms defined in RFC 9449 that cryptographically bound the request body to the DPoP proof. This approach was not selected because it significantly increased implementation and operational complexity without providing sufficient additional security benefit."
- Replay: "MCP servers MUST reject DPoP proofs whose `iat` claim falls outside ±5 minutes of the server's current time ... MCP servers that are not capable of keeping state or performing global `jti` tracking MUST rely on this `iat` acceptance window together with standard RFC 9449 claim validation as their DPoP proof replay protection."
- Security Implications claims protection against "**Proof theft and replay**: DPoP Proof replay mechanisms protect against proof replay."
- Leftover inconsistency: the Testing Plan still lists "Correct formatting of all required claims including content digest" and "Content digest calculation: Accurate SHA-256 hashing and base64 encoding."
- Not present: tool name, JSON-RPC method, `Mcp-Method`/`Mcp-Name`, or any claim beyond htm/htu/ath.

### Experimental profile (ext-auth#38 @ eaef4110): relevant quotes
- L41: "This extension uses DPoP as defined in RFC 9449, without introducing MCP-specific claims, request body digests, or additional proof material."
- L32: "In the MCP context, MCP clients prove possession of a private key when making JSON-RPC requests to MCP servers."
- Example proof payload, L199-205: only `jti`, `htm: "POST"`, `htu: "https://mcp.example.com/mcp"`, `iat`, `ath`. The example request body is `{"jsonrpc":"2.0","method":"tools/list","id":1}`.
- L97: "MCP servers are NOT required to track `jti` values".
- L95 links to a "[DPoP Proof Replay](#dpop-proof-replay)" section under Security Considerations. **That section is not in the committed file at eaef4110.** It exists only as a pending suggestion (see §2).
- No mention of `Mcp-Method`/`Mcp-Name`. The example requests also omit these headers, even though the 2026-07-28 spec requires them.

### Original draft that did bind the body (historical, important for novelty)
- SEP first commit `5a1ddb37bd`, 2025-12-05: https://github.com/PieterKas/modelcontextprotocol/blob/5a1ddb37bd/seps/0000-dpop-extension.md
  - "MCP's architecture presents a unique security challenge: all JSON-RPC requests use the same HTTP endpoint and method (POST). Standard DPoP binds proofs to the endpoint and HTTP method but not to the request payload, allowing intercepted proofs to be replayed with different message bodies within the validity window."
  - "This means the `htu` and `htm` claims in a standard DPoP proof carry little entropy—they do not meaningfully differentiate purposes or operations. As a result, an attacker who obtains a proof (and valid token) during the proof validity window could replay it with a different JSON-RPC payload, gaining unauthorized access to operations the original client never invoked."
  - "This is a threat unique to protocols like MCP that multiplex operations within a uniform transport envelope."
- ext-auth draft first commit `21eaa6e418`, 2025-12-05: https://github.com/modelcontextprotocol/ext-auth/blob/21eaa6e418/specification/draft/dpop-extension.mdx
  - "the DPoP proof MUST include a `content_digest` claim containing the Content-Digest value of the request body as defined in RFC 9530"
  - "Without it, an attacker who intercepts a valid DPoP proof and access token could replay them with arbitrary JSON-RPC message bodies during the proof's validity window."
- Removal: ext-auth `485fd15c2b` (2026-01-09) and SEP `25d958045e` (2026-01-08, "Update DPoP extension for sender-constrained tokens").

## 2. Discussion: who raised the operation/body-binding gap

### PR #1932 review comments
- **bc-pi (Brian Campbell, RFC 9449 co-author), 2025-12-09.** Suggested neutral wording: "As a result, traditional DPoP does not distinguish between different MCP operations, since the request semantics are not reflected in the elements covered by the proof." Also: "I am not myself totally convinced the content digest is necessary." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#discussion_r2603666335 , #discussion_r2604274093
- **localden, review CHANGES_REQUESTED, 2025-12-17.** "If an attacker has intercepted both the DPoP proof AND the access token ... they could then (theoretically): Replay the same proof with a different request body ... It feels like we're protecting against a very narrow scenario here, no?" https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#pullrequestreview-3585896410
- **localden, 2025-12-17.** "Replay attacks _on the same device_ seem like a risk, but a significantly lower one ... My main worry here is that we'd be adding a bunch of overhead to generate content digests with every request, for little gain." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#discussion_r2625513251
- **PieterKas, 2025-12-17.** "The idea was to bind the proof not only to the access token (ath claim) and the HTTP target URI (htu claim) but the actual request message content so that a stolen proof+access token cannot be re-used with different requests that may be sending vastly different messages to the MCP server." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#discussion_r2626973342
- **PieterKas, 2025-12-17.** "If we go for a stateless implementation the jti of the proof will not be checked, so you could replay both, with a different message, which I understood to be undesirable." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#discussion_r2627184713
- **bc-pi, 2025-12-17.** "I don't think the content digest adds sufficient value to justify the additional (somewhat hidden) complexity and incompatibility with existing implementations ... maybe it could be made an explicitly defined but wholly optional thing". https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#issuecomment-3666668170
- **PieterKas, 2025-12-18.** "...while accepting the risk of lacking per message binding. The basis of the draft is that it is not sufficient". https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#issuecomment-3670034930
- **PieterKas, 2026-01-08 (the decision).** "Resolved based on conversation: Decision was to stick with 'vanilla' DPoP and allow for use of server supplied nonces for additional replay protection, if desired." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#discussion_r2673653564
- **PederHP, 2026-03-14.** "this only prevents replay attacks for idempotent requests, right? ... what is not a replay in HTTP (accessing the same resource) could be a replayed in MCP (calling the same tool with the same parameters)." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#issuecomment-4060846474
  - PieterKas replied 2026-03-18 (https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#issuecomment-4078966011): "Under what conditions do you foresee an adversary being able to intercept an access token and a DPoP proof ...?" He pointed to the nonce mechanism.
- **nickcoai, 2026-06-05.** Asked for "an optional definition for body-signing for stateless cases", for "a multiplexing gateway that is untrusted itself ... Timing is insufficient as the gateway by definition is on the request flow so can seamlessly modify contents." https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#issuecomment-4627371555
  - PieterKas replied 2026-06-23 that he did not follow the use case: https://github.com/modelcontextprotocol/modelcontextprotocol/pull/1932#issuecomment-4779131418

### ext-auth#38 review comments (Oct–Nov 2026)
- **max-stytch, 2026-10-23.** "Namely `htm` and `htu` are always the same for MCP servers, which makes it possible that a DPoP proof can be replayed if the RS doesn't check `jti` and the proof is still valid." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4362817123
- **max-stytch, 2026-10-23.** "This feels like the riskiest aspect of the extension. In vanilla DPoP, `htm` and `htu` add _some_ level of binding ... That works pretty sorta kinda well for REST, but breaks for RPC style APIs like MCP." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4362854266
- **figitaki, 2026-10-30.** "The cost is small next to the replay gap that constant `htm`/`htu` leaves open." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4427052574
- **nbarbettini, 2026-11-03.** "MCP's common `POST` endpoint means `htm`/`htu` provide very little isolation between different JSON-RPC operations, and without `jti` tracking a captured proof can be replayed during its validity window." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4458617669
- **nbarbettini's suggested text, 2026-11-03.** "DPoP binds a proof to an HTTP method (`htm`) and target URI (`htu`), but not to the HTTP request body ... An attacker who obtains both a valid DPoP proof and its associated access token could reuse them within the proof's validity window, potentially with a different JSON-RPC request body." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4458789517
- **PieterKas's proposed "DPoP Proof Replay" Security Considerations, 2026-11-10 (rewritten 11-24, approved by max-stytch and nbarbettini, not yet committed at eaef4110).** "A DPoP proof binds to the HTTP method (`htm`) and target URI (`htu`), but not to the request body. MCP operations commonly `POST` to the same endpoint, so these claims provide little isolation between operations. An attacker who captures both a valid proof and its associated access token can replay them within the proof validity window, potentially with a different JSON-RPC request body. Without additional replay detection, the MCP server cannot distinguish this reuse from a legitimate request." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4525276337
- **figitaki, 2026-11-13.** "The MCP-specific residual risk is worth retaining: `htm` and `htu` do not bind the JSON-RPC body, so reusing a captured POST proof is not necessarily a retry of the same tool call." https://github.com/modelcontextprotocol/ext-auth/pull/38#discussion_r4561257692
- The fixes they propose are only `jti`/nonce mitigations, and `jti` stays MAY. Nobody proposes body, tool or header binding.

### Searched, nothing on body/tool binding
- ext-auth#33, #35 and #36 discussions.
- typescript-sdk#2630, except figitaki's `jti` notes.
- No proposal anywhere to put `Mcp-Method`/`Mcp-Name` under the proof.

## 3. typescript-sdk PR #2630

- https://github.com/modelcontextprotocol/typescript-sdk/pull/2630 "feat(server): add DPoP (RFC 9449) proof validation". **OPEN, not merged.** Author gbshankar, opened 2026-08-09.
- **Head:** repo `gbshankar/typescript-sdk`, branch `feat/dpop-server-validation`, SHA `ccd9f58366442433d4c04d59f91f7fedb3e6dc5b`. Base `main`.
- **Files changed:**
  - `.changeset/dpop-server-validation.md`
  - `packages/core-internal/src/types/types.ts`
  - `packages/middleware/express/src/auth/dpopAuth.ts`
  - `packages/middleware/express/src/index.ts`
  - `packages/middleware/express/test/auth/dpopAuth.test.ts`
  - `packages/server/src/index.ts`
  - `packages/server/src/server/middleware/authChallenge.ts`
  - `packages/server/src/server/middleware/bearerAuth.ts`
  - `packages/server/src/server/middleware/dpop.ts`
  - `packages/server/src/server/middleware/dpopAuth.examples.ts`
  - `packages/server/src/server/middleware/dpopAuth.ts`
  - `packages/server/test/server/{bearerAuth,dpop,dpopAuth}.test.ts`
  - `pnpm-lock.yaml`
  - `test/helpers/package.json`

### Checks in `verifyDpopProof` (`packages/server/src/server/middleware/dpop.ts` @ ccd9f58)
- **Exactly one header:** L278-290. A comma in the value counts as a duplicate.
- **JWT shape and `typ`:** L292-296, `header.typ !== 'dpop+jwt'`.
- **`alg`:** L297-300. Must be in `DPOP_SUPPORTED_ALGS` (L22: ES256/384/512, RS256/384/512, PS256/384/512, EdDSA).
- **`jwk`:** L301-307. Must be present and contain no `d`/`k`.
- **Signature:** L309-312.
- **`jti`:** L314-316, presence only. L317-321 says:
  > "TODO: this only checks `jti` is present, not that it's unused — ... a captured (proof, token) pair can be replayed for the rest of the `iatSkewSeconds` window."
- **`htm`:** L322-324, `payload.htm.toUpperCase() !== method.toUpperCase()`.
- **`htu`:** L325-333. Rejected outright if it contains `?` or `#` (L328-330: "'htu' MUST NOT contain a query or fragment"). Then compared after `normalizeHtu`, L201-208: `` `${u.protocol}//${u.host}${u.pathname.replace(/\/$/, '')}` ``. This lowercases scheme and host via `URL`, drops the default port, drops one trailing slash, and drops query/fragment on the request-URL side.
- **`iat`:** L334-339, `Math.abs(now - payload.iat) > iatSkewSeconds` (default 300, L276). The window is symmetric, so a future `iat` is accepted (figitaki: about 10 minutes of validity).
- **`ath`:** L341-346. Checked only when `accessToken` is passed; `verifyDpopToken` always passes it.
- **Nonce:** L348-350. Only if a host-supplied `DpopNonceState.verify` is configured, and it is synchronous.
- **Thumbprint:** L352 computes the RFC 7638 thumbprint.

### `verifyDpopToken` / `requireDpopAuth` (`packages/server/src/server/middleware/dpopAuth.ts` @ ccd9f58)
- **Scheme:** L90-93, `Authorization: DPoP` only.
- **Steps:** verifier (L95) → `assertExpectedResource` (L98) → `verifyDpopProof({proof, method, url, accessToken, iatSkewSeconds, nonce})` (L100-107) → `cnf.jkt` match (L112-114) → scopes (L116-121) → expiry (L123-127).
- **Missing replay hook:** L48-50 says "TODO: there's no equivalent hook here for jti-replay tracking".
- **Inputs to the check:** `DpopRequest` (L54-66) has only `authorization`, `dpop`, `method` and `url`. The fetch gate (L197-218) passes `request.method`/`request.url`.
- **Express adapter:** `packages/middleware/express/src/auth/dpopAuth.ts` L20-23 rebuilds the URL from `req.protocol`, `host` and `originalUrl` with the query stripped.
- **No body, no `Mcp-Method`/`Mcp-Name`, no tool name** is read anywhere in the DPoP gate.

### `jti` replay status
- **In PR #2630 itself:** none, no store at all.
- **Unmerged follow-up:** https://github.com/gbshankar/typescript-sdk/pull/2 (from `tkhq/typescript-sdk@dpop-server-followups`, `49dccb04`). It adds `replay?: { consume(key, ttlSeconds) }` keyed `"<jkt>.<jti>"`, with TTL `2*iatSkewSeconds`. "Storage and atomicity are the host's — an in-memory `Map`, Redis `SET NX EX`, etc." So any per-instance or in-memory behaviour depends on the host.
- **figitaki's review** (https://github.com/modelcontextprotocol/typescript-sdk/pull/2630#discussion_r4274654182): "the same proof is accepted on every request until `iat` leaves the window."

## 4. Header mirroring: SEP-2243 and its interaction with DPoP

### SEP-2243 "HTTP Header Standardization for Streamable HTTP Transport"
- Status Final. https://github.com/modelcontextprotocol/modelcontextprotocol/pull/2243, merged 2026-04-15.
- Text: `seps/2243-http-standardization.md`.
- Shipped in spec 2026-07-28, `docs/specification/2026-07-28/basic/transports/streamable-http.mdx`, sections "Standard Request Headers" and "Server Validation".

### Spec text
- **Standard Request Headers:** `Mcp-Method` ← `method` (all requests). `Mcp-Name` ← `params.name` or `params.uri` (`tools/call`, `resources/read`, `prompts/get`). "These headers are **REQUIRED** for compliance."
- **Server Validation:** "Servers that process the request body **MUST** reject requests where the values specified in the headers do not match the corresponding values in the request body. This prevents potential security vulnerabilities when different components in the network rely on different sources of truth (e.g., a load balancer routing on the header value while the MCP server executes based on the body value)."
- **Error:** HTTP 400, JSON-RPC `-32020` `HeaderMismatch`. The SEP draft said `-32001`; the spec uses `-32020`.
- **SEP-2243 Security Implications, "Header Spoofing":** "Servers MUST validate that header values match the corresponding values in the request body. This prevents clients from sending mismatched headers to manipulate routing while executing different operations."

### Interaction with DPoP
- **Neither SEP-1932 nor ext-auth#38 mentions `Mcp-Method`/`Mcp-Name`.** Searched both texts; none found.
- **RFC 9449 proofs do not cover headers,** so the mirrored headers are not bound by DPoP.
- **The SDK enforces header/body match in the transport layer**, independently of DPoP: `packages/server/src/server/createMcpHandler.ts` @ main `5ee54ee3`, L462-466 and L761 (`validateStandardRequestHeaders`); `packages/core-internal/src/shared/inboundClassification.ts` L794-798.
- **Consequence for the attack:** an attacker replaying a captured proof just sends a consistent `Mcp-Method: tools/call`, `Mcp-Name: <victim tool>` and body. The consistency check passes and the DPoP gate passes. The headers do make a cheap binding possible (for example a proof claim over `Mcp-Method`/`Mcp-Name`), but no such proposal was found.

## 5. Conformance: `auth/dpop-server-validation`

### Sources
- **Issue:** https://github.com/modelcontextprotocol/conformance/issues/369
- **PR stack, all OPEN and unmerged:**
  - #395 "Server Auth: DPoP Proof Validation (SEP-1932)", head `c041e0aa`
  - #527 Bearer-downgrade, `248e9577`
  - #528 error codes, `770a6f43`
  - #529 discovery signals, `834e2346`, which is the head of the stack
- **Draft follow-up:** #564 (yaml re-quote).
- **Code:** `src/scenarios/server/auth/dpop.ts` and `src/seps/sep-1932.yaml` @ `834e2346`.

### What the checks cover
- **Named checks in `dpop.ts`:**
  - RejectsTamperedSignature, RejectsMissingJti, RejectsWrongTyp, RejectsHtuMismatch, RejectsHtmMismatch, RejectsPrivateKeyInJwk, RejectsWrongAth
  - RejectsBearerScheme, RejectsDuplicateDpopHeader, RejectsMissingHtm, RejectsMissingHtu, RejectsMissingIat, RejectsMissingJwk, RejectsAthAbsent
  - RejectsMalformedProof, RejectsStaleIat (iat −303 s), RejectsFutureIat (+303 s), RejectsAlgNone, RejectsAlgSymmetric
- **Also in the scenario** (named in comments and in figitaki's 28/28 runs):
  - AcceptsValidProof, ReportsDpopErrorCode, AdvertisesDpop, PrmDpop
  - `cnf.jkt` mismatch and audience checks
  - An optional nonce check that a wrong nonce is rejected (L1744)
- **Probe body:** every probe uses one fixed body (`probeBody()`, L65-75): `server/discover` at the draft version, otherwise `initialize`.

### What is not covered
- No check replays a proof with a different body or tool.
- No check replays the same proof at all as a required test.
- Issue #369 "Out of Scope": "**Required** `jti` state-tracking / global replay store — optional per RFC 9449 §11.1. A stateless server relying on the `iat` window and claim validation is conformant".
- The yaml excludes "MCP servers requiring maximum replay protection SHOULD implement `jti` tracking ..." as "Explicitly optional ... only indirectly observable via replay."
- Issue #369 also says: "The proposal adopts DPoP **as defined in RFC 9449** — no MCP-specific extensions to proof validation are expected."

## 6. Security disclosure channel

The same SECURITY.md template is used in the modelcontextprotocol org `.github`, typescript-sdk and modelcontextprotocol repos (ext-auth also has a SECURITY.md).

### Reporting process
- "If you discover a security vulnerability in this repository, please report it through the [GitHub Security Advisory process](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability) for this repository."
- "Please **do not** report security vulnerabilities through public GitHub issues, discussions, or pull requests."
- What to include: description, steps to reproduce, potential impact, suggested fixes (optional).

### Additional rules in modelcontextprotocol/modelcontextprotocol SECURITY.md
- "Security reports against the official MCP SDKs are handled through GitHub Security Advisories on the affected SDK's repository. Private vulnerability reporting is enabled on every official SDK repository".
- "If the root cause is a defect in the specification rather than an implementation bug, the coordinating maintainers will discuss this with the specification maintainers."
- "CVEs are assigned through GitHub's CNA as part of the GHSA workflow."
- In scope: "Protocol-level vulnerabilities" and "Authentication/authorization bypasses".
- "Reporters must use GitHub Security Advisories, not the steward address."

### Practical note
- PR #2630 is unmerged, so no released SDK code contains `requireDpopAuth`. A report against the SDK would concern an open PR.
- The spec-level gap is publicly documented and was deliberately accepted. Public discussion on PR #1932 or ext-auth#38 may be more appropriate than a GHSA. That is the authors' call; nothing was posted.
