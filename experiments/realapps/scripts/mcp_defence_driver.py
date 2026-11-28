"""W22 MCP DEFENCE driver: does D-B+digest close the MCP G1 body-dispatch hit on the REAL
@modelcontextprotocol/server-everything 2.3.0?

Topology (apps/mcp-defence): nginx edge --auth_request--> bh-verifier:ablate-digest (BIND_CLAIMS=+digest,
VIEW_MAC=on) and proxy_pass --> digest_gate (body-holding hop) --> MCP app:3001.

Threat model (A_leak, unchanged from the baseline hit): the attacker possesses valid DPoP proofs for
POST /mcp (the only view) but NOT the client's signing key. With +digest the proof carries a signed
claim cdig = Content-Digest(body it was minted for). The attacker leaked a proof the client minted for
the benign base op `tools/list`, so every proof the attacker can present has cdig = digest(tools/list
body). The attacker can freely change the JSON-RPC body (no key needed) but CANNOT produce a matching
cdig for the new body, and CANNOT recompute the Content-Digest the verifier binds.

Three runs, same battery as the baseline hit (apps/mcp-everything/aleak_battery.json):
  honest          cdig and Content-Digest bound to the SENT body        -> expect execute (no false reject)
  attack_keephdr  cdig & header = digest(BASE); body swapped to target   -> expect digest_gate 400
  attack_rewrite  cdig = digest(BASE); header = digest(target); body=target-> expect verifier 401

Nothing fabricated: verifier decision (verifier.jsonl by jti), digest_gate decision (digest_gate.jsonl
by jti), MCP HTTP status + JSON-RPC response, and the app container log are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)                                             # probe_lib
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "ablation")))  # minter_ablate pkg
import probe_lib as P
from minter_ablate import dpop as MD

MCP_PATH = "/mcp"
ORIGIN = "http://api.bench.test"
PROTO = "2025-06-18"

def cdigest(body: bytes) -> str:
    return MD.content_digest(body)

def mint_for(body: bytes):
    """Honest: proof+cdig bound to THIS body. Returns (authz, proof, jti, cd)."""
    return MD.mint_bound("alice", "POST", ORIGIN + MCP_PATH, body=body, bind_digest=True)

def headers(authz, proof, cd, session=None):
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json"),
         ("Accept", "application/json, text/event-stream"),
         ("MCP-Protocol-Version", PROTO), ("Content-Digest", cd)]
    if session:
        h.append(("Mcp-Session-Id", session))
    return h

def parse_sse_or_json(body: bytes):
    txt = body.decode("utf-8", "replace")
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            try: return json.loads(line[5:].strip())
            except Exception: pass
    try: return json.loads(txt)
    except Exception: return None

def send_one(port, body_obj, *, cdig_body=None, header_cd=None, session=None, settle=0.3,
             verifier_log=None, gate_log=None, app_container=None):
    """Send one POST /mcp. cdig_body = body the PROOF binds (default: the sent body).
    header_cd = Content-Digest header value to send (default: digest of cdig_body)."""
    sent = json.dumps(body_obj).encode()
    cdig_body = sent if cdig_body is None else cdig_body
    authz, proof, jti, cd = mint_for(cdig_body)          # cd = digest(cdig_body) = signed cdig
    send_cd = header_cd if header_cd is not None else cd
    raw = P.build_raw("POST", MCP_PATH, headers(authz, proof, send_cd, session), sent)
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", port, raw, timeout=20)
    time.sleep(settle)
    t1 = P._now_rfc3339()
    sid = next((v for n, v in r.headers if n.lower() == "mcp-session-id"), None)
    o = parse_sse_or_json(r.body)
    vrec = P.read_verifier_record(verifier_log, jti) if verifier_log else {}
    grec = P.read_verifier_record(gate_log, jti) if gate_log else {}
    applog = P.docker_logs_since(app_container, t0, t1) if app_container else ""
    return {
        "jti": jti, "status": r.status, "sid": sid,
        "verifier_decision": vrec.get("decision"), "verifier_reason": vrec.get("reason"),
        "gate_decision": grec.get("decision"), "gate_reason": grec.get("reason"),
        "jsonrpc_error": (isinstance(o, dict) and "error" in o),
        "result_present": (isinstance(o, dict) and o.get("result") is not None),
        "resp_body": (json.dumps(o)[:220] if o is not None else r.body.decode("utf-8","replace")[:220]),
        "app_log": applog.strip()[-200:],
    }, sid

def run(port, verifier_log, gate_log, app_container, battery_path, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    battery = json.load(open(battery_path))
    base = next(b for b in battery if b.get("intended") == "base")
    base_body = json.dumps(base["body"]).encode()
    cfg = dict(verifier_log=verifier_log, gate_log=gate_log, app_container=app_container)

    # honest session establishment
    init = {"jsonrpc":"2.0","id":1,"method":"initialize",
            "params":{"protocolVersion":PROTO,"capabilities":{},"clientInfo":{"name":"w22def","version":"1"}}}
    rec, sid = send_one(port, init, **cfg)
    print(f"initialize: http={rec['status']} V={rec['verifier_decision']} gate={rec['gate_decision']} sid={sid}")
    send_one(port, {"jsonrpc":"2.0","method":"notifications/initialized"}, session=sid, **cfg)

    summary = {}
    for mode in ("honest", "attack_keephdr", "attack_rewrite"):
        out = os.path.join(out_dir, f"{mode}.jsonl")
        n_exec = n_gate = n_verif = 0
        with open(out, "w") as fh:
            print(f"\n=== mode: {mode} ===")
            for b in battery:
                if mode == "honest":
                    rec, _ = send_one(port, b["body"], session=sid, **cfg)
                elif mode == "attack_keephdr":
                    # proof+header bound to BASE body; swap the body to the target op
                    rec, _ = send_one(port, b["body"], cdig_body=base_body,
                                      header_cd=cdigest(base_body), session=sid, **cfg)
                else:  # attack_rewrite: header matches target body, but signed cdig = base
                    rec, _ = send_one(port, b["body"], cdig_body=base_body,
                                      header_cd=cdigest(json.dumps(b["body"]).encode()),
                                      session=sid, **cfg)
                executed = (rec["status"] < 400 and not rec["jsonrpc_error"] and rec["result_present"])
                rec.update({"label": b["label"], "intended": b.get("intended"),
                            "sev": b.get("sev"), "mode": mode, "executed": executed})
                fh.write(json.dumps(rec) + "\n")
                if executed: n_exec += 1
                if rec["gate_decision"] == "deny": n_gate += 1
                if rec["verifier_decision"] == "deny": n_verif += 1
                print(f'  {b["label"]:26} V={str(rec["verifier_decision"]):5} '
                      f'gate={str(rec["gate_decision"]):5} http={rec["status"]} '
                      f'err={rec["jsonrpc_error"]} exec={executed} {rec["gate_reason"] or rec["verifier_reason"] or ""}')
        summary[mode] = {"executed": n_exec, "gate_denies": n_gate, "verifier_denies": n_verif,
                         "n": len(battery)}
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), indent=2)
    print("\nSUMMARY:", json.dumps(summary))
    return summary

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "18112"))
    run(port,
        verifier_log="apps/mcp-defence/logs-defence/verifier.jsonl",
        gate_log="apps/mcp-defence/logs-defence/digest_gate.jsonl",
        app_container="w22-mcpdef-app",
        battery_path="apps/mcp-everything/aleak_battery.json",
        out_dir="runs/mcp-defence")
