/**
 * W24 (full handler) — the same experiment as ../server/server.mjs, but every MCP request is served by
 * the SDK's own HTTP entry: createMcpHandler(factory, { legacy: 'reject' }) mounted with toNodeHandler,
 * the documented composition for Express. The factory builds a real McpServer per request with the
 * tools registered through registerTool. Nothing of the JSON-RPC dispatch is ours any more.
 *
 * In front of the entry sits PR #2630's requireDpopAuth (unchanged PR code), which sets req.auth;
 * toNodeHandler forwards req.auth as authInfo. The modern (2026-07-28) path is stateless and itself
 * enforces the SEP-2243 headers (MCP-Protocol-Version, Mcp-Method, Mcp-Name must match the body;
 * createMcpHandler.ts ~L755, validateStandardRequestHeaders), answering 400 / -32020 on mismatch.
 *
 * FIX_MODE as before: off | cdig (requireContentDigest) | hdr (requireMcpBinding).
 * State lives outside the per-request factory so set-value / delete-item effects are observable.
 */
import { readFileSync } from 'node:fs';
import express from 'express';
import { requireDpopAuth } from '@modelcontextprotocol/express';
import { createMcpHandler, McpServer, fromJsonSchema } from '@modelcontextprotocol/server';
import { toNodeHandler } from '@modelcontextprotocol/node';

const PORT = Number(process.env.PORT || 3001);
const HOST = process.env.HOST || '0.0.0.0';
const FIX_MODE = process.env.FIX_MODE || 'off';
const AS_PUB = JSON.parse(readFileSync(process.env.AS_PUB_JWK || '/keys/as_pub.jwk', 'utf8'));
const SECRET = process.env.MCP_SECRET || 'topsecret-value-DO-NOT-LEAK';
const INSTANCE = process.env.INSTANCE || 'app';

function b64uToBytes(s) { return Buffer.from(s.replaceAll('-', '+').replaceAll('_', '/'), 'base64'); }
const asKeyPromise = crypto.subtle.importKey('jwk', { kty: AS_PUB.kty, crv: AS_PUB.crv, x: AS_PUB.x, y: AS_PUB.y },
    { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']);
const verifier = {
    async verifyAccessToken(token) {
        const parts = token.split('.');
        if (parts.length !== 3) throw new Error('malformed token');
        const [h, p, s] = parts;
        const ok = await crypto.subtle.verify({ name: 'ECDSA', hash: 'SHA-256' }, await asKeyPromise, b64uToBytes(s),
            new TextEncoder().encode(`${h}.${p}`));
        if (!ok) throw new Error('bad access-token signature');
        const claims = JSON.parse(b64uToBytes(p).toString('utf8'));
        return { token, clientId: claims.client_id || claims.sub || 'unknown',
            scopes: typeof claims.scope === 'string' ? claims.scope.split(' ').filter(Boolean) : [],
            expiresAt: claims.exp, cnf: claims.cnf && claims.cnf.jkt ? { jkt: claims.cnf.jkt } : undefined,
            extra: { sub: claims.sub } };
    }
};

const store = new Map([['seed', 'seed-value']]);
const text = (t) => ({ content: [{ type: 'text', text: t }] });
const obj = (props, required = []) => fromJsonSchema({ type: 'object', properties: props, required });

function factory() {
    const server = new McpServer({ name: `w24-full-${INSTANCE}`, version: '1.0.0' }, { capabilities: { tools: {}, resources: {} } });
    server.registerTool('echo', { description: 'echo a message', inputSchema: obj({ message: { type: 'string' } }) },
        ({ message }) => text(String(message ?? '')));
    server.registerTool('get-secret', { description: 'read a secret-like server value (S1)', inputSchema: obj({}) },
        () => text(SECRET));
    server.registerTool('set-value', { description: 'store key=value (S1)',
        inputSchema: obj({ key: { type: 'string' }, value: { type: 'string' } }, ['key', 'value']) },
        ({ key, value }) => { store.set(String(key), String(value)); return text(`set ${key}`); });
    server.registerTool('get-value', { description: 'read a stored key', inputSchema: obj({ key: { type: 'string' } }, ['key']) },
        ({ key }) => text(store.has(String(key)) ? String(store.get(String(key))) : '<absent>'));
    server.registerTool('delete-item', { description: 'delete a stored key (S1)', inputSchema: obj({ key: { type: 'string' } }, ['key']) },
        ({ key }) => text(store.delete(String(key)) ? `deleted ${key}` : `absent ${key}`));
    server.registerResource('store', 'mem://store', { description: 'the key/value store' },
        async (uri) => ({ contents: [{ uri: uri.href, text: JSON.stringify(Object.fromEntries(store)) }] }));
    return server;
}

const mcp = toNodeHandler(createMcpHandler(factory, { legacy: 'reject' }), { onerror: (e) => console.error('[mcp]', e.message) });
const app = express();
app.disable('x-powered-by');
app.use('/mcp', express.raw({ type: '*/*', limit: '1mb' }));   // raw bytes for the cdig fix
const gate = requireDpopAuth({ verifier, requireContentDigest: FIX_MODE === 'cdig', requireMcpBinding: FIX_MODE === 'hdr' });
app.post('/mcp', gate, (req, res) => {
    let parsed;
    try { parsed = JSON.parse(Buffer.isBuffer(req.body) ? req.body.toString('utf8') : String(req.body || '')); }
    catch { return res.status(400).json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'parse error' } }); }
    return mcp(req, res, parsed);   // the SDK entry does all MCP validation and dispatch
});
app.listen(PORT, HOST, () => console.log(`[w24-full-${INSTANCE}] listening on ${HOST}:${PORT} FIX_MODE=${FIX_MODE}`));
