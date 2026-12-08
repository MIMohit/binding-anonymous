# X4 — robustness of binding under body-rewriting intermediaries (pre-registered)

**Frozen before building/testing. The outcome is deliberately left open.**

## Question
A byte digest (g4) binds the exact body; a semantic descriptor (g3) binds
method + operation name + canonicalised arguments. When a legitimate
intermediary rewrites the request body *without changing its meaning*, does g4
false-reject honest traffic, and does g3 avoid that while still blocking attacks?

## Hypothesis H4 (and both ways it can resolve)
H4: under an intermediary that changes the body's bytes but not its meaning, g4
has non-zero false rejection while g3 has zero, and both still block the
same-tool argument swap.
- **If g4 false-rejection is ~0** (no intermediary alters the body before the
  body-holding hop), H4 is **rejected**. That is a positive result for the byte
  digest: direct evidence that SEP-1932 could restore `content_digest` at no
  robustness cost. Report it as such, do not bury it.
- **If g4 false-rejection is > 0** under transformations real intermediaries
  perform, the magnitude quantifies g3's advantage.

## Intermediaries (each a transformation a real component performs)
1. **MCP `_meta` envelope injection** — the SDK's modern (2026-07-28) path adds
   `_meta` into `params`; a client digest over the base body no longer matches
   the enveloped bytes the hop sees.
2. **Re-serialising JSON proxy** — parse then re-emit (key reordering,
   whitespace, number/unicode normalisation), as default encoders and many
   transforming proxies do.
3. **Trace-context field injector** — an API-gateway-style proxy adding a
   correlation field to the JSON body.

## Protocol
On the MCP reference-server and anvil rigs, route honest traffic through each
intermediary into the g3 and g4 body-holding hop. Measure false rejection
(honest calls blocked) per intermediary per level, Wilson 95% CI. Security
check: replay the argument-swap attack through each intermediary and confirm g3
and g4 still block it. Every number cites a recorded run file; nothing hand-entered.
