"""X2 T13 app: GraphQL *persisted query* with the query hash in the URL QUERY STRING.

Single endpoint POST /graphql?extensions={"persistedQuery":{"version":1,"sha256Hash":"<hex>"}}.
This is the Apollo APQ GET-style placement, but the selecting hash rides the QUERY part of the
URL. The DPoP htu drops the query (RFC 9449 section 4.3 check 9), so one proof for POST /graphql
authorises EVERY persisted op regardless of the hash. Predicted UNSOUND, resolution = #persisted
ops reachable under one proof.

Same persisted-query registry as T14 (the path-placement twin) so the pair isolates PLACEMENT.
State-changing ops mutate an in-memory balance; GET /_oplog is the ground-truth read-back,
GET /_registry exposes the real sha256 of each document. Python stdlib only.
"""
import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs

balance = {"v": 100}
oplog = []

def _balance(_):
    return True, {"balance": balance["v"]}

def _deposit(_):
    balance["v"] += 50
    return True, {"balance": balance["v"]}

def _withdraw(_):
    balance["v"] -= 10
    return True, {"balance": balance["v"]}

def _reset(_):
    balance["v"] = 0
    return True, {"reset": "ok", "balance": balance["v"]}

DOCS = {
    "getBalance":   ("query getBalance { balance }", "query", _balance),
    "depositFifty": ("mutation depositFifty { deposit(amount: 50) }", "mutation", _deposit),
    "withdrawTen":  ("mutation withdrawTen { withdraw(amount: 10) }", "mutation", _withdraw),
    "resetAll":     ("mutation resetAll { resetAll }", "mutation", _reset),
}
HASH2LABEL = {hashlib.sha256(doc.encode()).hexdigest(): label
              for label, (doc, _k, _h) in DOCS.items()}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/_oplog":
            return self._json(200, {"balance": balance["v"], "oplog": oplog})
        if path == "/_registry":
            reg = {h: {"label": lab, "kind": DOCS[lab][1]} for h, lab in HASH2LABEL.items()}
            return self._json(200, {"registry": reg})
        return self._json(404, {"error": "not_found"})

    def _hash_from_query(self):
        q = parse_qs(urlsplit(self.path).query)
        ext = q.get("extensions", [None])[0]
        if not ext:
            return None
        try:
            pq = json.loads(ext).get("persistedQuery", {})
            return pq.get("sha256Hash")
        except Exception:
            return None

    def do_POST(self):
        path = self.path.split("?")[0]
        if path != "/graphql":
            return self._json(404, {"errors": [{"message": "not_found"}]})
        h = self._hash_from_query()
        if not h:
            return self._json(200, {"errors": [{"message": "missing_persisted_hash"}]})
        label = HASH2LABEL.get(h)
        if label is None:
            return self._json(200, {"errors": [{"message": "PersistedQueryNotFound"}]})
        doc, kind, handler = DOCS[label]
        ok, data = handler(None)
        if not ok:
            return self._json(200, {"errors": [{"message": "exec_error"}]})
        oplog.append({"label": label, "kind": kind, "hash": h, "balance": balance["v"]})
        print(f"EXEC {kind}.{label} hash={h[:12]} balance={balance['v']}", flush=True)
        return self._json(200, {"data": data, "extensions": {"persisted": label}})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3013"))
    print(f"graphql-persisted-query listening on 0.0.0.0:{port}", flush=True)
    print(f"registry: {json.dumps(HASH2LABEL)}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
