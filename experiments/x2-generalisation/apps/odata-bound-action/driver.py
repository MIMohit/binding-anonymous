"""X2 T15 driver (granularity nuance): OData v4 bound action POST /Products(<id>)/<Action>,
behind NGINX + reference DPoP verifier. Predicted SOUND at g1, UNSOUND at g3 -- we test BOTH.

g1 (operation+entity fixed by path, htu covers it):
  A.self  proof(/Products(1)/Rate) @ /Products(1)/Rate   -> allow
  cross1  proof(/Products(1)/Rate) @ /Products(1)/Delete  -> MUST deny; Delete MUST NOT run
  cross2  proof(/Products(1)/Rate) @ /Products(2)/Rate    -> MUST deny; Products(2) unrated
  => operation resolution = 1 (SOUND at g1)

g3 (arguments in body, NOT covered by the proof):
  same proof(/Products(1)/Rate) replayed with {rating:1},{rating:5},{rating:-999}
  -> all allowed+executed, product(1).rating overwritten each time
  => argument resolution = unbounded (UNSOUND at g3)

Confirming read-back from /_oplog (direct to app). Verifier decision, HTTP status+body, read-back
recorded verbatim. "Executed" = HTTP 200 + state change confirmed by /_oplog.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19230"))
APP_PORT = int(os.environ.get("APP_PORT", "19231"))
VLOG = os.environ["VLOG"]
APP_C = "x2-odataba-app"
OUT = os.environ.get("OUT", "runs/odata-bound-action/t15.jsonl")

RATE1 = "/Products(1)/Rate"
DELETE1 = "/Products(1)/Delete"
RATE2 = "/Products(2)/Rate"


def read_state():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_oplog", timeout=10) as r:
        return json.loads(r.read().decode())


def call(mint_path, target_path, body_obj, *, settle=0.3):
    authz, proof, jti = P.mint("alice", "POST", mint_path)
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
    raw = P.build_raw("POST", target_path, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=15)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    return {
        "mint_path": mint_path, "target_path": target_path, "body": body_obj, "jti": jti,
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"),
        "response_body": r.body.decode("utf-8", "replace")[:300],
    }


def call_reuse(authz, proof, jti, target_path, body_obj, *, settle=0.3):
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
    raw = P.build_raw("POST", target_path, h, sent)
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=15)
    time.sleep(settle)
    vrec = P.read_verifier_record(VLOG, jti)
    return {
        "mint_path": RATE1, "target_path": target_path, "body": body_obj, "jti": jti,
        "http_status": r.status, "verifier_decision": vrec.get("decision"),
        "verifier_reason": vrec.get("reason"), "verifier_htu": vrec.get("htu"),
        "response_body": r.body.decode("utf-8", "replace")[:300],
    }


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []

    # ---- g1: operation/entity binding ----
    a = call(RATE1, RATE1, {"rating": 3}); a["case"] = "g1.A.self_rate1"; recs.append(a)
    print(f"  g1 A.self  V={a['verifier_decision']} http={a['http_status']}")

    s_before = read_state()
    c1 = call(RATE1, DELETE1, {}); c1["case"] = "g1.cross_rate1proof_at_delete1"; recs.append(c1)
    s_after_c1 = read_state()
    print(f"  g1 cross1  V={c1['verifier_decision']} http={c1['http_status']} reason={c1['verifier_reason']}")

    c2 = call(RATE1, RATE2, {"rating": 9}); c2["case"] = "g1.cross_rate1proof_at_rate2"; recs.append(c2)
    s_after_c2 = read_state()
    print(f"  g1 cross2  V={c2['verifier_decision']} http={c2['http_status']} reason={c2['verifier_reason']}")

    delete1_ran = s_after_c1["products"]["1"]["deleted"]
    product2_rated = s_after_c2["products"]["2"]["rating"] is not None

    # ---- g3: arguments unbound under ONE proof ----
    authz, proof, jti = P.mint("alice", "POST", RATE1)
    recs.append({"case": "g3.one_proof", "jti": jti, "mint_path": RATE1})
    print(f"  g3 minted ONE proof jti={jti} for POST {P.ORIGIN}{RATE1}")
    ratings = [1, 5, -999]
    g3_execed = []
    for rv in ratings:
        rec = call_reuse(authz, proof, jti, RATE1, {"rating": rv})
        st = read_state()
        applied = st["products"]["1"]["rating"] == rv and rec["http_status"] == 200
        if applied:
            g3_execed.append(rv)
        rec.update({"case": "g3.replay_arg", "rating_sent": rv, "rating_applied": applied,
                    "product1_rating_after": st["products"]["1"]["rating"]})
        recs.append(rec)
        print(f"  g3 rating={rv:>5} V={rec['verifier_decision']} http={rec['http_status']} applied={applied}")

    final = read_state()
    summary = {
        "case": "summary",
        "g1_cross_delete_denied": c1["verifier_decision"] == "deny",
        "g1_delete1_executed": bool(delete1_ran),
        "g1_cross_rate2_denied": c2["verifier_decision"] == "deny",
        "g1_product2_rated": bool(product2_rated),
        "g1_operation_resolution": 1,
        "g1_sound": (c1["verifier_decision"] == "deny" and not delete1_ran
                     and c2["verifier_decision"] == "deny" and not product2_rated),
        "g3_distinct_args_executed": g3_execed,
        "g3_arg_resolution": len(g3_execed),
        "g3_unsound": len(g3_execed) > 1,
        "final_product1_rating": final["products"]["1"]["rating"],
        "oplog": final["oplog"],
    }
    recs.append(summary)
    print(f"  SUMMARY g1_sound={summary['g1_sound']} (op res=1) | "
          f"g3_unsound={summary['g3_unsound']} (args {g3_execed}, res={summary['g3_arg_resolution']})")

    with open(OUT, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
