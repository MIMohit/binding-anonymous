// Minimal gRPC-Web server. gRPC-Web (like gRPC) routes each RPC by URL PATH:
//   POST /<package>.<Service>/<Method>   (Content-Type: application/grpc-web+proto)
// with a length-prefixed message frame: 1 byte flags + 4 bytes big-endian length + payload,
// and a trailer frame (flag 0x80) carrying grpc-status. So the operation selector is the URL
// path, which a DPoP htu covers. Two methods on distinct paths; one state-changing.
//
// Faithfulness note: the gRPC-Web *framing and path routing* are implemented exactly; the
// message payload is a small JSON blob rather than a compiled protobuf (no proto toolchain in
// this container). The property under test -- the method lives in the URL path -- is unaffected
// by payload encoding. In-memory ledger + /_oplog JSON read-back. Node built-in http only.
'use strict';
const http = require('http');

const HOST = process.env.HOST || '0.0.0.0';
const PORT = parseInt(process.env.PORT || '3011', 10);

let balance = 100;
const oplog = [];
function logExec(method) { oplog.push({ t: new Date().toISOString(), method }); console.log(`EXEC ${method} balance=${balance}`); }

const SERVICE = 'bank.Bank';
const HANDLERS = {
  GetBalance: () => { logExec('GetBalance'); return { balance }; },
  ResetAll:   () => { balance = 0; logExec('ResetAll'); return { reset: true, balance }; },
};

// Encode one gRPC-Web length-prefixed frame.
function frame(flags, payload) {
  const buf = Buffer.alloc(5 + payload.length);
  buf.writeUInt8(flags, 0);
  buf.writeUInt32BE(payload.length, 1);
  payload.copy(buf, 5);
  return buf;
}

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_oplog') {
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ balance, oplog }));
  }
  const path = req.url.split('?')[0];
  const prefix = `/${SERVICE}/`;
  if (req.method !== 'POST' || !path.startsWith(prefix)) {
    res.writeHead(404, { 'content-type': 'application/grpc-web+proto', 'grpc-status': '12' });
    return res.end();
  }
  const method = path.slice(prefix.length);
  const fn = HANDLERS[method];
  if (!fn) {
    res.writeHead(200, { 'content-type': 'application/grpc-web+proto', 'grpc-status': '12',
                         'grpc-message': 'unimplemented' });
    return res.end();
  }
  const chunks = [];
  req.on('data', (c) => chunks.push(c));
  req.on('end', () => {
    const body = Buffer.concat(chunks);
    // Parse the inbound data frame header (flags + length); payload is opaque here.
    const inFlags = body.length >= 5 ? body.readUInt8(0) : 0;
    const inLen = body.length >= 5 ? body.readUInt32BE(1) : 0;
    const out = fn();
    const dataFrame = frame(0x00, Buffer.from(JSON.stringify(out)));
    const trailer = frame(0x80, Buffer.from('grpc-status:0\r\ngrpc-message:\r\n'));
    res.writeHead(200, { 'content-type': 'application/grpc-web+proto' });
    res.end(Buffer.concat([dataFrame, trailer]));
    console.log(`FRAME in flags=${inFlags} len=${inLen} method=${method}`);
  });
});

server.listen(PORT, HOST, () => console.log(`grpc-web listening on ${HOST}:${PORT}`));
