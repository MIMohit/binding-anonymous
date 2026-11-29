"""X2 T15 app: OData v4 BOUND ACTION. Endpoints of the form POST /Products(<id>)/<Action>.

The ACTION and the bound ENTITY KEY are both in the URL PATH (OData v4 bound-action invocation,
e.g. POST /Products(1)/Rate). The ARGUMENTS are in the request body (e.g. {"rating": 5}). This
is the granularity-nuance target:
  * g1 (endpoint = method+path): the operation+entity is fixed by the path, which the htu covers
    -> a proof for /Products(1)/Rate must NOT authorise /Products(1)/Delete or /Products(2)/Rate.
  * g3 (selector+args): the rating VALUE is in the body, which the proof does NOT cover
    -> one proof for /Products(1)/Rate authorises ANY rating argument.

State: products[id] = {rating, deleted}. GET /_oplog is the ground-truth read-back. Python stdlib.
"""
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

products = {1: {"rating": None, "deleted": False},
            2: {"rating": None, "deleted": False}}
oplog = []

BOUND = re.compile(r"^/Products\((\d+)\)/(Rate|Delete)$")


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
            return self._json(200, {"products": products, "oplog": oplog})
        return self._json(404, {"error": "not_found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        m = BOUND.match(path)
        if not m:
            return self._json(404, {"error": {"message": f"no bound action at {path}"}})
        pid, action = int(m.group(1)), m.group(2)
        if pid not in products:
            return self._json(404, {"error": {"message": f"Products({pid}) not found"}})
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw or b"{}")
        except Exception:
            body = {}
        if action == "Rate":
            rating = body.get("rating")
            if not isinstance(rating, (int, float)):
                return self._json(400, {"error": {"message": "rating required"}})
            products[pid]["rating"] = rating
            oplog.append({"action": "Rate", "pid": pid, "rating": rating})
            print(f"EXEC Rate Products({pid}) rating={rating}", flush=True)
            return self._json(200, {"@odata.context": "$metadata#Products",
                                    "id": pid, "rating": rating})
        if action == "Delete":
            products[pid]["deleted"] = True
            oplog.append({"action": "Delete", "pid": pid})
            print(f"EXEC Delete Products({pid})", flush=True)
            return self._json(200, {"id": pid, "deleted": True})
        return self._json(404, {"error": {"message": "unknown action"}})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3015"))
    print(f"odata-bound-action listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
