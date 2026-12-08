// Minimal OData v4.01 JSON $batch server. Single endpoint POST /odata/$batch.
// Body carries a {"requests":[...]} array of sub-requests (OData JSON batch format,
// OData JSON Format v4.01 §19). Each sub-request has its own method+url+body selecting
// a distinct operation; the server dispatches and executes every one under the single
// outer POST /odata/$batch call. State-changing sub-ops mutate an in-memory ledger so a
// confirming read-back is possible. No external deps (Node built-in http only).
'use strict';
const http = require('http');

const HOST = process.env.HOST || '0.0.0.0';
const PORT = parseInt(process.env.PORT || '3005', 10);

let balance = 100;
const execLog = []; // every sub-op actually executed (success only), for ground-truth read-back
function logExec(op) { execLog.push({ t: new Date().toISOString(), op }); console.log(`EXEC ${op} balance=${balance}`); }

// Dispatch on (method, url) exactly as an OData service would route a sub-request entity set.
function dispatch(sub) {
  const method = (sub.method || '').toUpperCase();
  const url = (sub.url || '').replace(/^\//, '');
  const body = sub.body || {};
  const key = `${method} ${url}`;
  switch (key) {
    case 'GET Balance':
      logExec('GetBalance'); return { status: 200, body: { balance } };
    case 'POST Deposits': {
      const amt = Number(body.amount);
      if (!Number.isFinite(amt)) return { status: 400, body: { error: 'bad amount' } };
      balance += amt; logExec('Deposit'); return { status: 200, body: { balance } };
    }
    case 'POST Withdrawals': {
      const amt = Number(body.amount);
      if (!Number.isFinite(amt)) return { status: 400, body: { error: 'bad amount' } };
      balance -= amt; logExec('Withdraw'); return { status: 200, body: { balance } };
    }
    case 'POST Admin/reset':
      balance = 0; logExec('AdminReset'); return { status: 200, body: { reset: 'ok' } };
    default:
      return { status: 404, body: { error: `no route for ${key}` } };
  }
}

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_execlog') {
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ balance, execLog }));
  }
  if (req.method !== 'POST' || req.url.split('?')[0] !== '/odata/$batch') {
    res.writeHead(404, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ error: 'not_found' }));
  }
  let data = '';
  req.on('data', (c) => { data += c; });
  req.on('end', () => {
    let parsed;
    try { parsed = JSON.parse(data || 'null'); }
    catch (e) { res.writeHead(400, { 'content-type': 'application/json' });
      return res.end(JSON.stringify({ error: 'parse_error' })); }
    const requests = (parsed && Array.isArray(parsed.requests)) ? parsed.requests : [];
    const responses = requests.map((sub) => {
      const out = dispatch(sub);
      return { id: sub.id, status: out.status, body: out.body };
    });
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ responses }));
  });
});

server.listen(PORT, HOST, () => console.log(`odata-batch listening on ${HOST}:${PORT}`));
