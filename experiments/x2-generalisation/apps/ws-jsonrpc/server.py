"""X2 T19 app: WebSocket JSON-RPC. The HTTP layer is a single GET /ws upgrade; after the
handshake, JSON-RPC operations ride the socket as WebSocket frames.

A DPoP proof binds only the HTTP request it was minted for -- here the GET /ws UPGRADE. Once the
socket is open, each per-message JSON-RPC op (ping / deposit / withdraw / admin_reset) is NOT
re-authorised: one proof authorises the WHOLE session. Predicted UNSOUND, resolution = number of
distinct per-message ops driven over the single upgraded connection.

In-memory balance; GET /_oplog is the ground-truth read-back. Minimal RFC 6455 framing, Python
stdlib only (no external deps). Text frames only, client->server masked, server->client unmasked.
"""
import base64
import hashlib
import json
import os
import struct
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
balance = {"v": 100}
oplog = []


def dispatch(method, params):
    if method == "ping":
        return True, "pong"
    if method == "get_balance":
        return True, balance["v"]
    if method == "deposit":
        amt = (params or {}).get("amount")
        if not isinstance(amt, (int, float)):
            return False, "bad amount"
        balance["v"] += amt
        return True, balance["v"]
    if method == "withdraw":
        amt = (params or {}).get("amount")
        if not isinstance(amt, (int, float)):
            return False, "bad amount"
        balance["v"] -= amt
        return True, balance["v"]
    if method == "admin_reset":
        balance["v"] = 0
        return True, "reset_ok"
    return None, "method_not_found"


def ws_recv(rfile):
    """Read one client (masked) text frame; return decoded payload str or None on close."""
    hdr = rfile.read(2)
    if len(hdr) < 2:
        return None
    b1, b2 = hdr[0], hdr[1]
    opcode = b1 & 0x0F
    masked = b2 & 0x80
    ln = b2 & 0x7F
    if ln == 126:
        ln = struct.unpack(">H", rfile.read(2))[0]
    elif ln == 127:
        ln = struct.unpack(">Q", rfile.read(8))[0]
    mask = rfile.read(4) if masked else b"\x00\x00\x00\x00"
    data = bytearray(rfile.read(ln))
    for i in range(len(data)):
        data[i] ^= mask[i % 4]
    if opcode == 0x8:  # close
        return None
    return bytes(data).decode("utf-8", "replace")


def ws_send(wfile, text):
    payload = text.encode("utf-8")
    hdr = bytearray([0x81])  # FIN + text
    n = len(payload)
    if n < 126:
        hdr.append(n)
    elif n < 65536:
        hdr.append(126); hdr += struct.pack(">H", n)
    else:
        hdr.append(127); hdr += struct.pack(">Q", n)
    wfile.write(bytes(hdr) + payload)
    wfile.flush()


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
        path = self.path.split("?")[0]
        if path == "/_oplog":
            return self._json(200, {"balance": balance["v"], "oplog": oplog})
        if path != "/ws":
            return self._json(404, {"error": "not_found"})
        key = self.headers.get("Sec-WebSocket-Key")
        if (self.headers.get("Upgrade", "").lower() != "websocket") or not key:
            return self._json(426, {"error": "upgrade_required"})
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        print("WS session opened", flush=True)
        # per-message loop: no re-authorisation happens here
        while True:
            try:
                msg = ws_recv(self.rfile)
            except Exception:
                break
            if msg is None:
                break
            try:
                call = json.loads(msg)
            except Exception:
                ws_send(self.wfile, json.dumps({"error": "parse_error"})); continue
            method = call.get("method")
            ok, res = dispatch(method, call.get("params"))
            if ok is None:
                ws_send(self.wfile, json.dumps({"id": call.get("id"),
                        "error": {"code": -32601, "message": res}})); continue
            if ok is False:
                ws_send(self.wfile, json.dumps({"id": call.get("id"),
                        "error": {"code": -32602, "message": res}})); continue
            oplog.append({"method": method, "balance": balance["v"]})
            print(f"WS EXEC {method} balance={balance['v']}", flush=True)
            ws_send(self.wfile, json.dumps({"id": call.get("id"), "result": res}))
        print("WS session closed", flush=True)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3019"))
    print(f"ws-jsonrpc listening on 0.0.0.0:{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
