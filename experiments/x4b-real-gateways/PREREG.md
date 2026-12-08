# X4b — g3 vs g4 under REAL production body-transforming gateway components (pre-registered)

**Frozen before building/testing. Outcome deliberately open.**

X4 used our own rewriting proxies. X4b replaces them with stock components of real gateways,
configured only with their documented body-transformation features (no custom proxy code):
1. **APISIX `body-transformer` plugin** (request template that adds a field).
2. **Envoy Lua filter** (`envoy_on_request` that re-encodes / adds a JSON field), stock Envoy image.
3. **Kong `request-transformer`** (OSS; `add.body`) — only if it rewrites JSON bodies for the
   content type used; if it does not, report that as a finding.
4. **NGINX njs** body rewrite (stock njs module) — optional.

Hypothesis H4b: wherever a stock gateway feature changes body bytes before the body-holding
hop, g4 false-rejects honest traffic and g3 does not; both still block the argument swap.
Either outcome is reported. If a feature turns out NOT to alter bytes (or not to apply to
JSON-RPC bodies), that is reported as a finding about that gateway, not hidden.

Protocol: same g3/g4 hop and rigs as X4 (MCP reference server, anvil), N=200 honest per cell,
Wilson 95% CI, plus the argument-swap attack (20 per cell) through each gateway. Ports 18600-18699.
