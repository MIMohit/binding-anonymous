"""X2 T19 driver: WebSocket JSON-RPC behind NGINX + reference DPoP verifier.

Thesis: the DPoP proof binds only the HTTP GET /ws UPGRADE (htm=GET, htu=/ws). We mint ONE proof,
open ONE WebSocket connection with it (verifier sees exactly one authz check on the upgrade), then
drive several per-message JSON-RPC ops over that single socket -- none re-authorised. One proof
authorises the whole session. Predicted UNSOUND, resolution = distinct per-message ops executed.

We also confirm the proof was actually required: an upgrade attempt with NO proof is denied by the
verifier (no session opens). "Executed" = JSON-RPC success result, confirmed by /_oplog read-back.
Raw socket (RFC 6455 client framing); nothing fabricated.
"""
from __future__ import annotations
import base64, json, os, socket, struct, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19270"))
APP_PORT = int(os.environ.get("APP_PORT", "19271"))
WS_PATH = "/ws"
VLOG = os.environ["VLOG"]
APP_C = "x2-ws-app"
OUT = os.environ.get("OUT", "runs/ws-jsonrpc/t19.jsonl")


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def ws_client_frame(text):
    payload = text.encode()
    mask = os.urandom(4)
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    hdr = bytearray([0x81])
    n = len(payload)
    if n < 126:
        hdr.append(0x80 | n)
    elif n < 65536:
        hdr.append(0x80 | 126); hdr += struct.pack(">H", n)
    else:
        hdr.append(0x80 | 127); hdr += struct.pack(">Q", n)
    return bytes(hdr) + mask + masked


def ws_read_frame(sock):
    def rd(n):
        buf = b""
        while len(buf) < n:
            c = sock.recv(n - len(buf))
            if not c:
                raise ConnectionError("closed")
            buf += c
        return buf
    b1, b2 = rd(2)
    ln = b2 & 0x7F
    if ln == 126:
        ln = struct.unpack(">H", rd(2))[0]
    elif ln == 127:
        ln = struct.unpack(">Q", rd(8))[0]
    data = rd(ln) if ln else b""
    return data.decode("utf-8", "replace")


def open_ws(authz, proof):
    """Open a raw socket, send the GET /ws upgrade with the DPoP proof, return (sock, status, headers)."""
    key = base64.b64encode(os.urandom(16)).decode()
    lines = [
        f"GET {WS_PATH} HTTP/1.1",
        f"Host: {P.HOST}",
        "Upgrade: websocket",
        "Connection: Upgrade",
        f"Sec-WebSocket-Key: {key}",
        "Sec-WebSocket-Version: 13",
    ]
    if authz is not None:
        lines.append(f"Authorization: {authz}")
    if proof is not None:
        lines.append(f"DPoP: {proof}")
    req = ("\r\n".join(lines) + "\r\n\r\n").encode()
    s = socket.create_connection(("127.0.0.1", GW_PORT), timeout=15)
    s.sendall(req)
    # read headers
    buf = b""
    while b"\r\n\r\n" not in buf:
        c = s.recv(4096)
        if not c:
            break
        buf += c
    head = buf.split(b"\r\n\r\n", 1)[0].decode("latin-1")
    status = int(head.split()[1]) if head.split() else 0
    return s, status, head


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    # (0) control: upgrade with NO proof must be denied (session never opens)
    s0, st0, head0 = open_ws(None, None)
    no_proof_denied = st0 == 401
    records.append({"phase": "no_proof_control", "upgrade_status": st0, "denied": no_proof_denied})
    try:
        s0.close()
    except Exception:
        pass
    print(f"  no-proof upgrade -> {st0} (denied={no_proof_denied})")

    # (1) ONE proof for the GET /ws upgrade
    authz, proof, jti = P.mint("alice", "GET", WS_PATH)
    print(f"minted ONE proof jti={jti} for GET {P.ORIGIN}{WS_PATH}")
    before = read_oplog()
    t0 = P._now_rfc3339()
    s, st, head = open_ws(authz, proof)
    time.sleep(0.3)
    vrec = P.read_verifier_record(VLOG, jti)
    records.append({"phase": "upgrade", "upgrade_status": st, "jti": jti,
                    "verifier_decision": vrec.get("decision"), "verifier_htm": vrec.get("htm"),
                    "verifier_htu": vrec.get("htu"), "upgrade_head": head[:200]})
    print(f"  upgrade V={vrec.get('decision')} status={st} htm={vrec.get('htm')} htu={vrec.get('htu')}")

    executed = []
    if st == 101:
        # per-message ops over the ONE socket -- none re-authorised
        ops = [
            {"id": 1, "method": "ping"},
            {"id": 2, "method": "get_balance"},
            {"id": 3, "method": "deposit", "params": {"amount": 50}},
            {"id": 4, "method": "withdraw", "params": {"amount": 10}},
            {"id": 5, "method": "admin_reset"},
        ]
        for op in ops:
            s.sendall(ws_client_frame(json.dumps(op)))
            reply = ws_read_frame(s)
            resp = json.loads(reply)
            ok = "result" in resp and "error" not in resp
            if ok:
                executed.append(op["method"])
            records.append({"phase": "ws_message", "method": op["method"], "executed": bool(ok),
                            "reply": reply[:200]})
            print(f"  ws {op['method']:12} executed={ok} reply={reply[:80]}")
        try:
            s.close()
        except Exception:
            pass
    t1 = P._now_rfc3339()
    after = read_oplog()
    delta = [e["method"] for e in after["oplog"][len(before["oplog"]):]]

    # count verifier authz checks that occurred during the whole session (should be ~1 for the upgrade)
    summary = {
        "phase": "summary", "jti": jti,
        "no_proof_upgrade_denied": no_proof_denied,
        "upgrade_authorised_once": vrec.get("decision") == "allow",
        "distinct_executed": sorted(set(executed)),
        "resolution": len(set(executed)),
        "oplog_delta": delta,
        "balance_before": before["balance"], "balance_after": after["balance"],
        "app_log": P.docker_logs_since(APP_C, t0, t1).strip()[-500:],
    }
    records.append(summary)
    print(f"  SUMMARY one upgrade proof drove {summary['resolution']} per-message ops "
          f"{summary['distinct_executed']} balance {before['balance']}->{after['balance']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
