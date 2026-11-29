"""X3 binding-granularity gate: ONE body-holding hop that enforces exactly one level of the
binding lattice, as an ADDITIVE check parallel to the existing +hdr / +digest fixes.

Placement (identical to the W18 digest_gate):  gateway --auth_request--> verifier (RFC 9449:
signature, htm, htu, iat, jti, ath -- level-agnostic) and proxy_pass --> bind_gate (:8081) --> app.
The edge verifier has ALREADY validated the DPoP proof's signature by the time a request reaches this
hop, so the proof's claims are authentic; this hop only compares a binding claim to what it recomputes
from the request it is about to forward. That is exactly the split the +digest design uses (the edge
binds the Content-Digest header to the proof; the body-holding hop checks body == header).

BIND_LEVEL selects the lattice level enforced here:
  g1  endpoint     no body binding at all (DPoP as-is: method+path, checked at the edge). Pass-through.
  g2  selector     proof carries claim `sel`    = b64url(sha256(canon_json([method, name]))).
                   The hop recomputes [method, name] from the PARSED request and compares. Binds WHICH
                   operation (the SEP-2243 Mcp-Method/Mcp-Name selector, or the JSON-RPC method), NOT args.
  g3  selector+args  proof carries claim `opdesc` = b64url(sha256(canon_json([method, name, args]))).
                   The hop recomputes the OPERATION DESCRIPTOR from the PARSED request. Canonicalisation
                   (sort object keys, normalise integral floats, drop insignificant whitespace) means a
                   legitimate re-serialisation of the SAME operation still matches, but any argument
                   change does not. THIS IS THE NEW LEVEL.
  g4  bytes        proof carries claim `cdig` = Content-Digest(body). The hop requires exactly one
                   Content-Digest header, requires cdig == that header (byte-for-byte, OWS-trimmed), and
                   requires the header to equal SHA-256(the exact body bytes). Binds the EXACT bytes.

Canonicalisation of the descriptor/selector MUST be byte-identical to the client minter
(experiments/x3-granularity/driver.py::canon_json); a test in run_experiment.sh cross-checks them.
Env: BIND_LEVEL (g1), GATE_PORT (8081), UPSTREAM (app:8080), LOG_PATH (/logs/bind_gate.jsonl).
Nothing is fabricated: every decision (allow/deny + reason + recomputed vs claimed values) is logged by jti.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import socketserver
import sys
import threading
from datetime import datetime, timezone

from .bind import body_matches, parse_digest  # reuse the W18 +digest helpers

LEVEL = os.environ.get("BIND_LEVEL", "g1")
UP_HOST, _, UP_PORT = os.environ.get("UPSTREAM", "app:8080").partition(":")
LOG = os.environ.get("LOG_PATH", "/logs/bind_gate.jsonl")
_lock = threading.Lock()


# --- canonical operation descriptor (MUST match driver.py byte-for-byte) --------------------------
def _norm(x):
    if isinstance(x, bool):
        return x
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, list):
        return [_norm(v) for v in x]
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items()}
    return x


def canon_json(x) -> str:
    return json.dumps(_norm(x), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _selector(obj: dict):
    method = obj.get("method")
    params = obj.get("params")
    name = params.get("name") if isinstance(params, dict) else None
    return [method, name]


def _descriptor(obj: dict):
    method = obj.get("method")
    params = obj.get("params")
    if isinstance(params, dict) and "name" in params and "arguments" in params:
        name, args = params.get("name"), params.get("arguments")   # MCP tools/call shape
    else:
        name = params.get("name") if isinstance(params, dict) else None
        args = params                                              # anvil list / other MCP params
    return [method, name, args]


def _h(s: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(s.encode()).digest()).rstrip(b"=").decode()


def sel_claim(obj: dict) -> str:
    return _h(canon_json(_selector(obj)))


def opdesc_claim(obj: dict) -> str:
    return _h(canon_json(_descriptor(obj)))


# --- logging / proof decode -----------------------------------------------------------------------
def _log(rec: dict) -> None:
    rec["ts"] = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    rec["level"] = LEVEL
    line = json.dumps(rec, separators=(",", ":"))
    with _lock:
        try:
            with open(LOG, "a") as f:
                f.write(line + "\n")
        except OSError:
            pass
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def _proof_claims(headers):
    for k, v in headers:
        if k.lower() == "dpop":
            try:
                p = v.strip().split(".")[1]
                return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
            except Exception:
                return {}
    return {}


class Gate(socketserver.BaseRequestHandler):
    def _respond(self, decision: str, why: str, claims: dict, line: str, extra: dict) -> None:
        rec = {"decision": decision, "reason": why, "jti": claims.get("jti"), "request_line": line}
        # X4b: record the sha256 of the body bytes THIS hop actually received, so the bytes-changed
        # premise (hop-received body vs client-sent body) can be checked by direct hash compare.
        bsha = getattr(self, "_body_sha", None)
        if bsha is not None:
            rec["body_sha256"] = bsha
        rec.update(extra)
        _log(rec)
        if decision == "deny":
            body = json.dumps({"error": "bind_gate", "level": LEVEL, "reason": why}).encode()
            self.request.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Type: application/json\r\n"
                                 b"Content-Length: " + str(len(body)).encode()
                                 + b"\r\nConnection: close\r\n\r\n" + body)

    def handle(self) -> None:
        s = self.request
        s.settimeout(15)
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
        claims = _proof_claims(headers)
        lower = [k.lower() for k, _ in headers]

        # read the body exactly (same framing rules as the W18 digest_gate)
        if "transfer-encoding" in lower:
            return self._respond("deny", "transfer_encoding", claims, line, {})
        cls = [v for k, v in headers if k.lower() == "content-length"]
        if len(cls) > 1 or (cls and not cls[0].isdigit()):
            return self._respond("deny", "content_length_invalid", claims, line, {})
        n = int(cls[0]) if cls else 0
        body = rest
        while len(body) < n:
            chunk = s.recv(65536)
            if not chunk:
                break
            body += chunk
        if len(body) < n:
            return self._respond("deny", "short_body", claims, line, {})
        extra_bytes, body = body[n:], body[:n]
        self._body_sha = hashlib.sha256(body).hexdigest()
        if extra_bytes:
            return self._respond("deny", "trailing_bytes", claims, line, {})

        allow, why, info = self._check(headers, body, claims)
        if not allow:
            return self._respond("deny", why, claims, line, info)
        self._respond("allow", "", claims, line, info)

        up = socket.create_connection((UP_HOST, int(UP_PORT or 8080)), timeout=15)
        try:
            up.sendall(head + b"\r\n\r\n" + body)
            while True:
                chunk = up.recv(65536)
                if not chunk:
                    break
                s.sendall(chunk)
        finally:
            up.close()

    def _check(self, headers, body: bytes, claims: dict):
        """Return (allow, reason, info_dict). Trusts the edge-verified proof claims."""
        if LEVEL == "g1":
            return True, "", {}

        if LEVEL == "g4":
            cds = [v for k, v in headers if k.lower() == "content-digest"]
            if len(cds) != 1:
                return False, ("digest_header_missing" if not cds else "digest_header_multiple"), {}
            cd = cds[0].strip()
            signed = (claims.get("cdig") or "").strip()
            if not signed:
                return False, "cdig_claim_missing", {}
            if signed != cd:                       # edge-equivalent: signed cdig must equal the header
                return False, "cdig_header_mismatch", {"cdig_claim": signed[:60], "cd_header": cd[:60]}
            try:
                if "sha-256" not in parse_digest(cd):
                    return False, "digest_no_sha256", {}
            except Exception:
                return False, "digest_malformed", {}
            if not body_matches(cd, body):         # body-holding check
                return False, "body_digest_mismatch", {"cd_header": cd[:60]}
            return True, "", {"cd_header": cd[:60]}

        # g2 / g3 parse the JSON body and recompute the selector / descriptor
        try:
            obj = json.loads(body.decode("utf-8"))
        except Exception:
            return False, "body_not_json", {}
        if not isinstance(obj, dict):
            return False, "body_not_object", {}

        if LEVEL == "g2":
            want, got = claims.get("sel"), sel_claim(obj)
            if not want:
                return False, "sel_claim_missing", {"sel_recomputed": got}
            if want != got:
                return False, "selector_mismatch", {"sel_claim": want, "sel_recomputed": got,
                                                     "selector": _selector(obj)}
            return True, "", {"sel_recomputed": got, "selector": _selector(obj)}

        if LEVEL == "g3":
            want, got = claims.get("opdesc"), opdesc_claim(obj)
            if not want:
                return False, "opdesc_claim_missing", {"opdesc_recomputed": got}
            if want != got:
                return False, "descriptor_mismatch", {"opdesc_claim": want, "opdesc_recomputed": got,
                                                       "descriptor_canon": canon_json(_descriptor(obj))[:200]}
            return True, "", {"opdesc_recomputed": got}

        return False, f"unknown_level_{LEVEL}", {}


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    port = int(os.environ.get("GATE_PORT", "8081"))
    print(f"bind_gate[{LEVEL}] on :{port} -> {UP_HOST}:{UP_PORT}", file=sys.stderr, flush=True)
    Server(("0.0.0.0", port), Gate).serve_forever()


if __name__ == "__main__":
    main()
