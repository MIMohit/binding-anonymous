"""X2 T16 driver: SCIM 2.0 /Bulk (POST /scim/v2/Bulk) behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one proof binds only (POST, /scim/v2/Bulk). The body carries an
Operations[] array, each selecting a distinct provisioning op. One proof -> one bulk body ->
the server executes every operation. Predicted UNSOUND, resolution = bulk op count.

Executed = bulk sub-response status in {200,201,204}, confirmed by /_oplog read-back. Verifier
decision, HTTP status+body, read-back recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19240"))
APP_PORT = int(os.environ.get("APP_PORT", "19241"))
BULK_PATH = "/scim/v2/Bulk"
VLOG = os.environ["VLOG"]
APP_C = "x2-scim-app"
OUT = os.environ.get("OUT", "runs/scim-bulk/t16.jsonl")


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def post_with_proof(authz, proof, jti, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/scim+json")]
    raw = P.build_raw("POST", BULK_PATH, h, sent)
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
        "http_status": r.status, "verifier_decision": vrec.get("decision"),
        "verifier_reason": vrec.get("reason"), "verifier_htu": vrec.get("htu"),
        "jti": jti, "response_body": r.body.decode("utf-8", "replace")[:500],
        "app_log": P.docker_logs_since(APP_C, t0, t1).strip()[-400:],
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []
    authz, proof, jti = P.mint("alice", "POST", BULK_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{BULK_PATH}")

    before = read_oplog()
    bulk = {
        "schemas": ["urn:ietf:params:scim:api:messages:2.0:BulkRequest"],
        "Operations": [
            {"method": "POST", "path": "/Users", "bulkId": "a", "data": {"userName": "alice"}},
            {"method": "POST", "path": "/Users", "bulkId": "b", "data": {"userName": "bob"}},
            {"method": "PATCH", "path": "/Users/1", "bulkId": "c", "data": {"active": False}},
            {"method": "DELETE", "path": "/Users/2", "bulkId": "d"},
        ],
    }
    rec, resp = post_with_proof(authz, proof, jti, bulk)
    after = read_oplog()

    executed = []
    if isinstance(resp, dict) and isinstance(resp.get("Operations"), list):
        for item in resp["Operations"]:
            if str(item.get("status")) in ("200", "201", "204"):
                executed.append(item.get("bulkId"))
    delta = after["oplog"][len(before["oplog"]):]

    rec.update({
        "phase": "bulk_one_proof", "bulk_len": len(bulk["Operations"]),
        "executed_bulkids": executed, "resolution": len(executed),
        "oplog_delta": delta,
    })
    records.append(rec)
    print(f"  bulk V={rec['verifier_decision']} http={rec['http_status']} "
          f"resolution={rec['resolution']} oplog_delta={[o['op'] for o in delta]}")

    summary = {"phase": "summary", "jti": jti, "bulk_len": len(bulk["Operations"]),
               "resolution": len(executed), "executed_bulkids": executed,
               "users_after": after["users"]}
    records.append(summary)
    print(f"  SUMMARY one proof drove {summary['resolution']} bulk ops; users_after={after['users']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
