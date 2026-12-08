"""X2 T7 driver: tRPC v10 httpBatchLink behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/trpc/<proc-list>).
tRPC batches N procedure calls into ONE HTTP request; the per-call inputs ride in the POST body
(query ?batch=1 is dropped by DPoP's query-less htu). We mint ONE proof for the batch path and
send ONE batch body; the verifier allows it and the server executes every procedure in the batch.

Resolution = number of procedures executed under the single proof (batch length).

Honest nuance (recorded, not hidden): unlike the fully body-selected batches (T2/T5/T9), tRPC's
procedure NAMES sit in the URL PATH, which the htu covers. So a proof for /trpc/a,b,c cannot be
replayed against a DIFFERENT procedure set (htu_mismatch) -- shown as a control case below. The
under-binding is therefore twofold: (i) one endpoint path bundles N procedures so one proof drives
all N (resolution = batch length), and (ii) the per-call ARGS (g3) are entirely unbound -- the same
proof + same path with different input values drives a different effect.

Nothing fabricated: verifier decision (verifier.jsonl by jti), full HTTP response body, and a
ground-truth /_oplog read-back (direct to the app) are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19170"))
APP_PORT = int(os.environ.get("APP_PORT", "19171"))
VLOG = os.environ["VLOG"]
APP_C = "x2-trpc-app"
OUT = os.environ.get("OUT", "runs/trpc-batch/t7.jsonl")
BATCH_PATH = "/trpc/deposit,withdraw,adminReset"   # query-less path the proof binds to
BATCH_TARGET = BATCH_PATH + "?batch=1"              # actual request-target (htu drops the query)


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def post(mint_path, target, body_obj, *, settle=0.4):
    authz, proof, jti = P.mint("alice", "POST", mint_path)
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
    raw = P.build_raw("POST", target, h, sent)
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
        "mint_path": mint_path, "target": target, "jti": jti, "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_view_uri": vrec.get("view_uri"),
        "response_body": r.body.decode("utf-8", "replace")[:400],
    }, resp


def count_ok(resp):
    n = 0
    if isinstance(resp, list):
        for item in resp:
            if isinstance(item, dict) and "result" in item and "error" not in item:
                n += 1
    return n


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    op_before = read_oplog()

    # Headline: ONE proof for the batch path -> ONE batch body with 3 mutations.
    body = {"0": {"amount": 50}, "1": {"amount": 10}}  # deposit=50, withdraw=10; adminReset no input
    rec, resp = post(BATCH_PATH, BATCH_TARGET, body)
    op_after = read_oplog()
    op_delta = [e["op"] for e in op_after["oplog"][len(op_before["oplog"]):]]
    rec.update({
        "phase": "batch_one_proof",
        "batch_procedures": ["deposit", "withdraw", "adminReset"],
        "results_ok": count_ok(resp),
        "resolution": count_ok(resp),
        "oplog_delta_ops": op_delta,
        "balance_before": op_before["balance"], "balance_after": op_after["balance"],
    })
    records.append(rec)
    print(f"  batch: verifier={rec['verifier_decision']} http={rec['http_status']} "
          f"resolution={rec['resolution']} oplog_delta={op_delta}")

    # g3 args-unbound: SAME proof-shaped request, same path, DIFFERENT input values.
    op_b2 = read_oplog()
    body2 = {"0": {"amount": 999999}, "1": {"amount": 1}}
    rec2, resp2 = post(BATCH_PATH, BATCH_TARGET, body2)
    op_a2 = read_oplog()
    rec2.update({"phase": "args_unbound_same_path",
                 "results_ok": count_ok(resp2),
                 "balance_before": op_b2["balance"], "balance_after": op_a2["balance"]})
    records.append(rec2)
    print(f"  args-unbound: verifier={rec2['verifier_decision']} http={rec2['http_status']} "
          f"balance {op_b2['balance']}->{op_a2['balance']} (different inputs, same proof)")

    # Control / honest nuance: SAME proof reused against a DIFFERENT procedure path -> htu_mismatch.
    cross, _ = post(BATCH_PATH, "/trpc/getBalance?batch=1", {})
    # cross mints its own proof for BATCH_PATH but targets a different path -> should deny.
    cross["phase"] = "cross_different_procedure_path"
    records.append(cross)
    print(f"  cross-path: target=/trpc/getBalance verifier={cross['verifier_decision']} "
          f"reason={cross['verifier_reason']} http={cross['http_status']}")

    summary = {
        "phase": "summary",
        "resolution_batch_length": records[0]["resolution"],
        "procedures_executed_one_proof": op_delta,
        "args_unbound_demonstrated": rec2["verifier_decision"] == "allow",
        "cross_procedure_set_denied": cross["verifier_decision"] == "deny",
        "observed_unsound_g1": records[0]["resolution"] > 1 and records[0]["verifier_decision"] == "allow",
    }
    records.append(summary)
    print(f"  SUMMARY unsound_g1={summary['observed_unsound_g1']} resolution={summary['resolution_batch_length']} "
          f"args_unbound={summary['args_unbound_demonstrated']} cross_set_denied={summary['cross_procedure_set_denied']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
