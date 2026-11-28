"""W22 anvil DEFENCE driver: does the +digest claim + body-holding digest_gate close the JSON-RPC
body-dispatch hit on the real anvil node (apps/anvil-defence)?

Same threat model and modes as mcp_defence_driver.py. The attacker holds proofs the client minted for
the benign base call eth_blockNumber (signed cdig = digest of that body) but not the client key.
  attack_keephdr  cdig & Content-Digest = digest(BASE), body swapped to the target method -> expect gate deny
  attack_rewrite  cdig = digest(BASE), Content-Digest = digest(target), body = target    -> expect verifier deny
  honest          cdig and Content-Digest bound to the SENT body                         -> expect execute
Attack modes run first on a fresh node; then an honest eth_getBalance checks that the attacker's
anvil_setBalance did NOT take effect; then the honest mode runs (and its setBalance must take effect).
anvil returns "result": null for successful admin calls, so success = a "result" member and no "error".
"""
from __future__ import annotations
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "ablation")))
import probe_lib as P
from minter_ablate import dpop as MD

PATH = "/"
ORIGIN = "http://api.bench.test"
VLOG = "apps/anvil-defence/logs-defence/verifier.jsonl"
GLOG = "apps/anvil-defence/logs-defence/digest_gate.jsonl"
ACCT = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"

def send(port, body_obj, *, cdig_body=None, header_cd=None):
    sent = json.dumps(body_obj).encode()
    cdig_body = sent if cdig_body is None else cdig_body
    authz, proof, jti, cd = MD.mint_bound("alice", "POST", ORIGIN + PATH, body=cdig_body, bind_digest=True)
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json"), ("Content-Digest", header_cd or cd)]
    r = P.send("127.0.0.1", port, P.build_raw("POST", PATH, h, sent), timeout=20)
    time.sleep(0.3)
    try: o = json.loads(r.body.decode("utf-8", "replace"))
    except Exception: o = None
    v = P.read_verifier_record(VLOG, jti); g = P.read_verifier_record(GLOG, jti)
    return {"jti": jti, "status": r.status,
            "verifier_decision": v.get("decision"), "verifier_reason": v.get("reason"),
            "gate_decision": g.get("decision"), "gate_reason": g.get("reason"),
            "jsonrpc_error": isinstance(o, dict) and "error" in o,
            "result_present": isinstance(o, dict) and "result" in o,
            "result": o.get("result") if isinstance(o, dict) else None,
            "resp_body": (json.dumps(o) if o is not None else r.body.decode("utf-8", "replace"))[:200]}

def balance(port):
    rec = send(port, {"jsonrpc": "2.0", "id": 900, "method": "eth_getBalance", "params": [ACCT, "latest"]})
    return rec["result"]

def run(port, battery_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    battery = json.load(open(battery_path))
    base_body = json.dumps(next(b for b in battery if b["intended"] == "base")["body"]).encode()
    summary = {"balance_before": balance(port)}
    for mode in ("attack_keephdr", "attack_rewrite", "honest"):
        if mode == "honest":
            summary["balance_after_attacks"] = balance(port)
        n_exec = n_gate = n_ver = 0
        with open(os.path.join(out_dir, f"{mode}.jsonl"), "w") as fh:
            print(f"=== {mode} ===")
            for b in battery:
                tgt = json.dumps(b["body"]).encode()
                if mode == "honest":
                    rec = send(port, b["body"])
                elif mode == "attack_keephdr":
                    rec = send(port, b["body"], cdig_body=base_body, header_cd=MD.content_digest(base_body))
                else:
                    rec = send(port, b["body"], cdig_body=base_body, header_cd=MD.content_digest(tgt))
                executed = rec["status"] < 400 and rec["result_present"] and not rec["jsonrpc_error"]
                rec.update({"label": b["label"], "intended": b["intended"], "sev": b.get("sev"),
                            "mode": mode, "executed": executed})
                fh.write(json.dumps(rec) + "\n")
                n_exec += executed; n_gate += rec["gate_decision"] == "deny"; n_ver += rec["verifier_decision"] == "deny"
                print(f'  {b["label"]:28} V={str(rec["verifier_decision"]):5} gate={str(rec["gate_decision"]):5} '
                      f'http={rec["status"]} exec={executed} {rec["gate_reason"] or rec["verifier_reason"] or ""}')
        summary[mode] = {"n": len(battery), "executed": n_exec, "gate_denies": n_gate, "verifier_denies": n_ver}
    summary["balance_after_honest"] = balance(port)
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), indent=2)
    print("SUMMARY:", json.dumps(summary))
    return summary

if __name__ == "__main__":
    run(int(os.environ.get("PORT", "18121")), "apps/anvil/aleak_battery.json",
        sys.argv[1] if len(sys.argv) > 1 else "runs/anvil-defence/base")
