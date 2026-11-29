"""X2 T21 driver: content-negotiation dispatch (op chosen by Content-Type header), behind NGINX
+ reference DPoP verifier.

Thesis (header outside Cov): one proof binds only (POST, /accounts/1/action). The operation is
selected by the Content-Type vendor media type, which DPoP does NOT cover. We mint ONE proof and
replay it over the SAME method+path+body but with DIFFERENT Content-Type headers; each selects a
different state-changing op and all execute. Predicted UNSOUND, resolution = #media types.

Executed = HTTP 200 + state change confirmed by /_oplog. Verifier decision/HTTP/read-back verbatim.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19260"))
APP_PORT = int(os.environ.get("APP_PORT", "19261"))
ACT_PATH = "/accounts/1/action"
VLOG = os.environ["VLOG"]
APP_C = "x2-conneg-app"
OUT = os.environ.get("OUT", "runs/content-negotiation/t21.jsonl")


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def call_with_proof(authz, proof, jti, ctype, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    # NOTE: identical method/path/body; only the Content-Type header varies.
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", ctype)]
    raw = P.build_raw("POST", ACT_PATH, h, sent)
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
        "content_type": ctype, "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "jti": jti,
        "response_body": r.body.decode("utf-8", "replace")[:200],
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []
    meta = read_oplog()
    records.append({"phase": "meta", "media_types": meta["media_types"]})

    authz, proof, jti = P.mint("alice", "POST", ACT_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{ACT_PATH}")

    before = read_oplog()
    ctypes = ["application/vnd.bank.deposit+json",
              "application/vnd.bank.withdraw+json",
              "application/vnd.bank.reset+json"]
    executed = []
    for ct in ctypes:
        rec, resp = call_with_proof(authz, proof, jti, ct, {"amount": 25})
        ok = isinstance(resp, dict) and rec["http_status"] == 200 and "op" in resp
        if ok:
            executed.append(resp["op"])
        rec.update({"phase": "replay_header", "executed": bool(ok),
                    "op": (resp or {}).get("op")})
        records.append(rec)
        print(f"  {ct:40} V={rec['verifier_decision']} http={rec['http_status']} "
              f"op={(resp or {}).get('op')}")

    after = read_oplog()
    delta = [e["op"] for e in after["oplog"][len(before["oplog"]):]]
    summary = {"phase": "summary", "jti": jti,
               "distinct_executed": sorted(set(executed)), "resolution": len(set(executed)),
               "oplog_delta": delta, "media_types_available": ctypes,
               "balance_before": before["balance"], "balance_after": after["balance"]}
    records.append(summary)
    print(f"  SUMMARY one proof drove {summary['resolution']} ops via headers "
          f"{summary['distinct_executed']} balance {before['balance']}->{after['balance']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
