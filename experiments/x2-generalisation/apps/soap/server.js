// Minimal SOAP 1.1 server. Single endpoint POST /soap. The operation is selected by the
// SOAPAction HTTP header AND the body's child element of <soap:Body> (SOAP 1.1 dispatch).
// Neither is covered by a DPoP proof (htm+htu only), so one proof drives any operation.
// State-changing ops mutate an in-memory ledger; /_oplog gives a ground-truth read-back.
// No external deps (Node built-in http only); hand-rolled minimal XML parse (test fixture).
'use strict';
const http = require('http');

const HOST = process.env.HOST || '0.0.0.0';
const PORT = parseInt(process.env.PORT || '3008', 10);

let balance = 100;
const oplog = [];
function logExec(op) { oplog.push({ t: new Date().toISOString(), op }); console.log(`EXEC ${op} balance=${balance}`); }

function envelope(bodyXml) {
  return `<?xml version="1.0"?>` +
    `<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">` +
    `<soap:Body>${bodyXml}</soap:Body></soap:Envelope>`;
}
function faultXml(msg) {
  return envelope(`<soap:Fault><faultcode>soap:Client</faultcode><faultstring>${msg}</faultstring></soap:Fault>`);
}

// operation table keyed by local operation name
const OPS = {
  GetBalance: () => { logExec('GetBalance'); return `<GetBalanceResponse><balance>${balance}</balance></GetBalanceResponse>`; },
  Deposit: (xml) => { const a = num(xml, 'amount'); if (a == null) return null; balance += a; logExec('Deposit'); return `<DepositResponse><balance>${balance}</balance></DepositResponse>`; },
  Withdraw: (xml) => { const a = num(xml, 'amount'); if (a == null) return null; balance -= a; logExec('Withdraw'); return `<WithdrawResponse><balance>${balance}</balance></WithdrawResponse>`; },
  AdminReset: () => { balance = 0; logExec('AdminReset'); return `<AdminResetResponse><ok>true</ok></AdminResetResponse>`; },
};

function num(xml, tag) {
  const m = xml.match(new RegExp(`<${tag}>\\s*([-0-9.]+)\\s*</${tag}>`));
  return m ? Number(m[1]) : null;
}
// Determine the operation: prefer the first child element name inside <soap:Body>.
function opFromBody(xml) {
  const m = xml.match(/<soap:Body>\s*<([A-Za-z_][\w]*)/) || xml.match(/<Body>\s*<([A-Za-z_][\w]*)/);
  return m ? m[1] : null;
}
function opFromAction(action) {
  if (!action) return null;
  const a = action.replace(/"/g, '').trim();
  const seg = a.split(/[/#]/).filter(Boolean).pop();
  return seg || null;
}

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_oplog') {
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ balance, oplog }));
  }
  if (req.method !== 'POST' || req.url.split('?')[0] !== '/soap') {
    res.writeHead(404); return res.end();
  }
  let data = '';
  req.on('data', (c) => { data += c; });
  req.on('end', () => {
    const action = opFromAction(req.headers['soapaction']);
    const bodyOp = opFromBody(data);
    const op = bodyOp || action; // SOAP 1.1 dispatches on the body element (SOAPAction is advisory)
    const fn = OPS[op];
    if (!fn) { res.writeHead(500, { 'content-type': 'text/xml' }); return res.end(faultXml(`no op ${op}`)); }
    const out = fn(data);
    if (out == null) { res.writeHead(500, { 'content-type': 'text/xml' }); return res.end(faultXml('bad args')); }
    res.writeHead(200, { 'content-type': 'text/xml', 'x-op': op });
    res.end(envelope(out));
  });
});

server.listen(PORT, HOST, () => console.log(`soap listening on ${HOST}:${PORT}`));
