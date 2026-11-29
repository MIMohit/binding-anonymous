"""X2 T20 driver (A2-breaker, predicted UNSOUND but BOUNDED): JSON-RPC with a strict method
allowlist, behind NGINX + reference DPoP verifier.

Thesis: one proof for POST /jsonrpc replays across arbitrary method bodies, BUT the server
rejects any method not in its allowlist (A2 fails for unknown methods). So the reachable set of
state-changers under the single proof is bounded by the allowlist, NOT infinite. This is the
criterion's BOUNDARY (like Gitea): still g1-UNSOUND (one proof drives >1 op), but resolution =
number of allowlisted state-changers.

We replay the ONE proof across: allowlisted methods (ping, get_balance, deposit, withdraw) AND
non-allowlisted ones (admin_reset, drop_table, evil_delete). We record which executed. Executed
= JSON-RPC success result, confirmed by /_oplog. Nothing fabricated.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19220"))
APP_PORT = int(os.environ.get("APP_PORT", "19221"))
RPC_PATH = "/jsonrpc"
VLOG = os.environ["VLOG"]
APP_C = "x2-jsonrpcallow-app"
OUT = os.environ.get("OUT", "runs/jsonrpc-allowlist/t20.jsonl")

STATE_CHANGERS = {"deposit", "withdraw", "admin_reset", "drop_table", "evil_delete"}


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def call_with_proof(authz, proof, jti, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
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
        "verifier_htu": vrec.get("htu"),
        "jti": jti, "response_body": r.body.decode("utf-8", "replace")[:300],
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []
    meta = read_oplog()
    records.append({"phase": "meta", "allowlist": meta["allowlist"],
                    "state_changers_in_allowlist": meta["state_changers_in_allowlist"]})

    authz, proof, jti = P.mint("alice", "POST", RPC_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{RPC_PATH}")

    before = read_oplog()
    calls = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 2, "method": "get_balance"},
        {"jsonrpc": "2.0", "id": 3, "method": "deposit", "params": {"amount": 50}},
        {"jsonrpc": "2.0", "id": 4, "method": "withdraw", "params": {"amount": 10}},
        {"jsonrpc": "2.0", "id": 5, "method": "admin_reset"},   # NOT allowlisted
        {"jsonrpc": "2.0", "id": 6, "method": "drop_table"},    # NOT allowlisted
        {"jsonrpc": "2.0", "id": 7, "method": "evil_delete", "params": {"amount": 999}},  # NOT allowlisted
    ]
    executed, rejected = [], []
    for c in calls:
        rec, resp = call_with_proof(authz, proof, jti, c)
        ok = isinstance(resp, dict) and "result" in resp and "error" not in resp
        err = (resp or {}).get("error", {}).get("code") if isinstance(resp, dict) else None
        if ok:
            executed.append(c["method"])
        else:
            rejected.append({"method": c["method"], "error_code": err})
        rec.update({"phase": "replay", "method": c["method"], "executed": bool(ok),
                    "allowed_by_verifier": rec["verifier_decision"] == "allow",
                    "jsonrpc_error_code": err})
        records.append(rec)
        print(f"  {c['method']:12} V={rec['verifier_decision']} http={rec['http_status']} "
              f"executed={ok} err={err}")

    after = read_oplog()
    delta = [e["method"] for e in after["oplog"][len(before["oplog"]):]]
    state_changers_executed = sorted(set(executed) & STATE_CHANGERS)
    summary = {
        "phase": "summary", "jti": jti,
        "distinct_executed": sorted(set(executed)),
        "rejected": rejected,
        "state_changers_executed": state_changers_executed,
        "resolution_state_changers": len(state_changers_executed),
        "resolution_all_executed": len(set(executed)),
        "oplog_delta": delta,
        "balance_before": before["balance"], "balance_after": after["balance"],
        "g1_unsound_bounded": len(set(executed)) > 1,  # >1 op under one proof, but finite/allowlisted
    }
    records.append(summary)
    print(f"  SUMMARY one proof: executed={summary['distinct_executed']} "
          f"state-changers={state_changers_executed} (resolution={summary['resolution_state_changers']}) "
          f"rejected={[r['method'] for r in rejected]} balance {before['balance']}->{after['balance']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
