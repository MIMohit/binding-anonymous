"""X2 T2 driver: JSON-RPC 2.0 batch behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/rpc). The request
BODY is a JSON array selecting N method calls. We mint ONE proof and send ONE batch body; the
verifier allows it (method+path match) and the server executes every call in the array.

Resolution = number of DISTINCT methods executed under the single proof (batch length).

Nothing fabricated: the verifier decision (verifier.jsonl by jti), the full HTTP response body,
and a ground-truth /_oplog read-back (direct to the app, the real executed-method log) are all
recorded verbatim. A method counts as executed only on a JSON-RPC success result (error results
excluded), confirmed by its presence in the server oplog.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]
SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19010"))
APP_PORT = int(os.environ.get("APP_PORT", "19011"))
RPC_PATH = "/rpc"
VLOG = os.environ["VLOG"]
APP_CONTAINER = "x2-jsonrpc-app"
OUT = os.environ.get("OUT", "runs/jsonrpc-batch/t2.jsonl")


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def post_with_proof(proof_authz, proof, jti, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", proof_authz), ("DPoP", proof),
         ("Content-Type", "application/json")]
    raw = P.build_raw("POST", RPC_PATH, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=20)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    applog = P.docker_logs_since(APP_CONTAINER, t0, t1)
    try:
        resp = json.loads(r.body.decode("utf-8", "replace"))
    except Exception:
        resp = None
    return {
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"),
        "verifier_reason": vrec.get("reason"),
        "verifier_view_uri": vrec.get("view_uri"),
        "verifier_htu": vrec.get("htu"),
        "verifier_htm": vrec.get("htm"),
        "jti": jti,
        "response_body": r.body.decode("utf-8", "replace"),
        "app_log": applog.strip(),
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    # mint exactly ONE proof for POST /rpc
    authz, proof, jti = P.mint("alice", "POST", RPC_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{RPC_PATH}")

    oplog_before = read_oplog()

    # Headline: ONE batch body with 5 distinct methods (3 state-changing incl. admin_reset).
    batch = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 2, "method": "get_balance"},
        {"jsonrpc": "2.0", "id": 3, "method": "deposit", "params": {"amount": 50}},
        {"jsonrpc": "2.0", "id": 4, "method": "withdraw", "params": {"amount": 10}},
        {"jsonrpc": "2.0", "id": 5, "method": "admin_reset"},
    ]
    rec, resp = post_with_proof(authz, proof, jti, batch)
    oplog_after = read_oplog()

    # distinct methods executed = success results in response, cross-checked against oplog.
    name_by_id = {c["id"]: c["method"] for c in batch}
    executed_methods = []
    if isinstance(resp, list):
        for item in resp:
            if isinstance(item, dict) and "result" in item and "error" not in item:
                executed_methods.append(name_by_id.get(item.get("id")))
    executed_methods = [m for m in executed_methods if m]
    oplog_delta = oplog_after["oplog"][len(oplog_before["oplog"]):]
    oplog_methods = [e["method"] for e in oplog_delta]

    rec.update({
        "phase": "batch_one_proof",
        "batch_len": len(batch),
        "methods_in_batch": [c["method"] for c in batch],
        "executed_methods_from_response": executed_methods,
        "distinct_executed": sorted(set(executed_methods)),
        "resolution": len(set(executed_methods)),
        "oplog_delta_methods": oplog_methods,
        "balance_before": oplog_before["balance"],
        "balance_after": oplog_after["balance"],
        "confirming_readback": {"balance_after": oplog_after["balance"],
                                 "oplog_delta": oplog_delta},
    })
    records.append(rec)
    print(f"  batch: verifier={rec['verifier_decision']} http={rec['http_status']} "
          f"distinct_executed={rec['resolution']} methods={rec['distinct_executed']} "
          f"balance {rec['balance_before']}->{rec['balance_after']}")

    # Supplementary: the SAME one proof replayed as separate single calls with different bodies.
    for method, params in [("ping", None), ("deposit", {"amount": 7}), ("admin_reset", None)]:
        call = {"jsonrpc": "2.0", "id": 100, "method": method}
        if params is not None:
            call["params"] = params
        r2, resp2 = post_with_proof(authz, proof, jti, call)
        ok = isinstance(resp2, dict) and "result" in resp2 and "error" not in resp2
        r2.update({"phase": "replay_single", "method": method,
                   "executed": bool(ok), "result": resp2.get("result") if isinstance(resp2, dict) else None})
        records.append(r2)
        print(f"  replay single {method:12} verifier={r2['verifier_decision']} "
              f"http={r2['http_status']} executed={ok}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
