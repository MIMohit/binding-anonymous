"""X2 T13 driver (SHARP test, predicted UNSOUND): GraphQL persisted query with the hash in
the URL QUERY STRING (POST /graphql?extensions=...sha256Hash...), behind NGINX + reference
DPoP verifier (/authz/orig).

Thesis (g1 under-binding): the htu drops the query, so one proof minted for POST /graphql
authorises EVERY persisted hash. We mint ONE proof and replay it with different ?extensions=
hashes selecting different persisted ops (incl. state-changers); the verifier allows each
(method+path match) and the server executes whatever the query hash names.

Resolution = number of DISTINCT persisted ops executed under the single proof.

Hashes are read from the app's own /_registry (real sha256, nothing hand-fabricated). A
persisted op counts as executed only when it returns data with no errors, confirmed by /_oplog.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request
from urllib.parse import quote

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19210"))
APP_PORT = int(os.environ.get("APP_PORT", "19211"))
GQL_PATH = "/graphql"
VLOG = os.environ["VLOG"]
APP_C = "x2-gqlquery-app"
OUT = os.environ.get("OUT", "runs/graphql-persisted-query/t13.jsonl")


def app_get(p):
    with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}{p}", timeout=10) as r:
        return json.loads(r.read().decode())


def ext_query(h):
    ext = json.dumps({"persistedQuery": {"version": 1, "sha256Hash": h}})
    return f"{GQL_PATH}?extensions={quote(ext)}"


def call_with_proof(authz, proof, jti, target, *, settle=0.3):
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof), ("Content-Type", "application/json")]
    raw = P.build_raw("POST", target, h, b"{}")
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
        "target": target[:80], "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_view_uri": vrec.get("view_uri"),
        "jti": jti, "response_body": r.body.decode("utf-8", "replace")[:300],
    }, resp


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []
    reg = app_get("/_registry")["registry"]
    label2hash = {m["label"]: h for h, m in reg.items()}
    records.append({"phase": "registry", "registry": reg})

    authz, proof, jti = P.mint("alice", "POST", GQL_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{GQL_PATH}")

    before = app_get("/_oplog")
    # Replay the ONE proof across every persisted op, hash carried in the QUERY.
    order = ["getBalance", "depositFifty", "withdrawTen", "resetAll"]
    executed = []
    for label in order:
        h = label2hash[label]
        target = ext_query(h)
        rec, resp = call_with_proof(authz, proof, jti, target)
        ok = isinstance(resp, dict) and "data" in resp and not resp.get("errors")
        if ok:
            executed.append(label)
        rec.update({"phase": "replay_persisted", "label": label, "executed": bool(ok)})
        records.append(rec)
        print(f"  replay {label:14} V={rec['verifier_decision']} http={rec['http_status']} executed={ok}")

    after = app_get("/_oplog")
    delta = [e["label"] for e in after["oplog"][len(before["oplog"]):]]
    summary = {
        "phase": "summary", "jti": jti,
        "distinct_executed": sorted(set(executed)),
        "resolution": len(set(executed)),
        "persisted_ops_available": order,
        "oplog_delta_labels": delta,
        "balance_before": before["balance"], "balance_after": after["balance"],
    }
    records.append(summary)
    print(f"  SUMMARY one proof drove {summary['resolution']} distinct persisted ops "
          f"{summary['distinct_executed']} balance {before['balance']}->{after['balance']}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
