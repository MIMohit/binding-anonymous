/**
 * W24 — minimal MCP server exercising PR #2630 `requireDpopAuth` (the real Express adapter from
 * @modelcontextprotocol/express, which calls the real @modelcontextprotocol/server
 * `verifyDpopToken` / `verifyDpopProof`). The DPoP validation under test is 100% the SDK PR code;
 * only the JSON-RPC dispatch below is ours, and it is deliberately minimal: MCP routes every
 * operation as one POST /mcp and selects the operation by the JSON-RPC body (method + params.name)
 * — the single-endpoint / body-dispatch shape the attack targets.
 *
 * Token verifier: validates the harness AS-signed ES256 JWT access token (cnf.jkt-bound) with
 * WebCrypto only (no extra dependency), exactly the OAuthTokenVerifier contract the PR expects.
 *
 * FIX_MODE selects the server-side binding added by the patch:
 *   off  -> plain PR behavior (htm+htu+ath only; no body/operation binding)
 *   cdig -> requireContentDigest (RFC 9530 body digest claim)  [fix B]
 *   hdr  -> requireMcpBinding    (SEP-2243 Mcp-Method/Mcp-Name claim) [fix A]
 * On the unpatched baseline image these options are simply ignored (behaves as `off`).
 * In `hdr` mode the server also enforces that the Mcp-Method/Mcp-Name headers match the JSON-RPC
 * body, mirroring SEP-2243 / createMcpHandler.ts (otherwise header-binding would be bypassable).
 */
import { readFileSync } from 'node:fs';
import express from 'express';
import { requireDpopAuth } from '@modelcontextprotocol/express';

const PORT = Number(process.env.PORT || 3001);
const HOST = process.env.HOST || '0.0.0.0';
const FIX_MODE = process.env.FIX_MODE || 'off'; // off | cdig | hdr
const AS_PUB = JSON.parse(readFileSync(process.env.AS_PUB_JWK || '/keys/as_pub.jwk', 'utf8'));
const SECRET = process.env.MCP_SECRET || 'topsecret-value-DO-NOT-LEAK';
const INSTANCE = process.env.INSTANCE || 'app';

// ---- Resource Server token verifier (OAuthTokenVerifier) --------------------------------------
function b64uToBytes(s) {
    return Buffer.from(s.replaceAll('-', '+').replaceAll('_', '/'), 'base64');
}
const asKeyPromise = crypto.subtle.importKey(
    'jwk',
    { kty: AS_PUB.kty, crv: AS_PUB.crv, x: AS_PUB.x, y: AS_PUB.y },
    { name: 'ECDSA', namedCurve: 'P-256' },
    false,
    ['verify']
);

const verifier = {
    async verifyAccessToken(token) {
        const parts = token.split('.');
        if (parts.length !== 3) throw new Error('malformed token');
        const [h, p, s] = parts;
        const ok = await crypto.subtle.verify(
            { name: 'ECDSA', hash: 'SHA-256' },
            await asKeyPromise,
            b64uToBytes(s),
            new TextEncoder().encode(`${h}.${p}`)
        );
        if (!ok) throw new Error('bad access-token signature');
        const claims = JSON.parse(b64uToBytes(p).toString('utf8'));
        return {
            token,
            clientId: claims.client_id || claims.sub || 'unknown',
            scopes: typeof claims.scope === 'string' ? claims.scope.split(' ').filter(Boolean) : [],
            expiresAt: claims.exp,
            cnf: claims.cnf && claims.cnf.jkt ? { jkt: claims.cnf.jkt } : undefined,
            extra: { sub: claims.sub }
        };
    }
};

// ---- State the attack can observe / mutate ----------------------------------------------------
const store = new Map([['seed', 'seed-value']]); // delete-item/get-value confirm state changes

