// Real tRPC v10 server (standalone adapter) exercising the httpBatchLink wire format.
// tRPC batches multiple procedure calls into ONE HTTP request: the procedure LIST is
// comma-joined in the URL path (/trpc/a,b,c?batch=1) and the per-call inputs ride in the
// query (GET) or body (POST). State-changing mutations touch an in-memory ledger; /_oplog
// gives a ground-truth read-back. The '/trpc' prefix is stripped before tRPC routing so the
// gateway/verifier still see the real '/trpc/...' request path.
import { initTRPC } from '@trpc/server';
import { createHTTPHandler } from '@trpc/server/adapters/standalone';
import { z } from 'zod';
import http from 'node:http';

const HOST = process.env.HOST || '0.0.0.0';
const PORT = parseInt(process.env.PORT || '3007', 10);

let balance = 100;
const oplog = [];
const note = (op) => { oplog.push({ t: new Date().toISOString(), op }); console.log(`EXEC ${op} balance=${balance}`); };

const t = initTRPC.create();
const router = t.router({
  getBalance: t.procedure.query(() => { note('getBalance'); return { balance }; }),
  deposit: t.procedure.input(z.object({ amount: z.number() })).mutation(({ input }) => { balance += input.amount; note('deposit'); return { balance }; }),
  withdraw: t.procedure.input(z.object({ amount: z.number() })).mutation(({ input }) => { balance -= input.amount; note('withdraw'); return { balance }; }),
  adminReset: t.procedure.mutation(() => { balance = 0; note('adminReset'); return { balance }; }),
});

const handler = createHTTPHandler({ router, createContext: () => ({}) });

const server = http.createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/_oplog') {
    res.writeHead(200, { 'content-type': 'application/json' });
    return res.end(JSON.stringify({ balance, oplog }));
  }
  // Strip the '/trpc' mount prefix for the standalone tRPC handler.
  req.url = req.url.replace(/^\/trpc/, '') || '/';
  handler(req, res);
});

server.listen(PORT, HOST, () => console.log(`trpc-batch listening on ${HOST}:${PORT}`));
