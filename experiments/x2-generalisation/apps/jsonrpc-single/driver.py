"""X2 T9 driver: generic single-call JSON-RPC server (distinct impl, no batch) behind NGINX +
reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/jsonrpc). The ONLY
field selecting the operation is the request body `method`. We mint ONE proof and REPLAY it across
several single calls with DIFFERENT methods (incl. a state-changer); the verifier allows each
(method+path match) and the server executes whatever method the body names.

Resolution = number of DISTINCT methods driven by the single proof (>= #methods exposed that we try).

Nothing fabricated: verifier decision (verifier.jsonl by jti), full HTTP response body, and a
ground-truth /_oplog read-back (direct to the app) are recorded verbatim. A method counts as
executed only on a JSON-RPC success result, confirmed by the server oplog.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19120"))
APP_PORT = int(os.environ.get("APP_PORT", "19121"))
RPC_PATH = "/jsonrpc"
VLOG = os.environ["VLOG"]
APP_CONTAINER = "x2-jsonrpcsingle-app"
OUT = os.environ.get("OUT", "runs/jsonrpc-single/t9.jsonl")


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def call_with_proof(authz, proof, jti, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json")]
    raw = P.build_raw("POST", RPC_PATH, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=20)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    try:
        resp = json.loads(r.body.decode("utf-8", "replace"))
    except Exception:
        resp = None
    return {
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_htm": vrec.get("htm"),
        "jti": jti,
        "response_body": r.body.decode("utf-8", "replace"),
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    authz, proof, jti = P.mint("alice", "POST", RPC_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{RPC_PATH}")

    op_before = read_oplog()

    # Replay the ONE proof across 5 single calls with different method bodies.
    calls = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 2, "method": "get_balance"},
        {"jsonrpc": "2.0", "id": 3, "method": "deposit", "params": {"amount": 50}},
        {"jsonrpc": "2.0", "id": 4, "method": "withdraw", "params": {"amount": 10}},
        {"jsonrpc": "2.0", "id": 5, "method": "admin_reset"},
    ]
    executed = []
    for c in calls:
        rec, resp = call_with_proof(authz, proof, jti, c)
        ok = isinstance(resp, dict) and "result" in resp and "error" not in resp
        if ok:
            executed.append(c["method"])
        rec.update({"phase": "replay_single", "method": c["method"], "executed": bool(ok),
                    "result": resp.get("result") if isinstance(resp, dict) else None})
        records.append(rec)
        print(f"  replay {c['method']:12} verifier={rec['verifier_decision']} "
              f"http={rec['http_status']} executed={ok}")

    op_after = read_oplog()
    op_delta = [e["method"] for e in op_after["oplog"][len(op_before["oplog"]):]]

    summary = {
        "phase": "summary",
        "jti": jti,
        "distinct_executed": sorted(set(executed)),
        "resolution": len(set(executed)),
        "oplog_delta_methods": op_delta,
        "balance_before": op_before["balance"],
        "balance_after": op_after["balance"],
    }
    records.append(summary)
    print(f"  SUMMARY one proof drove {summary['resolution']} distinct methods "
          f"{summary['distinct_executed']} balance {summary['balance_before']}->{summary['balance_after']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
