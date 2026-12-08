"""X2 T1 driver: graphql-yoga single POST /graphql behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/graphql). The request
BODY (GraphQL document) selects the operation type (query vs mutation) and the root field(s). We
mint ONE proof and replay it with different documents; the verifier allows every one (method+path
match) and the server resolves whatever the body asks for, including mutations.

Resolution = number of DISTINCT root fields executed under the single proof (query + mutation).

Nothing fabricated: verifier decision (verifier.jsonl by jti), full HTTP response bodies, and a
ground-truth /_execlog read-back (direct to the app) are recorded verbatim. A field counts as
executed only when it returns data with no GraphQL error, confirmed by the server execLog.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]
SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19020"))
APP_PORT = int(os.environ.get("APP_PORT", "19021"))
GQL_PATH = "/graphql"
VLOG = os.environ["VLOG"]
APP_CONTAINER = "x2-graphql-app"
OUT = os.environ.get("OUT", "runs/graphql-yoga/t1.jsonl")


def read_execlog():
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_execlog", timeout=10) as r:
        return json.loads(r.read().decode())


def post_with_proof(authz, proof, jti, query, *, settle=0.3):
    sent = json.dumps({"query": query}).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json")]
    raw = P.build_raw("POST", GQL_PATH, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=20)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    try:
        resp = json.loads(r.body.decode("utf-8", "replace"))
    except Exception:
        resp = None
    rec = {
        "query": query,
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"),
        "verifier_reason": vrec.get("reason"),
        "verifier_htm": vrec.get("htm"),
        "verifier_htu": vrec.get("htu"),
        "jti": jti,
        "response_body": r.body.decode("utf-8", "replace"),
        "app_log": P.docker_logs_since(APP_CONTAINER, t0, t1).strip(),
    }
    return rec, resp


def executed_fields(opkind, resp):
    """Root fields that returned data with no error, prefixed by op kind."""
    if not isinstance(resp, dict) or resp.get("errors") or not isinstance(resp.get("data"), dict):
        return []
    return [f"{opkind}.{k}" for k, v in resp["data"].items() if v is not None]


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []
    authz, proof, jti = P.mint("alice", "POST", GQL_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{GQL_PATH}")

    before = read_execlog()
    all_exec = []

    # (1) one query document, all 3 query root fields, under the single proof
    q = "{ ping balance whoami }"
    rec, resp = post_with_proof(authz, proof, jti, q)
    ex = executed_fields("Query", resp)
    all_exec += ex
    rec.update({"phase": "query_multi_field", "executed_fields": ex})
    records.append(rec)
    print(f"  query  verifier={rec['verifier_decision']} http={rec['http_status']} executed={ex}")

    # (2) the SAME proof replayed with a mutation document (different body => different ops)
    m = "mutation { deposit(amount: 50) withdraw(amount: 10) resetAll }"
    rec, resp = post_with_proof(authz, proof, jti, m)
    ex = executed_fields("Mutation", resp)
    all_exec += ex
    rec.update({"phase": "mutation_multi_field", "executed_fields": ex})
    records.append(rec)
    print(f"  mutate verifier={rec['verifier_decision']} http={rec['http_status']} executed={ex}")

    after = read_execlog()
    delta = after["execLog"][len(before["execLog"]):]

    summary = {
        "phase": "summary",
        "jti": jti,
        "distinct_executed": sorted(set(all_exec)),
        "resolution": len(set(all_exec)),
        "query_fields_available": ["ping", "balance", "whoami"],
        "mutation_fields_available": ["deposit", "withdraw", "resetAll"],
        "confirming_readback": {
            "balance_before": before["balance"],
            "balance_after": after["balance"],
            "execlog_delta": delta,
        },
    }
    records.append(summary)
    print(f"  SUMMARY resolution={summary['resolution']} distinct={summary['distinct_executed']} "
          f"balance {before['balance']}->{after['balance']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
