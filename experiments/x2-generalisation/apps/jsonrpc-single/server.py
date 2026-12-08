"""Generic single-call JSON-RPC-style server (distinct implementation: Python stdlib,
no batch). Single endpoint POST /jsonrpc dispatching purely on the body `method` field.
Exposes >=3 methods including a state-changer. One request = one method call (no array
batching), so the ONLY thing selecting the operation is the request body. State lives in
an in-memory ledger; /_oplog gives a ground-truth read-back. No external dependencies.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os

balance = {"v": 100}
oplog = []  # every method actually executed (success only)

def _exec(method):
    oplog.append({"method": method, "balance": balance["v"]})
    print(f"EXEC {method} balance={balance['v']}", flush=True)

# method table: name -> handler(params) -> (ok, result)
def m_ping(_p):        return True, "pong"
def m_get_balance(_p): return True, balance["v"]
def m_deposit(p):
    amt = (p or {}).get("amount")
    if not isinstance(amt, (int, float)): return False, "bad amount"
    balance["v"] += amt; return True, balance["v"]
def m_withdraw(p):
    amt = (p or {}).get("amount")
    if not isinstance(amt, (int, float)): return False, "bad amount"
    balance["v"] -= amt; return True, balance["v"]
def m_admin_reset(_p):
    balance["v"] = 0; return True, "reset_ok"

METHODS = {"ping": m_ping, "get_balance": m_get_balance, "deposit": m_deposit,
           "withdraw": m_withdraw, "admin_reset": m_admin_reset}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/_oplog":
            return self._json(200, {"balance": balance["v"], "oplog": oplog})
        return self._json(404, {"error": "not_found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/jsonrpc":
            return self._json(404, {"error": "not_found"})
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            call = json.loads(raw or b"null")
        except Exception:
            return self._json(200, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "Parse error"}})
        if not isinstance(call, dict) or call.get("jsonrpc") != "2.0" \
                or not isinstance(call.get("method"), str):
            return self._json(200, {"jsonrpc": "2.0", "id": (call or {}).get("id"),
                                    "error": {"code": -32600, "message": "Invalid Request"}})
        fn = METHODS.get(call["method"])
        if fn is None:
            return self._json(200, {"jsonrpc": "2.0", "id": call.get("id"),
                                    "error": {"code": -32601, "message": "Method not found"}})
        ok, res = fn(call.get("params"))
        if not ok:
            return self._json(200, {"jsonrpc": "2.0", "id": call.get("id"),
                                    "error": {"code": -32602, "message": res}})
        _exec(call["method"])  # only on success
        return self._json(200, {"jsonrpc": "2.0", "id": call.get("id"), "result": res})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3009"))
    print(f"jsonrpc-single listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
