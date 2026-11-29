"""X2 T14 app: GraphQL *persisted query* with the query hash in the URL PATH.

Single family of endpoints POST /graphql/<sha256>. The operation is selected by a
registered persisted-query hash that appears IN THE PATH (Apollo APQ "hash in URL"
style). Because the DPoP htu covers the (query-less) path, a different operation lives
at a different path, so a proof minted for one hash's path should NOT authorise another
hash's path. Predicted SOUND.

State-changing persisted ops mutate an in-memory balance so a confirming read-back is
possible via GET /_oplog. GET /_registry exposes {hash: {label, kind}} so the driver can
pick a read op and a state-changing op by their real sha256 (nothing hand-fabricated).
No external dependencies (Python stdlib only).
"""
import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

balance = {"v": 100}
oplog = []  # every persisted op actually executed (success only)

# Persisted-query registry: label -> (graphql document, kind, handler)
def _balance(_):
    return True, {"balance": balance["v"]}

def _deposit(_):
    balance["v"] += 50
    return True, {"balance": balance["v"]}

def _reset(_):
    balance["v"] = 0
    return True, {"reset": "ok", "balance": balance["v"]}

DOCS = {
    "getBalance":   ("query getBalance { balance }", "query", _balance),
    "depositFifty": ("mutation depositFifty { deposit(amount: 50) }", "mutation", _deposit),
    "resetAll":     ("mutation resetAll { resetAll }", "mutation", _reset),
}

# hash (sha256 hex of the document, exactly as APQ computes it) -> label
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

    def do_POST(self):
        path = self.path.split("?")[0]
        if not path.startswith("/graphql/"):
            return self._json(404, {"errors": [{"message": "not_found"}]})
        h = path[len("/graphql/"):]
        label = HASH2LABEL.get(h)
        if label is None:
            # Unknown persisted query (APQ: PersistedQueryNotFound)
            return self._json(200, {"errors": [{"message": "PersistedQueryNotFound"}]})
        doc, kind, handler = DOCS[label]
        ok, data = handler(None)
        if not ok:
            return self._json(200, {"errors": [{"message": "exec_error"}]})
        oplog.append({"label": label, "kind": kind, "hash": h, "balance": balance["v"]})
        print(f"EXEC {kind}.{label} hash={h[:12]} balance={balance['v']}", flush=True)
        return self._json(200, {"data": data, "extensions": {"persisted": label}})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3014"))
    print(f"graphql-persisted-path listening on 0.0.0.0:{port}", flush=True)
    print(f"registry: {json.dumps(HASH2LABEL)}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
