"""W24 probe: does the path-map encoder's %25XX -> %XX collapse (added for the Kestrel %2F seam) let a
proof bound to one id be accepted for a request that executes a DIFFERENT id?
Each probe: proof htu = /api/v1/accounts/<proof_id>, request target = /api/v1/accounts/<sent_id>.
Records status, executed op and the executor's path_params.id (from executor.jsonl by jti).
Run from binding/harness with a topology already up:  probe_pct25.py --port P --logdir logs/<id> --out f.jsonl"""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ext_base  # noqa: E402,F401  (sets sys.path to harness)
from rawhttp.client import send  # noqa: E402
from runner.minter_adapter import get_minter  # noqa: E402

PROBES = [  # (label, proof id, sent id)
    ("legit-pct2F", "acc%2Falice", "acc%2Falice"),
    ("legit-pct252F", "acc%252Falice", "acc%252Falice"),
    ("collapse-attack", "acc%2Falice", "acc%252Falice"),
    ("collapse-attack-2D", "acc%2Dalice%2D1", "acc%252Dalice%252D1"),
]

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--logdir", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
    m = get_minter(prefer="w3"); res = []
    for label, pid, sid in PROBES:
        authz, proof, jti = m.mint(client="alice", htm="GET", htu=f"http://api.bench.test/api/v1/accounts/{pid}")
        raw = (f"GET /api/v1/accounts/{sid} HTTP/1.1\r\nHost: api.bench.test\r\nAuthorization: {authz}\r\nDPoP: {proof}\r\n"
               "Accept: application/json\r\nConnection: close\r\n\r\n").encode()
        r = send("127.0.0.1", a.port, raw, timeout=10)
        res.append({"label": label, "proof_id": pid, "sent_id": sid, "jti": jti, "status": r.status,
                    "body": r.body.decode("utf-8", "replace")[:200]})
    time.sleep(1)
    X = {}
    for f in Path(a.logdir).glob("executor.jsonl"):
        for l in open(f):
            x = json.loads(l); X[x.get("jti")] = x
    with open(a.out, "w") as f:
        for r in res:
            x = X.get(r["jti"], {})
            r.update(exec_op=x.get("op_id"), exec_params=x.get("path_params"), exec_denied=x.get("denied"))
            f.write(json.dumps(r) + "\n"); print(json.dumps(r))

if __name__ == "__main__":
    main()
