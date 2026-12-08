"""X4 body-rewriting intermediary: a tiny in-path HTTP proxy that sits between the client and the
edge+bind_gate hop, and rewrites the JSON-RPC request body WITHOUT changing its meaning -- exactly
the kind of transformation a legitimate production component performs. It then forwards the request
(same method, path, Host, and every header incl. the untouched DPoP proof and Content-Digest) to the
upstream gateway, fixing only Content-Length to the new body length.

The honest intermediary is NOT digest-aware: it does not recompute Content-Digest and does not hold the
client's signing key. So a client that minted its proof / Content-Digest over the BASE body is now
sending bytes the body-holding hop will see differ from that base.

TRANSFORM (env) selects the transformation, each a real component's behaviour:
  meta        MCP `_meta` envelope injection. The modern SDK (2026-07-28) path adds `_meta` into the
              JSON-RPC `params` object. If `params` is an object we insert `_meta` and re-emit; if
              `params` is an array (positional JSON-RPC, e.g. anvil) the envelope path does not apply
              and the body is forwarded UNCHANGED (a genuine no-op -- recorded, not hidden).
  reserialize Re-serialising proxy: parse then re-emit with sorted keys + indentation (changed key
              order, whitespace, and integral-number normalisation). Same meaning, different bytes.
  trace       Trace-context injector: an API-gateway-style proxy adds a `traceparent` correlation
              field. For object `params` it is added inside params (sibling of name/arguments, so the
              g3 operation descriptor -- [method,name,arguments] -- is unaffected); otherwise it is
              added at the JSON-RPC top level (also outside the descriptor). Same meaning, new bytes.

Every request is logged verbatim (transform, in/out body lengths, whether bytes changed) to LOG_PATH.
Nothing is fabricated. Env: TRANSFORM, PROXY_PORT (8000), UPSTREAM (gateway:8000), LOG_PATH.
"""
from __future__ import annotations

import json
import os
import socket
import socketserver
import sys
import threading
from datetime import datetime, timezone

TRANSFORM = os.environ.get("TRANSFORM", "reserialize")
UP_HOST, _, UP_PORT = os.environ.get("UPSTREAM", "gateway:8000").partition(":")
LOG = os.environ.get("LOG_PATH", "/logs/proxy.jsonl")
_lock = threading.Lock()

TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


def _log(rec: dict) -> None:
    rec["ts"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    rec["transform"] = TRANSFORM
    line = json.dumps(rec, separators=(",", ":"))
    with _lock:
        try:
            with open(LOG, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def transform_body(raw: bytes) -> tuple[bytes, str]:
    """Return (new_body, note). Preserves meaning; may change bytes. On any parse failure the body is
    passed through unchanged (an honest proxy that cannot parse leaves the payload alone)."""
    if not raw:
        return raw, "empty"
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception:
        return raw, "unparseable_passthrough"
    if not isinstance(obj, dict):
        return raw, "non_object_passthrough"
    params = obj.get("params")

    if TRANSFORM == "meta":
        if isinstance(params, dict):
            params["_meta"] = {"mcp.dev/trace": TRACEPARENT}
            return json.dumps(obj).encode(), "meta_injected"
        return raw, "meta_na_array_params_noop"   # envelope path is object-params only

    if TRANSFORM == "reserialize":
        # parse-then-re-emit: sorted keys, indentation, integral-number normalisation
        return json.dumps(obj, sort_keys=True, indent=2).encode(), "reserialized"

    if TRANSFORM == "trace":
        if isinstance(params, dict):
            params["traceparent"] = TRACEPARENT          # sibling of name/arguments
        else:
            obj["traceparent"] = TRACEPARENT             # top-level, outside descriptor
        return json.dumps(obj).encode(), "trace_injected"

    return raw, f"unknown_transform_{TRANSFORM}"


def _rebuild_head(head: bytes, new_len: int) -> bytes:
    """Rewrite only the Content-Length header; keep request line and every other header verbatim."""
    lines = head.decode("latin-1").split("\r\n")
    out = [lines[0]]
    seen_cl = False
    for l in lines[1:]:
        if l.lower().startswith("content-length:"):
            out.append(f"Content-Length: {new_len}")
            seen_cl = True
        else:
            out.append(l)
    if not seen_cl and new_len:
        out.append(f"Content-Length: {new_len}")
    return ("\r\n".join(out) + "\r\n\r\n").encode("latin-1")


class Proxy(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        s = self.request
        s.settimeout(20)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = s.recv(65536)
            if not chunk:
                return
            buf += chunk
            if len(buf) > 1 << 20:
                return
        head, _, rest = buf.partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        line = lines[0]
        headers = [(l.split(":", 1)[0].strip(), l.split(":", 1)[1].strip()) for l in lines[1:] if ":" in l]
        cls = [v for k, v in headers if k.lower() == "content-length"]
        n = int(cls[0]) if cls and cls[0].isdigit() else 0
        body = rest
        while len(body) < n:
            chunk = s.recv(65536)
            if not chunk:
                break
            body += chunk
        body = body[:n]

        new_body, note = transform_body(body)
        new_head = _rebuild_head(head, len(new_body))
        _log({"request_line": line, "in_len": len(body), "out_len": len(new_body),
              "changed": new_body != body, "note": note})

        up = socket.create_connection((UP_HOST, int(UP_PORT or 8000)), timeout=20)
        try:
            up.sendall(new_head + new_body)
            while True:
                chunk = up.recv(65536)
                if not chunk:
                    break
                s.sendall(chunk)
        finally:
            up.close()


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    port = int(os.environ.get("PROXY_PORT", "8000"))
    print(f"rewrite_proxy[{TRANSFORM}] on :{port} -> {UP_HOST}:{UP_PORT}", file=sys.stderr, flush=True)
    Server(("0.0.0.0", port), Proxy).serve_forever()


if __name__ == "__main__":
    main()
