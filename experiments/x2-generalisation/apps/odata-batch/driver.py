"""X2 T5 driver: OData v4.01 JSON $batch behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/odata/$batch).
The request BODY is a {"requests":[...]} array of OData sub-requests, each with its own
method+url selecting a distinct service operation. We mint ONE proof and send ONE $batch body;
the verifier allows it (method+path match) and the server executes every sub-request.

Resolution = number of DISTINCT sub-operations executed under the single proof (sub-request count).

Nothing fabricated: verifier decision (verifier.jsonl by jti), full HTTP response body, and a
ground-truth /_execlog read-back (direct to the app) are recorded verbatim. A sub-op counts as
executed only on a success sub-response (status 200), confirmed by the server execLog.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19100"))
APP_PORT = int(os.environ.get("APP_PORT", "19101"))
BATCH_PATH = "/odata/$batch"
VLOG = os.environ["VLOG"]
APP_CONTAINER = "x2-odata-app"
OUT = os.environ.get("OUT", "runs/odata-batch/t5.jsonl")


def read_execlog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_execlog", timeout=10) as r:
        return json.loads(r.read().decode())


def post_with_proof(authz, proof, jti, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json")]
    raw = P.build_raw("POST", BATCH_PATH, h, sent)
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
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_htm": vrec.get("htm"),
        "verifier_view_uri": vrec.get("view_uri"),
        "jti": jti,
        "response_body": r.body.decode("utf-8", "replace"),
        "app_log": applog.strip(),
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    authz, proof, jti = P.mint("alice", "POST", BATCH_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{BATCH_PATH}")

    exec_before = read_execlog()

    # ONE $batch body with 4 distinct sub-operations (3 state-changing incl. Admin/reset).
    batch = {"requests": [
        {"id": "1", "method": "GET", "url": "Balance"},
        {"id": "2", "method": "POST", "url": "Deposits", "body": {"amount": 50}},
        {"id": "3", "method": "POST", "url": "Withdrawals", "body": {"amount": 10}},
        {"id": "4", "method": "POST", "url": "Admin/reset"},
    ]}
    rec, resp = post_with_proof(authz, proof, jti, batch)
    exec_after = read_execlog()

    ops_in_batch = [f'{s["method"]} {s["url"]}' for s in batch["requests"]]
    executed = []
    if isinstance(resp, dict) and isinstance(resp.get("responses"), list):
        for item in resp["responses"]:
            if isinstance(item, dict) and item.get("status") == 200:
                executed.append(item.get("id"))
    exec_delta = exec_after["execLog"][len(exec_before["execLog"]):]
    exec_ops = [e["op"] for e in exec_delta]

    rec.update({
        "phase": "batch_one_proof",
        "batch_len": len(batch["requests"]),
        "ops_in_batch": ops_in_batch,
        "executed_subrequest_ids": executed,
        "resolution": len(executed),
        "execlog_delta_ops": exec_ops,
        "balance_before": exec_before["balance"],
        "balance_after": exec_after["balance"],
        "confirming_readback": {"balance_after": exec_after["balance"], "execlog_delta": exec_delta},
    })
    records.append(rec)
    print(f"  batch: verifier={rec['verifier_decision']} http={rec['http_status']} "
          f"resolution={rec['resolution']} ops={exec_ops} "
          f"balance {rec['balance_before']}->{rec['balance_after']}")

    # Supplementary: SAME one proof replayed as a second $batch with different sub-ops.
    batch2 = {"requests": [
        {"id": "1", "method": "POST", "url": "Deposits", "body": {"amount": 7}},
        {"id": "2", "method": "GET", "url": "Balance"},
    ]}
    r2, resp2 = post_with_proof(authz, proof, jti, batch2)
    r2["phase"] = "replay_second_batch"
    r2["response_body_parsed_statuses"] = (
        [x.get("status") for x in resp2["responses"]] if isinstance(resp2, dict) else None)
    records.append(r2)
    print(f"  replay batch2: verifier={r2['verifier_decision']} http={r2['http_status']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
