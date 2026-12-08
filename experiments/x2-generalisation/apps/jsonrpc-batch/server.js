// Minimal JSON-RPC 2.0 server with batch support (RFC JSON-RPC 2.0, section 6).
// Single endpoint POST /rpc. No external dependencies (Node built-in http only).
// State-changing methods mutate an in-memory ledger so a confirming read-back is possible.
'use strict';
const http = require('http');

const HOST = process.env.HOST || '0.0.0.0';
const PORT = parseInt(process.env.PORT || '3002', 10);

// In-memory state the methods act on.
let balance = 100;
const oplog = []; // records every method the server actually executed (success only)

function logExec(method) {
  oplog.push({ t: new Date().toISOString(), method });
  console.log(`EXEC ${method} balance=${balance}`);
}

// method table: name -> handler(params) -> {result} | {error}
const METHODS = {
  // reads
  ping: () => ({ result: 'pong' }),
  get_balance: () => ({ result: balance }),
  // state-changing
  deposit: (p) => {
    const amt = Array.isArray(p) ? p[0] : (p && p.amount);
    if (typeof amt !== 'number') return { error: { code: -32602, message: 'bad amount' } };
    balance += amt;
    return { result: balance };
  },
  withdraw: (p) => {
    const amt = Array.isArray(p) ? p[0] : (p && p.amount);
    if (typeof amt !== 'number') return { error: { code: -32602, message: 'bad amount' } };
    balance -= amt;
    return { result: balance };
  },
  admin_reset: () => { balance = 0; return { result: 'reset_ok' }; },
};

function handleOne(call) {
  if (!call || call.jsonrpc !== '2.0' || typeof call.method !== 'string') {
    return { jsonrpc: '2.0', id: (call && call.id) ?? null,
             error: { code: -32600, message: 'Invalid Request' } };
  }
  const fn = METHODS[call.method];
  if (!fn) {
    return { jsonrpc: '2.0', id: call.id ?? null,
             error: { code: -32601, message: 'Method not found' } };
  }
  const out = fn(call.params);
  if (out.error) return { jsonrpc: '2.0', id: call.id ?? null, error: out.error };
  logExec(call.method); // only on success
  return { jsonrpc: '2.0', id: call.id ?? null, result: out.result };
}

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_oplog') {
    const body = JSON.stringify({ balance, oplog });
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(body);
  }
  if (req.method !== 'POST' || req.url.split('?')[0] !== '/rpc') {
    res.writeHead(404, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ error: 'not_found' }));
  }
  let data = '';
  req.on('data', (c) => { data += c; });
  req.on('end', () => {
    let parsed;
    try { parsed = JSON.parse(data || 'null'); }
    catch (e) {
      res.writeHead(200, { 'content-type': 'application/json' });
      return res.end(JSON.stringify({ jsonrpc: '2.0', id: null,
        error: { code: -32700, message: 'Parse error' } }));
    }
    let out;
    if (Array.isArray(parsed)) {
      if (parsed.length === 0) {
        out = { jsonrpc: '2.0', id: null, error: { code: -32600, message: 'empty batch' } };
      } else {
        out = parsed.map(handleOne); // batch: one array of responses
      }
    } else {
      out = handleOne(parsed);
    }
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(out));
  });
});

server.listen(PORT, HOST, () => console.log(`jsonrpc-batch listening on ${HOST}:${PORT}`));
