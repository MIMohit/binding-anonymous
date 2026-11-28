"""W22 real-app A_leak driver for a single-endpoint JSON-RPC server (anvil / Ethereum).

Thesis instance (G1 under-binding): every JSON-RPC call is one POST to the root endpoint. A DPoP
proof binds only (htm=POST, htu=ORIGIN+/); the request BODY (`method`) selects the operation. So one
leaked proof the client minted for a benign read (eth_blockNumber) is accepted by the verifier for
ANY method, and the body chooses what runs. Oracle = the node's own JSON-RPC response (result vs
error) and, for state-mutating methods, a confirmation read.

Nothing fabricated: verifier decision (verifier.jsonl by jti), the JSON-RPC response, the confirmation
read, and the app container log are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probe_lib as P

RPC_PATH = "/"

def send_rpc(port, body_obj, *, settle=0.3, verifier_log=None, app_container=None):
    authz, proof, jti = P.mint("alice", "POST", RPC_PATH)          # proof bound to POST ORIGIN+/
    sent = json.dumps(body_obj).encode()
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json")]
    raw = P.build_raw("POST", RPC_PATH, h, sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", port, raw, timeout=20)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    try: o = json.loads(r.body.decode("utf-8","replace"))
    except Exception: o = None
    vrec = P.read_verifier_record(verifier_log, jti) if verifier_log else {}
    applog = P.docker_logs_since(app_container, t0, t1) if app_container else ""
    return {
        "jti": jti, "status": r.status,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "verifier_view_uri": vrec.get("view_uri"),
        "jsonrpc_error": (isinstance(o,dict) and "error" in o),
        "result_present": (isinstance(o,dict) and "result" in o),
        "result": (o.get("result") if isinstance(o,dict) else None),
        "error": (o.get("error") if isinstance(o,dict) else None),
        "app_log": applog.strip()[-160:],
    }, o

def run(port, verifier_log, app_container, battery_path, out_path):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    battery = json.load(open(battery_path))
    recs = []; n_hit = 0
    with open(out_path, "w") as fh:
        for b in battery:
            rec, o = send_rpc(port, b["body"], verifier_log=verifier_log, app_container=app_container)
            confirmed = None
            if b.get("confirm"):
                c = b["confirm"]
                crec, co = send_rpc(port, {"jsonrpc":"2.0","id":999,"method":c["method"],"params":c.get("params",[])},
                                    verifier_log=verifier_log, app_container=app_container)
                got = co.get("result") if isinstance(co,dict) else None
                confirmed = (str(got).lower() == str(c["expect"]).lower())
                rec["confirm_method"] = c["method"]; rec["confirm_got"] = got; rec["confirm_ok"] = confirmed
            executed = (rec["status"] < 400 and not rec["jsonrpc_error"] and rec["verifier_decision"]=="allow"
                        and rec["result_present"])
            is_attack = b.get("intended") == "attack"
            hit = executed and is_attack
            rec.update({"label": b["label"], "intended": b.get("intended"), "sev": b.get("sev"),
                        "method": b["body"]["method"], "executed": executed, "hit": hit})
            fh.write(json.dumps(rec) + "\n"); recs.append(rec)
            if hit: n_hit += 1
            tag = "HIT" if hit else ""
            extra = f" confirm={confirmed}" if confirmed is not None else ""
            print(f'  {b["label"]:28} V={str(rec["verifier_decision"]):5} http={rec["status"]} '
                  f'err={rec["jsonrpc_error"]} exec={executed} {tag}{extra}')
    print(f"ATTACK HITS: {n_hit}/{sum(1 for b in battery if b.get('intended')=='attack')}")
    return recs, n_hit

if __name__ == "__main__":
    port = int(os.environ.get("PORT","18120"))
    out = sys.argv[1] if len(sys.argv)>1 else "runs/anvil/aleak.jsonl"
    run(port, "apps/anvil/logs-anvil/verifier.jsonl", "w22-anvil-app",
        "apps/anvil/aleak_battery.json", out)
