"""X2 T17 driver: FHIR transaction Bundle (POST /fhir) behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one proof binds only (POST, /fhir). The body is a transaction Bundle
whose entry[] each select a distinct FHIR interaction. One proof -> one bundle -> every entry
processed. Predicted UNSOUND, resolution = entry count.

Executed = entry response status in {200,201,204}, confirmed by /_oplog read-back.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19250"))
APP_PORT = int(os.environ.get("APP_PORT", "19251"))
FHIR_PATH = "/fhir"
VLOG = os.environ["VLOG"]
APP_C = "x2-fhir-app"
OUT = os.environ.get("OUT", "runs/fhir-bundle/t17.jsonl")


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def post_with_proof(authz, proof, jti, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/fhir+json")]
    raw = P.build_raw("POST", FHIR_PATH, h, sent)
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
    authz, proof, jti = P.mint("alice", "POST", FHIR_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{FHIR_PATH}")

    before = read_oplog()
    bundle = {
        "resourceType": "Bundle", "type": "transaction",
        "entry": [
            {"request": {"method": "POST", "url": "Patient"},
             "resource": {"resourceType": "Patient", "name": "alice"}},
            {"request": {"method": "POST", "url": "Observation"},
             "resource": {"resourceType": "Observation", "value": 42}},
            {"request": {"method": "PUT", "url": "Patient/seed"},
             "resource": {"resourceType": "Patient", "name": "carol"}},
            {"request": {"method": "DELETE", "url": "Patient/seed"}},
        ],
    }
    rec, resp = post_with_proof(authz, proof, jti, bundle)
    after = read_oplog()

    executed = []
    if isinstance(resp, dict) and isinstance(resp.get("entry"), list):
        for i, item in enumerate(resp["entry"]):
            st = str((item.get("response") or {}).get("status"))
            if st in ("200", "201", "204"):
                executed.append(i)
    delta = after["oplog"][len(before["oplog"]):]

    rec.update({"phase": "bundle_one_proof", "entry_count": len(bundle["entry"]),
                "executed_entry_indices": executed, "resolution": len(executed),
                "oplog_delta": delta})
    records.append(rec)
    print(f"  bundle V={rec['verifier_decision']} http={rec['http_status']} "
          f"resolution={rec['resolution']} oplog_delta={[o['op'] for o in delta]}")

    summary = {"phase": "summary", "jti": jti, "entry_count": len(bundle["entry"]),
               "resolution": len(executed), "store_keys_after": after["store_keys"]}
    records.append(summary)
    print(f"  SUMMARY one proof drove {summary['resolution']} bundle entries; "
          f"store_keys_after={after['store_keys']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
