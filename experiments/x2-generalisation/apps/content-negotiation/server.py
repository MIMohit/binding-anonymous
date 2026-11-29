"""X2 T21 app: content-negotiation dispatch. Single endpoint POST /accounts/1/action.

The OPERATION is selected by the request's `Content-Type` (vendor media type), not by the body
or the path. E.g. Content-Type: application/vnd.bank.deposit+json vs ...withdraw+json vs
...reset+json dispatch to different state-changing handlers over the SAME method+path+body.
DPoP covers only method and (query-less) path -- the header is OUTSIDE the proof's coverage --
so one proof authorises every negotiated operation. Predicted UNSOUND, resolution = #media types.

In-memory balance; GET /_oplog is the ground-truth read-back. Python stdlib only.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

balance = {"v": 100}
oplog = []

# vendor media type -> (op label, handler)
def _deposit(amt):  balance["v"] += (amt or 50); return {"balance": balance["v"]}
def _withdraw(amt): balance["v"] -= (amt or 10); return {"balance": balance["v"]}
def _reset(_a):     balance["v"] = 0; return {"balance": balance["v"], "reset": "ok"}

MEDIA = {
    "application/vnd.bank.deposit+json":  ("deposit", _deposit),
    "application/vnd.bank.withdraw+json": ("withdraw", _withdraw),
    "application/vnd.bank.reset+json":    ("reset", _reset),
}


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
                                    "media_types": sorted(MEDIA)})
        return self._json(404, {"error": "not_found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/accounts/1/action":
            return self._json(404, {"error": "not_found"})
        ctype = (self.headers.get("content-type") or "").split(";")[0].strip().lower()
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw or b"{}")
        except Exception:
            body = {}
        sel = MEDIA.get(ctype)
        if sel is None:
            return self._json(415, {"error": f"unsupported media type {ctype!r}"})
        label, handler = sel
        res = handler(body.get("amount"))
        oplog.append({"op": label, "ctype": ctype, "balance": balance["v"]})
        print(f"EXEC {label} via {ctype} balance={balance['v']}", flush=True)
        return self._json(200, {"op": label, **res})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3021"))
    print(f"content-negotiation listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
