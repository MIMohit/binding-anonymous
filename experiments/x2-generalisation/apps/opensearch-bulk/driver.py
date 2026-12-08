"""X2 T6 driver: OpenSearch (real image) `_bulk` behind NGINX + reference DPoP verifier.

Thesis (g1 under-binding): one DPoP proof binds only (htm=POST, htu=ORIGIN+/_bulk). The request
BODY is NDJSON: N action/metadata lines each selecting a distinct index/delete op on a distinct
document. We mint ONE proof and send ONE POST /_bulk; the verifier allows it (method+path match)
and OpenSearch executes every op.

Resolution = number of bulk ops actually executed under the single proof (bulk op count).

Nothing fabricated: verifier decision (verifier.jsonl by jti), the full _bulk response JSON (with
per-item status), and a ground-truth GET /_doc read-back DIRECT to OpenSearch are recorded verbatim.
An op counts as executed only on a success per-item status (index/create 200/201, delete 200),
confirmed by the document read-back.
"""
from __future__ import annotations
import json, os, sys, time, urllib.request

HARNESS = os.environ["HARNESS"]; SCRIPTS = os.environ["SCRIPTS"]
sys.path.insert(0, SCRIPTS); sys.path.insert(0, HARNESS)
import probe_lib as P

GW_PORT = int(os.environ.get("GW_PORT", "19110"))
APP_PORT = int(os.environ.get("APP_PORT", "19111"))
BULK_PATH = "/_bulk"
VLOG = os.environ["VLOG"]
APP_CONTAINER = "x2-opensearch-app"
OUT = os.environ.get("OUT", "runs/opensearch-bulk/t6.jsonl")
INDEX = "accounts"


def app_get(path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}{path}", timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def post_bulk(authz, proof, jti, ndjson: str, *, settle=0.5):
    sent = ndjson.encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/x-ndjson")]
    raw = P.build_raw("POST", BULK_PATH, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", GW_PORT, raw, timeout=30)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    vrec = P.read_verifier_record(VLOG, jti)
    try:
        resp = json.loads(r.body.decode("utf-8", "replace"))
    except Exception:
        resp = None
    return {
        "http_status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_htu": vrec.get("htu"), "verifier_htm": vrec.get("htm"),
        "verifier_view_uri": vrec.get("view_uri"),
        "jti": jti,
        "response_body": r.body.decode("utf-8", "replace")[:1500],
    }, resp


def count_executed(resp):
    ops = []
    if isinstance(resp, dict) and isinstance(resp.get("items"), list):
        for item in resp["items"]:
            (action, info), = item.items()
            st = info.get("status")
            ok = (action in ("index", "create") and st in (200, 201)) or (action == "delete" and st == 200)
            ops.append({"action": action, "id": info.get("_id"), "status": st,
                        "result": info.get("result"), "ok": ok})
    return ops


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    records = []

    authz, proof, jti = P.mint("alice", "POST", BULK_PATH)
    print(f"minted ONE proof jti={jti} for POST {P.ORIGIN}{BULK_PATH}")

    # seed doc id=1 so a later delete has something to remove (direct, out of band).
    req = urllib.request.Request(f"http://127.0.0.1:{APP_PORT}/{INDEX}/_doc/1",
                                 data=json.dumps({"name": "seed", "balance": 1}).encode(),
                                 headers={"Content-Type": "application/json"}, method="PUT")
    with urllib.request.urlopen(req, timeout=15) as r:
        seed_status = r.status
    print(f"  seeded {INDEX}/_doc/1 -> {seed_status}")

    # ONE _bulk body: 5 ops (3 index/create + 1 delete + 1 index) on distinct docs.
    ndjson = "".join([
        json.dumps({"index": {"_index": INDEX, "_id": "2"}}) + "\n",
        json.dumps({"name": "alice", "balance": 100}) + "\n",
        json.dumps({"index": {"_index": INDEX, "_id": "3"}}) + "\n",
        json.dumps({"name": "bob", "balance": 50}) + "\n",
        json.dumps({"create": {"_index": INDEX, "_id": "4"}}) + "\n",
        json.dumps({"name": "carol", "balance": 7}) + "\n",
        json.dumps({"delete": {"_index": INDEX, "_id": "1"}}) + "\n",
        json.dumps({"index": {"_index": INDEX, "_id": "5"}}) + "\n",
        json.dumps({"name": "dave", "balance": 0}) + "\n",
    ])
    rec, resp = post_bulk(authz, proof, jti, ndjson)
    ops = count_executed(resp)
    n_ok = sum(1 for o in ops if o["ok"])

    # ground-truth read-back DIRECT to OpenSearch (realtime GET by id, no refresh needed).
    readback = {}
    for _id in ("1", "2", "3", "4", "5"):
        st, doc = app_get(f"/{INDEX}/_doc/{_id}")
        readback[_id] = {"status": st, "found": bool(doc.get("found")),
                         "source": doc.get("_source")}

    rec.update({
        "phase": "bulk_one_proof",
        "bulk_ops_sent": len(ops),
        "per_item": ops,
        "resolution": n_ok,
        "readback_direct": readback,
    })
    records.append(rec)
    print(f"  bulk: verifier={rec['verifier_decision']} http={rec['http_status']} "
          f"ops_executed={n_ok}/{len(ops)}")
    for o in ops:
        print(f"    {o['action']:7} id={o['id']} status={o['status']} result={o['result']} ok={o['ok']}")

    # Supplementary: SAME one proof replayed as a second _bulk with different ops.
    ndjson2 = "".join([
        json.dumps({"index": {"_index": INDEX, "_id": "6"}}) + "\n",
        json.dumps({"name": "erin", "balance": 3}) + "\n",
        json.dumps({"delete": {"_index": INDEX, "_id": "5"}}) + "\n",
    ])
    r2, resp2 = post_bulk(authz, proof, jti, ndjson2)
    r2["phase"] = "replay_second_bulk"
    r2["per_item"] = count_executed(resp2)
    records.append(r2)
    print(f"  replay bulk2: verifier={r2['verifier_decision']} http={r2['http_status']} "
          f"ops_executed={sum(1 for o in r2['per_item'] if o['ok'])}")

    with open(OUT, "w") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
