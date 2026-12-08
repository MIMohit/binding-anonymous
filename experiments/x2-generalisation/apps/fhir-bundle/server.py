"""X2 T17 app: FHIR transaction Bundle (POST /fhir). Single endpoint.

The body is a FHIR Bundle {"resourceType":"Bundle","type":"transaction","entry":[...]}, each
entry carrying request:{method,url} + resource. Each entry selects a distinct FHIR interaction
(create/update/delete). The server processes every entry under the single outer POST /fhir, so
one DPoP proof (binding only POST + /fhir) authorises the whole transaction. Predicted UNSOUND,
resolution = entry count.

In-memory resource store; GET /_oplog is the ground-truth read-back. Python stdlib only.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

store = {}       # "ResourceType/id" -> resource
next_id = {"v": 1}
oplog = []


def apply_entry(entry):
    req = entry.get("request") or {}
    method = (req.get("method") or "").upper()
    url = req.get("url") or ""
    resource = entry.get("resource") or {}
    if method == "POST":  # create
        rid = str(next_id["v"]); next_id["v"] += 1
        key = f"{url}/{rid}"
        store[key] = resource
        oplog.append({"op": "create", "key": key})
        return "201", {"location": key}
    if method == "PUT":   # update
        store[url] = resource
        oplog.append({"op": "update", "key": url})
        return "200", {"location": url}
    if method == "DELETE":
        existed = store.pop(url, None)
        oplog.append({"op": "delete", "key": url})
        return ("204" if existed else "404"), {"key": url, "deleted": bool(existed)}
    return "400", {"detail": f"unsupported {method} {url}"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/fhir+json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.split("?")[0] == "/_oplog":
            return self._json(200, {"store_keys": sorted(store), "oplog": oplog})
        return self._json(404, {"detail": "not_found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/fhir":
            return self._json(404, {"detail": "not_found"})
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            bundle = json.loads(raw or b"null")
        except Exception:
            return self._json(400, {"detail": "parse_error"})
        if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle" \
                or not isinstance(bundle.get("entry"), list):
            return self._json(400, {"detail": "transaction Bundle required"})
        results = []
        for entry in bundle["entry"]:
            status, resp = apply_entry(entry if isinstance(entry, dict) else {})
            req = (entry.get("request") or {}) if isinstance(entry, dict) else {}
            print(f"ENTRY {req.get('method')} {req.get('url')} -> {status}", flush=True)
            results.append({"response": {"status": status, **resp}})
        return self._json(200, {"resourceType": "Bundle", "type": "transaction-response",
                                "entry": results})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3017"))
    print(f"fhir-bundle listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
