"""X2 T20 app (A2-breaker): JSON-RPC single-call server with a STRICT method ALLOWLIST.

Single endpoint POST /jsonrpc. Dispatch is on the body `method`, BUT an unknown method (one
not in the allowlist) is rejected with a JSON-RPC error (-32601 Method not found) and NEVER
executed. This is the Gitea-style boundary: assumption A2 ("any body selects some executable
op") FAILS for unknown methods, so one DPoP proof can only drive the methods that are actually
allowlisted. The criterion must predict the BOUND, not "infinite".

Allowlist (state-changers marked): ping, get_balance, deposit*, withdraw*  (admin_reset and
drop_table are NOT allowlisted on purpose). So the reachable state-changers under one proof = 2.
GET /_oplog is the ground-truth read-back. Python stdlib only.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

balance = {"v": 100}
oplog = []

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

# STRICT allowlist. Anything not here -> -32601 and no execution.
ALLOWLIST = {"ping": m_ping, "get_balance": m_get_balance,
             "deposit": m_deposit, "withdraw": m_withdraw}
STATE_CHANGERS_IN_ALLOWLIST = {"deposit", "withdraw"}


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
        if self.path.split("?")[0] == "/_oplog":
            return self._json(200, {"balance": balance["v"], "oplog": oplog,
                                    "allowlist": sorted(ALLOWLIST),
                                    "state_changers_in_allowlist": sorted(STATE_CHANGERS_IN_ALLOWLIST)})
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
        method = call["method"]
        fn = ALLOWLIST.get(method)
        if fn is None:  # A2 BREAKS here: unknown method rejected, not executed
            print(f"REJECT (not allowlisted) {method}", flush=True)
            return self._json(200, {"jsonrpc": "2.0", "id": call.get("id"),
                                    "error": {"code": -32601, "message": "Method not found"}})
        ok, res = fn(call.get("params"))
        if not ok:
            return self._json(200, {"jsonrpc": "2.0", "id": call.get("id"),
                                    "error": {"code": -32602, "message": res}})
        oplog.append({"method": method, "balance": balance["v"]})
        print(f"EXEC {method} balance={balance['v']}", flush=True)
        return self._json(200, {"jsonrpc": "2.0", "id": call.get("id"), "result": res})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3020"))
    print(f"jsonrpc-allowlist listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
