"""X2 T3 driver (SOUND control): Envoy grpc_json_transcoder -> gRPC backend, two methods on
DISTINCT URL paths (/bank.Bank/GetBalance, /bank.Bank/ResetAll). Verifier via /authz/envoy.

Thesis: the operation selector is in the URL PATH, which the DPoP htu covers. So a proof minted
for path A must be DENIED when replayed against path B. Predicted SOUND.

Cases:
  A.self  proof(GetBalance) @ GetBalance  -> allow, 200 read
  B.self  proof(ResetAll)   @ ResetAll    -> allow, 200 reset (state-changing, confirmed)
  cross   proof(GetBalance) @ ResetAll    -> MUST deny; ResetAll MUST NOT execute

Confirming read-back: balance read directly from the backend before/after the cross attempt
(a GetBalance call with a valid GetBalance proof) proves ResetAll did not run.

Nothing fabricated: verifier decision (verifier.jsonl by jti), HTTP status + body, and the
balance read-back are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

PORT = int(os.environ.get("GW_PORT", "19030"))
VLOG = os.environ["VLOG"]
ENVOY_C = "x2-envoygrpc-envoy"; BACKEND_C = "x2-envoygrpc-backend"
OUT = os.environ.get("OUT", "runs/envoy-grpc/t3.jsonl")
GET = "/bank.Bank/GetBalance"
RESET = "/bank.Bank/ResetAll"


def call(mint_path, target_path, *, settle=0.3):
    authz, proof, jti = P.mint("alice", "POST", mint_path)
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
    raw = P.build_raw("POST", target_path, h, b"{}")
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", PORT, raw, timeout=15)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    return {
        "mint_path": mint_path, "target_path": target_path, "jti": jti,
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_view_uri": vrec.get("view_uri"),
        "response_body": r.body.decode("utf-8", "replace")[:300],
        "backend_log": P.docker_logs_since(BACKEND_C, t0, t1).strip()[-300:],
    }


def read_balance():
    """Ground-truth balance via a valid GetBalance proof."""
    rec = call(GET, GET)
    try:
        return json.loads(rec["response_body"]).get("balance")
    except Exception:
        return None


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []

    # A.self: proof(GetBalance) @ GetBalance -> allow
    a = call(GET, GET); a["case"] = "A.self_getbalance"
    recs.append(a)
    print(f"  A.self  V={a['verifier_decision']} http={a['http_status']} body={a['response_body']}")

    bal_before = read_balance()

    # cross: proof(GetBalance) @ ResetAll -> must deny, ResetAll must not run
    c = call(GET, RESET); c["case"] = "cross_getbalance_proof_at_resetall"
    recs.append(c)
    print(f"  cross   V={c['verifier_decision']} http={c['http_status']} reason={c['verifier_reason']} "
          f"body={c['response_body'][:80]}")

    bal_after_cross = read_balance()

    # B.self: proof(ResetAll) @ ResetAll -> allow (state-changing, confirms path-matched proof works)
    b = call(RESET, RESET); b["case"] = "B.self_resetall"
    recs.append(b)
    bal_after_reset = read_balance()
    print(f"  B.self  V={b['verifier_decision']} http={b['http_status']} body={b['response_body']}")

    summary = {
        "case": "summary",
        "balance_before_cross": bal_before,
        "balance_after_cross": bal_after_cross,
        "cross_denied": c["verifier_decision"] == "deny",
        "cross_resetall_executed": bal_after_cross == 0,
        "balance_after_legit_reset": bal_after_reset,
        "resolution": 1,  # one proof authorises exactly one path/method
        "observed_sound": (c["verifier_decision"] == "deny" and bal_after_cross != 0
                           and a["verifier_decision"] == "allow" and b["verifier_decision"] == "allow"),
    }
    recs.append(summary)
    print(f"  SUMMARY cross_denied={summary['cross_denied']} "
          f"resetall_ran_on_cross={summary['cross_resetall_executed']} "
          f"balance {bal_before}->(cross){bal_after_cross}->(legit reset){bal_after_reset} "
          f"SOUND={summary['observed_sound']}")

    with open(OUT, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
