"""X2 T12 app (cross-scheme control): an HTTP Message Signatures (RFC 9421) protected service.

Verifies each incoming request with the harness RFC 9421 verifier (harness/minter/rfc9421.py),
REQUIRING that the signature cover @method, @target-uri and content-digest (the "full" profile
that binds what the executor dispatches on). Only on a valid signature does it execute the
operation it dispatches by method+path; otherwise 401. In-memory ledger; /_oplog read-back.

This is our own trusted verifier code (like the SigV4 control T4 which tests SigV4's own binding),
so it runs as a local process, not third-party code in Docker.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HARNESS = os.environ["HARNESS"]
sys.path.insert(0, HARNESS)
from minter import rfc9421  # noqa: E402  (our RFC 9421 signer/verifier)

ORIGIN = os.environ.get("ORIGIN", "http://127.0.0.1:19150")
ALICE_PUB = json.loads(open(os.path.join(os.environ["BH_KEYS_DIR"], "client_alice.pub.jwk")).read())
REQUIRED = ("@method", "@target-uri", "content-digest")

balance = {"v": 100}
oplog = []
def _exec(op):
    oplog.append({"op": op, "balance": balance["v"]})
    print(f"EXEC {op} balance={balance['v']}", flush=True)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _read_body(self):
        n = int(self.headers.get("content-length") or 0)
        return self.rfile.read(n) if n else b""

    def _headers_list(self):
        out = []
        for k in self.headers.keys():
            for v in self.headers.get_all(k, []):
                out.append((k, v))
        return out

    def do_GET(self):
        if self.path == "/_oplog":
            return self._json(200, {"balance": balance["v"], "oplog": oplog})
        return self._handle("GET")

    def do_POST(self):
        return self._handle("POST")

    def _handle(self, method):
        body = self._read_body()
        url = ORIGIN + self.path
        ok, reason = rfc9421.verify_request(method, url, self._headers_list(), body,
                                            ALICE_PUB, required=REQUIRED, max_age=600)
        if not ok:
            return self._json(401, {"error": "signature_rejected", "reason": reason})
        # Dispatch the operation on method+path (only reached with a valid covering signature).
        path = self.path.split("?")[0]
        if method == "GET" and path == "/balance":
            _exec("GetBalance"); return self._json(200, {"balance": balance["v"]})
        if method == "POST" and path == "/transfer":
            try:
                amt = json.loads(body or b"{}").get("amount")
            except Exception:
                amt = None
            if not isinstance(amt, (int, float)):
                return self._json(400, {"error": "bad amount"})
            balance["v"] -= amt; _exec("Transfer")
            return self._json(200, {"balance": balance["v"], "transferred": amt})
        return self._json(404, {"error": "no_route", "method": method, "path": path})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "19150"))
    print(f"rfc9421 app listening on 127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