const TOOLS = [
    { name: 'echo', description: 'echo a message' },
    { name: 'get-secret', description: 'read a secret-like server value (S1)' },
    { name: 'set-value', description: 'store key=value (state change, S1)' },
    { name: 'get-value', description: 'read a stored key' },
    { name: 'delete-item', description: 'delete a stored key (state change, S1)' }
];

function callTool(name, args) {
    switch (name) {
        case 'echo':
            return { content: [{ type: 'text', text: String(args?.message ?? '') }] };
        case 'get-secret':
            return { content: [{ type: 'text', text: SECRET }] };
        case 'set-value':
            store.set(String(args?.key), String(args?.value));
            return { content: [{ type: 'text', text: `set ${args?.key}` }] };
        case 'get-value':
            return { content: [{ type: 'text', text: store.has(String(args?.key)) ? String(store.get(String(args?.key))) : '<absent>' }] };
        case 'delete-item': {
            const had = store.delete(String(args?.key));
            return { content: [{ type: 'text', text: had ? `deleted ${args?.key}` : `absent ${args?.key}` }] };
        }
        default:
            return null;
    }
}

function dispatch(msg) {
    const id = msg.id ?? null;
    const err = (code, message) => ({ jsonrpc: '2.0', id, error: { code, message } });
    const ok = (result) => ({ jsonrpc: '2.0', id, result });
    switch (msg.method) {
        case 'initialize':
            return ok({ protocolVersion: '2025-06-18', capabilities: { tools: {} }, serverInfo: { name: `w24-${INSTANCE}`, version: '1' } });
        case 'notifications/initialized':
            return null; // notification, no response
        case 'tools/list':
            return ok({ tools: TOOLS });
        case 'resources/list':
            return ok({ resources: [{ uri: 'mem://store', name: 'store' }] });
        case 'tools/call': {
            const name = msg.params?.name;
            const r = callTool(name, msg.params?.arguments);
            return r ? ok(r) : err(-32602, `unknown tool: ${name}`);
        }
        default:
            return err(-32601, `method not found: ${msg.method}`);
    }
}

// ---- HTTP surface: one endpoint, body-dispatched -----------------------------------------------
const app = express();
app.disable('x-powered-by');
// Raw body so the DPoP gate (fixed mode) can bind a Content-Digest of the exact bytes.
app.use('/mcp', express.raw({ type: '*/*', limit: '1mb' }));

const gate = requireDpopAuth({
    verifier,
    requireContentDigest: FIX_MODE === 'cdig',
    requireMcpBinding: FIX_MODE === 'hdr'
});

app.post('/mcp', gate, (req, res) => {
    let msg;
    try {
        msg = JSON.parse(Buffer.isBuffer(req.body) ? req.body.toString('utf8') : String(req.body || ''));
    } catch {
        return res.status(400).json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'parse error' } });
    }
    // SEP-2243: Mcp-Method / Mcp-Name headers, when present, MUST match the body. Enforced so the
    // header-binding fix (hdr) cannot be bypassed by a header that disagrees with the body.
    const hMethod = req.get('mcp-method');
    const hName = req.get('mcp-name');
    if (hMethod !== undefined || FIX_MODE === 'hdr') {
        const bMethod = msg.method;
        const bName = msg.method === 'tools/call' ? msg.params?.name : undefined;
        if (hMethod !== bMethod || (hName ?? undefined) !== (bName ?? undefined)) {
            return res.status(400).json({ jsonrpc: '2.0', id: msg.id ?? null, error: { code: -32600, message: 'Mcp-Method/Mcp-Name header does not match body (SEP-2243)' } });
        }
    }
    res.setHeader('Mcp-Session-Id', 'w24-session');
    const out = dispatch(msg);
    if (out === null) return res.status(202).end();
    return res.json(out);
});

app.listen(PORT, HOST, () => {
    console.log(`[w24-${INSTANCE}] listening on ${HOST}:${PORT} FIX_MODE=${FIX_MODE}`);
});
