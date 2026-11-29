"""X2 T16 app: SCIM 2.0 /Bulk endpoint (RFC 7644 section 3.7). Single endpoint POST /scim/v2/Bulk.

The body is {"schemas":[...BulkRequest], "Operations":[{method,path,data,bulkId}...]}. Each
Operation selects a distinct user-provisioning operation (POST create / PATCH update / DELETE).
The server dispatches every Operation under the single outer POST /scim/v2/Bulk, so one DPoP
proof (which binds only POST + /scim/v2/Bulk) authorises the whole set. Predicted UNSOUND,
resolution = bulk operation count.

In-memory user store; GET /_oplog is the ground-truth read-back. Python stdlib only.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

users = {}       # id -> {userName, active}
next_id = {"v": 1}
oplog = []


def apply_op(op):
    method = (op.get("method") or "").upper()
    path = op.get("path") or ""
    data = op.get("data") or {}
    if method == "POST" and path == "/Users":
        uid = str(next_id["v"]); next_id["v"] += 1
        users[uid] = {"userName": data.get("userName"), "active": True}
        oplog.append({"op": "create", "id": uid, "userName": data.get("userName")})
        return 201, {"id": uid, "userName": data.get("userName")}
    if method == "PATCH" and path.startswith("/Users/"):
        uid = path.split("/Users/", 1)[1]
        if uid not in users:
            return 404, {"detail": "not_found"}
        users[uid].update({k: v for k, v in data.items()})
        oplog.append({"op": "update", "id": uid, "data": data})
        return 200, {"id": uid, **users[uid]}
    if method == "DELETE" and path.startswith("/Users/"):
        uid = path.split("/Users/", 1)[1]
        existed = users.pop(uid, None)
        oplog.append({"op": "delete", "id": uid})
        return (204 if existed else 404), {"id": uid, "deleted": bool(existed)}
    return 400, {"detail": f"unsupported {method} {path}"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("content-type", "application/scim+json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.split("?")[0] == "/_oplog":
            return self._json(200, {"users": users, "oplog": oplog})
        return self._json(404, {"detail": "not_found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/scim/v2/Bulk":
            return self._json(404, {"detail": "not_found"})
        n = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            body = json.loads(raw or b"null")
        except Exception:
            return self._json(400, {"detail": "parse_error"})
        ops = body.get("Operations") if isinstance(body, dict) else None
        if not isinstance(ops, list):
            return self._json(400, {"detail": "Operations required"})
        results = []
        for op in ops:
            status, resp = apply_op(op if isinstance(op, dict) else {})
            print(f"BULK {op.get('method')} {op.get('path')} -> {status}", flush=True)
            results.append({"bulkId": op.get("bulkId"), "method": op.get("method"),
                            "path": op.get("path"), "status": str(status), "response": resp})
        return self._json(200, {"schemas": ["urn:ietf:params:scim:api:messages:2.0:BulkResponse"],
                                "Operations": results})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3016"))
    print(f"scim-bulk listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
