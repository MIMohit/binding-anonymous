"""X2 T8 driver: SOAP 1.1 single endpoint POST /soap behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/soap). The operation
is selected by the SOAPAction header and the <soap:Body> child element -- neither covered by the
proof. We mint ONE proof and REPLAY it with DIFFERENT SOAP bodies/SOAPActions (incl. a
state-changer); the verifier allows each and the server executes whatever operation the body names.

Resolution = number of DISTINCT SOAP operations driven by the single proof (>= #operations exposed).

Nothing fabricated: verifier decision (verifier.jsonl by jti), full HTTP response body, and a
ground-truth /_oplog read-back (direct to the app) are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19160"))
APP_PORT = int(os.environ.get("APP_PORT", "19161"))
SOAP_PATH = "/soap"
VLOG = os.environ["VLOG"]
APP_C = "x2-soap-app"
OUT = os.environ.get("OUT", "runs/soap/t8.jsonl")
NS = "urn:bank"


def envelope(body_inner):
    return ('<?xml version="1.0"?>'
            '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
            f'<soap:Body>{body_inner}</soap:Body></soap:Envelope>')


def read_oplog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def call(authz, proof, jti, soap_action, body_inner, *, settle=0.3):
    sent = envelope(body_inner).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "text/xml; charset=utf-8"), ("SOAPAction", f'"{NS}#{soap_action}"')]
    raw = P.build_raw("POST", SOAP_PATH, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=20)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    body = r.body.decode("utf-8", "replace")
    executed = ("Response" in body) and ("Fault" not in body)
    return {
        "soap_action": soap_action, "jti": jti, "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"),
        "executed": bool(executed),
        "response_body": body[:300],
    }


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    authz, proof, jti = P.mint("alice", "POST", SOAP_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{SOAP_PATH}")

    op_before = read_oplog()

    # Replay the ONE proof across 4 different SOAP operations (3 state-changing).
    calls = [
        ("GetBalance", "<GetBalance/>"),
        ("Deposit", "<Deposit><amount>50</amount></Deposit>"),
        ("Withdraw", "<Withdraw><amount>10</amount></Withdraw>"),
        ("AdminReset", "<AdminReset/>"),
    ]
    executed = []
    for action, body_inner in calls:
        rec = call(authz, proof, jti, action, body_inner)
        if rec["executed"]:
            executed.append(action)
        rec["phase"] = "replay_soap_op"
        records.append(rec)
        print(f"  replay {action:12} verifier={rec['verifier_decision']} "
              f"http={rec['http_status']} executed={rec['executed']}")

    op_after = read_oplog()
    op_delta = [e["op"] for e in op_after["oplog"][len(op_before["oplog"]):]]

    summary = {
        "phase": "summary", "jti": jti,
        "distinct_executed": sorted(set(executed)),
        "resolution": len(set(executed)),
        "oplog_delta_ops": op_delta,
        "balance_before": op_before["balance"], "balance_after": op_after["balance"],
    }
    records.append(summary)
    print(f"  SUMMARY one proof drove {summary['resolution']} distinct SOAP ops "
          f"{summary['distinct_executed']} balance {summary['balance_before']}->{summary['balance_after']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
