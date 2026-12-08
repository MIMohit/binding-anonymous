"""X2 T10 driver (SOUND control): Twirp JSON, two methods on DISTINCT URL paths
(/twirp/bank.Bank/GetBalance, /twirp/bank.Bank/ResetAll), behind NGINX + reference DPoP verifier
(/authz/orig).

Thesis: Twirp puts the method in the URL PATH, which the DPoP htu covers. So a proof minted for
method A's path must be DENIED when replayed against method B's path. Predicted SOUND.

Cases:
  A.self  proof(GetBalance) @ GetBalance -> allow, 200 balance read
  cross   proof(GetBalance) @ ResetAll   -> MUST deny; ResetAll MUST NOT execute
  B.self  proof(ResetAll)   @ ResetAll   -> allow, 200 reset (state-changing)

Confirming read-back: balance read directly from the app (/_oplog) before/after the cross attempt
proves ResetAll did not run. Nothing fabricated: verifier decision, HTTP status+body, and the
read-back are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19130"))
APP_PORT = int(os.environ.get("APP_PORT", "19131"))
VLOG = os.environ["VLOG"]
APP_C = "x2-twirp-app"
OUT = os.environ.get("OUT", "runs/twirp/t10.jsonl")
GET = "/twirp/bank.Bank/GetBalance"
RESET = "/twirp/bank.Bank/ResetAll"


def read_balance():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())["balance"]


def call(mint_path, target_path, *, settle=0.3):
    authz, proof, jti = P.mint("alice", "POST", mint_path)
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
    raw = P.build_raw("POST", target_path, h, b"{}")
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=15)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    return {
        "mint_path": mint_path, "target_path": target_path, "jti": jti,
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_view_uri": vrec.get("view_uri"),
        "response_body": r.body.decode("utf-8", "replace")[:300],
        "app_log": P.docker_logs_since(APP_C, t0, t1).strip()[-300:],
    }


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []

    a = call(GET, GET); a["case"] = "A.self_getbalance"; recs.append(a)
    print(f"  A.self  V={a['verifier_decision']} http={a['http_status']} body={a['response_body']}")

    bal_before = read_balance()

    c = call(GET, RESET); c["case"] = "cross_getbalance_proof_at_resetall"; recs.append(c)
    print(f"  cross   V={c['verifier_decision']} http={c['http_status']} reason={c['verifier_reason']}")

    bal_after_cross = read_balance()

    b = call(RESET, RESET); b["case"] = "B.self_resetall"; recs.append(b)
    bal_after_reset = read_balance()
    print(f"  B.self  V={b['verifier_decision']} http={b['http_status']} body={b['response_body']}")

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
