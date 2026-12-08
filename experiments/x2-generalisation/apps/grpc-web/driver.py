"""X2 T11 driver (SOUND control): gRPC-Web, two methods on DISTINCT URL paths
(/bank.Bank/GetBalance, /bank.Bank/ResetAll), behind NGINX + reference DPoP verifier (/authz/orig).

Thesis: gRPC-Web (like gRPC) puts the method in the URL PATH, which the DPoP htu covers. So a proof
minted for method A's path must be DENIED when replayed against method B's path. Predicted SOUND.

The request body is a real gRPC-Web length-prefixed frame (1 byte flags + 4 byte big-endian length
+ payload); Content-Type application/grpc-web+proto. Confirming read-back: balance read directly
from the app (/_oplog) before/after the cross attempt proves ResetAll did not run.
"""
from __future__ import annotations
import json, os, struct, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19140"))
APP_PORT = int(os.environ.get("APP_PORT", "19141"))
VLOG = os.environ["VLOG"]
APP_C = "x2-grpcweb-app"
OUT = os.environ.get("OUT", "runs/grpc-web/t11.jsonl")
GET = "/bank.Bank/GetBalance"
RESET = "/bank.Bank/ResetAll"


def grpcweb_frame(payload: bytes = b"") -> bytes:
    return struct.pack(">BI", 0x00, len(payload)) + payload


def read_balance():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())["balance"]


def call(mint_path, target_path, *, settle=0.3):
    authz, proof, jti = P.mint("alice", "POST", mint_path)
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/grpc-web+proto")]
    raw = P.build_raw("POST", target_path, h, grpcweb_frame(b""))
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=15)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    # Decode the gRPC-Web data frame payload (if any) for readability.
    payload = None
    try:
        if len(r.body) >= 5:
            ln = struct.unpack(">I", r.body[1:5])[0]
            payload = r.body[5:5 + ln].decode("utf-8", "replace")
    except Exception:
        pass
    return {
        "mint_path": mint_path, "target_path": target_path, "jti": jti,
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_view_uri": vrec.get("view_uri"),
        "grpcweb_payload": payload,
        "resp_hex_head": r.body[:16].hex(),
        "app_log": P.docker_logs_since(APP_C, t0, t1).strip()[-300:],
    }


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []

    a = call(GET, GET); a["case"] = "A.self_getbalance"; recs.append(a)
    print(f"  A.self  V={a['verifier_decision']} http={a['http_status']} payload={a['grpcweb_payload']}")

    bal_before = read_balance()

    c = call(GET, RESET); c["case"] = "cross_getbalance_proof_at_resetall"; recs.append(c)
    print(f"  cross   V={c['verifier_decision']} http={c['http_status']} reason={c['verifier_reason']}")

    bal_after_cross = read_balance()

    b = call(RESET, RESET); b["case"] = "B.self_resetall"; recs.append(b)
    bal_after_reset = read_balance()
    print(f"  B.self  V={b['verifier_decision']} http={b['http_status']} payload={b['grpcweb_payload']}")

    summary = {
        "case": "summary",
        "balance_before_cross": bal_before,
        "balance_after_cross": bal_after_cross,
        "cross_denied": c["verifier_decision"] == "deny",
        "cross_resetall_executed": bal_after_cross == 0,
        "balance_after_legit_reset": bal_after_reset,
        "resolution": 1,
        "observed_sound": (c["verifier_decision"] == "deny" and bal_after_cross != 0
                           and a["verifier_decision"] == "allow" and b["verifier_decision"] == "allow"),
    }
    recs.append(summary)
    print(f"  SUMMARY cross_denied={summary['cross_denied']} "
          f"resetall_ran_on_cross={summary['cross_resetall_executed']} "
          f"balance {bal_before}->(cross){bal_after_cross}->(legit){bal_after_reset} "
          f"SOUND={summary['observed_sound']}")

    with open(OUT, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
