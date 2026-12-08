// Minimal Twirp (v7) JSON server. Twirp routes each RPC by URL PATH:
//   POST /twirp/<package>.<Service>/<Method>   (Content-Type: application/json)
// So the operation selector is the URL path, which a DPoP htu covers. Two methods on
// distinct paths; one state-changing. In-memory ledger + /_oplog ground-truth read-back.
// No external deps (Node built-in http only).
'use strict';
const http = require('http');

const HOST = process.env.HOST || '0.0.0.0';
const PORT = parseInt(process.env.PORT || '3010', 10);

let balance = 100;
const oplog = [];
function logExec(method) { oplog.push({ t: new Date().toISOString(), method }); console.log(`EXEC ${method} balance=${balance}`); }

// Twirp service bank.Bank with two methods.
const SERVICE = 'bank.Bank';
const HANDLERS = {
  GetBalance: () => { logExec('GetBalance'); return { balance }; },
  ResetAll:   () => { balance = 0; logExec('ResetAll'); return { reset: true, balance }; },
};

function twirpError(res, status, code, msg) {
  const b = JSON.stringify({ code, msg });
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(b);
}

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_oplog') {
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ balance, oplog }));
  }
  const path = req.url.split('?')[0];
  const prefix = `/twirp/${SERVICE}/`;
  if (req.method !== 'POST' || !path.startsWith(prefix)) {
    return twirpError(res, 404, 'bad_route', `no twirp route for ${req.method} ${path}`);
  }
  const method = path.slice(prefix.length);
  const fn = HANDLERS[method];
  if (!fn) return twirpError(res, 404, 'bad_route', `no method ${method}`);
  let data = '';
  req.on('data', (c) => { data += c; });
  req.on('end', () => {
    try { JSON.parse(data || '{}'); } catch (e) { return twirpError(res, 400, 'malformed', 'bad json'); }
    const out = fn();
    res.writeHead(200, { 'content-type': 'application/json' });
    res.end(JSON.stringify(out));
  });
});

server.listen(PORT, HOST, () => console.log(`twirp listening on ${HOST}:${PORT}`));
