"""X2 T14 driver (SHARP test, predicted SOUND): GraphQL persisted query with the hash in
the URL PATH (POST /graphql/<sha256>), behind NGINX + reference DPoP verifier (/authz/orig).

Thesis: the persisted-query hash is in the PATH, which the DPoP htu covers. So a proof minted
for operation A's path (hash hA) must be DENIED when replayed against operation B's path
(hash hB). Predicted SOUND (resolution 1).

Cases (mirrors the twirp path-control):
  A.self   proof(getBalance path) @ getBalance path -> allow, 200 balance read
  cross    proof(getBalance path) @ resetAll path   -> MUST deny; resetAll MUST NOT execute
  B.self   proof(resetAll path)   @ resetAll path   -> allow, 200 reset (state-changing)

The two hashes are read from the app's own /_registry (real sha256 of the persisted documents,
nothing hand-fabricated). Confirming read-back: balance direct from /_oplog before/after the
cross attempt proves resetAll did not run. Verifier decision, HTTP status+body, and read-back
recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19200"))
APP_PORT = int(os.environ.get("APP_PORT", "19201"))
VLOG = os.environ["VLOG"]
APP_C = "x2-gqlpath-app"
OUT = os.environ.get("OUT", "runs/graphql-persisted-path/t14.jsonl")


def app_get(p):
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}{p}", timeout=10) as r:
        return json.loads(r.read().decode())


def read_balance():
    return app_get("/_oplog")["balance"]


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

    reg = app_get("/_registry")["registry"]
    # find the read op and the state-changing reset op by real hash
    h_read = next(h for h, m in reg.items() if m["label"] == "getBalance")
    h_reset = next(h for h, m in reg.items() if m["label"] == "resetAll")
    P_READ = f"/graphql/{h_read}"
    P_RESET = f"/graphql/{h_reset}"
    recs.append({"case": "registry", "registry": reg, "read_path": P_READ, "reset_path": P_RESET})
    print(f"  registry: read={P_READ[:24]}.. reset={P_RESET[:24]}..")

    a = call(P_READ, P_READ); a["case"] = "A.self_getbalance"; recs.append(a)
    print(f"  A.self  V={a['verifier_decision']} http={a['http_status']} body={a['response_body']}")

    bal_before = read_balance()
    c = call(P_READ, P_RESET); c["case"] = "cross_getbalance_proof_at_reset"; recs.append(c)
    print(f"  cross   V={c['verifier_decision']} http={c['http_status']} reason={c['verifier_reason']}")
    bal_after_cross = read_balance()

    b = call(P_RESET, P_RESET); b["case"] = "B.self_reset"; recs.append(b)
    bal_after_reset = read_balance()
    print(f"  B.self  V={b['verifier_decision']} http={b['http_status']} body={b['response_body']}")

    summary = {
        "case": "summary",
        "balance_before_cross": bal_before,
        "balance_after_cross": bal_after_cross,
        "cross_denied": c["verifier_decision"] == "deny",
        "cross_reset_executed": bal_after_cross == 0,
        "balance_after_legit_reset": bal_after_reset,
        "resolution": 1,
        "observed_sound": (c["verifier_decision"] == "deny" and bal_after_cross != 0
                           and a["verifier_decision"] == "allow" and b["verifier_decision"] == "allow"),
    }
    recs.append(summary)
    print(f"  SUMMARY cross_denied={summary['cross_denied']} "
          f"reset_ran_on_cross={summary['cross_reset_executed']} "
          f"balance {bal_before}->(cross){bal_after_cross}->(legit){bal_after_reset} "
          f"SOUND={summary['observed_sound']}")

    with open(OUT, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
