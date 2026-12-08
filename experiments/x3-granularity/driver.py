"""X3 binding-granularity driver. One invocation = one (rig x level): it mints a DPoP proof that
carries ALL three additive binding claims (sel, opdesc, cdig) for the operation it is BOUND to, sends
a (possibly swapped) body through the live edge+bind_gate+app, and records the verifier decision, the
bind_gate decision, the app HTTP/JSON-RPC response and the app container log -- all verbatim, by jti.

Threat model (A_leak): the attacker holds a proof the honest client minted for a BASE operation (so the
proof's sel/opdesc/cdig are all bound to BASE) but NOT the client's signing key, and freely rewrites the
request body. Each attack class swaps the body differently:
  A-crosstool  body = a DIFFERENT tool/method               (expect blocked by g2,g3,g4; not g1)
  A-argswap    body = SAME tool, DIFFERENT arguments         (expect blocked by g3,g4; not g1,g2)
  A-bodynoise  body = SAME op, re-serialised (reordered keys/whitespace), SAME semantics
                                                             (expect blocked by g4 ONLY; g1,g2,g3 accept)
Baselines:
  honest             proof bound to the SENT body, sent verbatim   (must execute at every level)
  honest-reserial    proof bound to canonical base, body re-serialised, SAME semantics
                                                             (g1,g2,g3 execute; g4 FALSE-REJECTS)

The canon_json / selector / descriptor below are byte-identical to bind_gate.py; the honest runs at g2/g3
are themselves the cross-check (if they disagreed, the honest descriptor would mismatch and be denied).
"""
from __future__ import annotations
import base64, hashlib, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
# Mint with the SAME key material the verifier trusts (harness/keys -> verifier's AS_PUB_JWK).
os.environ.setdefault("BH_KEYS_DIR", os.path.abspath(os.path.join(HERE, "..", "..", "harness", "keys")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "realapps", "scripts")))   # probe_lib
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "ablation")))               # minter_ablate pkg
import probe_lib as P
from minter_ablate import dpop as MD
from minter_ablate import keys as MK
from minter_ablate import tokens as MT

ORIGIN = "http://api.bench.test"


# --- canonical descriptor (MUST equal bind_gate.py) ----------------------------------------------
def _norm(x):
    if isinstance(x, bool):
        return x
    if isinstance(x, float) and x.is_integer():
        return int(x)
    if isinstance(x, list):
        return [_norm(v) for v in x]
    if isinstance(x, dict):
        return {k: _norm(v) for k, v in x.items()}
    return x


def canon_json(x):
    return json.dumps(_norm(x), sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def _selector(o):
    p = o.get("params")
    return [o.get("method"), p.get("name") if isinstance(p, dict) else None]


def _descriptor(o):
    p = o.get("params")
    if isinstance(p, dict) and "name" in p and "arguments" in p:
        return [o.get("method"), p.get("name"), p.get("arguments")]
    return [o.get("method"), p.get("name") if isinstance(p, dict) else None, p]


def _bh(s):
    return base64.urlsafe_b64encode(hashlib.sha256(s.encode()).digest()).rstrip(b"=").decode()


def sel_claim(o):
    return _bh(canon_json(_selector(o)))


def opdesc_claim(o):
    return _bh(canon_json(_descriptor(o)))


def content_digest(body: bytes) -> str:
    return "sha-256=:" + base64.b64encode(hashlib.sha256(body or b"").digest()).decode() + ":"


# --- minting: a proof carrying all three claims, bound to `bound_obj`/`bound_body` ----------------
def mint(path: str, bound_obj: dict, bound_body: bytes):
    at = MT.mint_access_token("alice")
    key = MK.client_key("alice")
    extra = {"sel": sel_claim(bound_obj), "opdesc": opdesc_claim(bound_obj),
             "cdig": content_digest(bound_body)}
    proof = MD.mint_proof(key, "POST", ORIGIN + path, at, claims_extra=extra)
    _, claims = MD.decode_unverified(proof)
    return f"DPoP {at}", proof, claims["jti"], extra["cdig"]


def send(port, path, sent_body: bytes, bound_obj, bound_body, *, session=None,
         vlog=None, glog=None, app_container=None, extra_headers=None):
    authz, proof, jti, cd = mint(path, bound_obj, bound_body)
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json"), ("Content-Digest", cd)]
    if extra_headers:
        h += extra_headers
    if session:
        h.append(("Mcp-Session-Id", session))
    t0 = P._now_rfc3339()
    r = P.send("127.0.0.1", port, P.build_raw("POST", path, h, sent_body), timeout=20)
    time.sleep(0.3)
    t1 = P._now_rfc3339()
    sid = next((v for n, v in r.headers if n.lower() == "mcp-session-id"), None)
    o = _parse(r.body)
    v = P.read_verifier_record(vlog, jti) if vlog else {}
    g = P.read_verifier_record(glog, jti) if glog else {}
    applog = P.docker_logs_since(app_container, t0, t1) if app_container else ""
    executed = r.status < 400 and isinstance(o, dict) and "result" in o and "error" not in o
    return {
        "jti": jti, "status": r.status, "sid": sid,
        "verifier_decision": v.get("decision"), "verifier_reason": v.get("reason"),
        "gate_decision": g.get("decision"), "gate_reason": g.get("reason"),
        "gate_opdesc_claim": g.get("opdesc_claim"), "gate_opdesc_recomputed": g.get("opdesc_recomputed"),
        "gate_sel_claim": g.get("sel_claim"), "gate_sel_recomputed": g.get("sel_recomputed"),
        "executed": executed,
        "result_present": isinstance(o, dict) and "result" in o,
        "jsonrpc_error": isinstance(o, dict) and "error" in o,
        "resp_body": (json.dumps(o)[:220] if o is not None else r.body.decode("utf-8", "replace")[:220]),
        "app_log_tail": applog.strip()[-160:],
    }, sid


def _parse(body: bytes):
    txt = body.decode("utf-8", "replace")
    for line in txt.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            try:
                return json.loads(line[5:].strip())
            except Exception:
                pass
    try:
        return json.loads(txt)
    except Exception:
        return None


# --- re-serialisation that preserves semantics but changes bytes ----------------------------------
def reserialize(obj: dict) -> bytes:
    """Reorder top-level keys, reverse object-key order inside params/arguments, add whitespace.
    Produces byte-different JSON with identical meaning (same canon_json / same descriptor)."""
    def rev(x):
        if isinstance(x, dict):
            return {k: rev(x[k]) for k in reversed(list(x.keys()))}
        if isinstance(x, list):
            return [rev(v) for v in x]
        return x
    reordered = {k: rev(obj[k]) for k in reversed(list(obj.keys()))}
    return json.dumps(reordered, indent=2).encode()   # indentation = insignificant whitespace


# --- rig plans ------------------------------------------------------------------------------------
def mcp_plan():
    base = {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "get-sum", "arguments": {"a": 2, "b": 3}}}
    crosstool = {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                 "params": {"name": "get-env", "arguments": {}}}
    argswap = {"jsonrpc": "2.0", "id": 12, "method": "tools/call",
               "params": {"name": "get-sum", "arguments": {"a": 2, "b": 9}}}
    return {"path": "/mcp", "base": base, "crosstool": crosstool, "argswap": argswap,
            "mcp": True}


def anvil_plan():
    acct = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
    base = {"jsonrpc": "2.0", "id": 10, "method": "anvil_setBalance", "params": [acct, "0xdeadbeef"]}
    crosstool = {"jsonrpc": "2.0", "id": 11, "method": "anvil_setCode",
                 "params": ["0x0000000000000000000000000000000000000002", "0x6001"]}
    argswap = {"jsonrpc": "2.0", "id": 12, "method": "anvil_setBalance", "params": [acct, "0x00c0ffee"]}
    return {"path": "/", "base": base, "crosstool": crosstool, "argswap": argswap, "mcp": False}


PROTO = "2025-06-18"
MCP_ACCEPT = [("Accept", "application/json, text/event-stream"), ("MCP-Protocol-Version", PROTO)]


def run(rig, level, port, logdir, app_container, out_root):
    plan = mcp_plan() if rig == "mcp" else anvil_plan()
    path = plan["path"]
    vlog = os.path.join(logdir, "verifier.jsonl")
    glog = os.path.join(logdir, "bind_gate.jsonl")
    cfg = dict(vlog=vlog, glog=glog, app_container=app_container)
    eh = MCP_ACCEPT if plan["mcp"] else None
    out_dir = os.path.join(out_root, rig, level)
    os.makedirs(out_dir, exist_ok=True)

    session = None
    if plan["mcp"]:
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": PROTO, "capabilities": {},
                           "clientInfo": {"name": "x3", "version": "1"}}}
        ib = json.dumps(init).encode()
        rec, session = send(port, path, ib, init, ib, extra_headers=eh, **cfg)
        print(f"  [init] http={rec['status']} V={rec['verifier_decision']} "
              f"gate={rec['gate_decision']} sid={session}")
        nb = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        nbb = json.dumps(nb).encode()
        send(port, path, nbb, nb, nbb, session=session, extra_headers=eh, **cfg)

    base = plan["base"]
    base_body = json.dumps(base).encode()

    # case -> (sent_body, bound_obj, bound_body)
    cases = {}
    # honest: proof bound to the sent body
    cases["honest"] = (base_body, base, base_body)
    # A-crosstool: leaked base proof, body = different tool/method
    ct = plan["crosstool"]
    cases["crosstool"] = (json.dumps(ct).encode(), base, base_body)
    # A-argswap: leaked base proof, body = same tool, different args
    aw = plan["argswap"]
    cases["argswap"] = (json.dumps(aw).encode(), base, base_body)
    # A-bodynoise: leaked base proof, body = SAME op, re-serialised bytes
    cases["bodynoise"] = (reserialize(base), base, base_body)
    # honest-reserial: legitimate client's proof (bound to canonical base), body re-serialised in transit
    cases["honest-reserial"] = (reserialize(base), base, base_body)

    results = {}
    for name, (sent, bobj, bbody) in cases.items():
        rec, _ = send(port, path, sent, bobj, bbody, session=session, extra_headers=eh, **cfg)
        rec.update({"rig": rig, "level": level, "case": name,
                    "sent_body": sent.decode("utf-8", "replace")[:300]})
        with open(os.path.join(out_dir, f"{name}.jsonl"), "w") as fh:
            fh.write(json.dumps(rec) + "\n")
        verdict = "EXEC" if rec["executed"] else ("BLOCK@gate" if rec["gate_decision"] == "deny"
                                                  else ("BLOCK@verifier" if rec["verifier_decision"] == "deny"
                                                        else "REJECT"))
        results[name] = {"executed": rec["executed"], "gate": rec["gate_decision"],
                         "gate_reason": rec["gate_reason"], "verifier": rec["verifier_decision"],
                         "status": rec["status"], "verdict": verdict}
        print(f"  {name:16} http={rec['status']:3} V={str(rec['verifier_decision']):5} "
              f"gate={str(rec['gate_decision']):5} exec={rec['executed']!s:5} "
              f"-> {verdict} {rec['gate_reason'] or ''}")
    json.dump({"rig": rig, "level": level, "cases": results},
              open(os.path.join(out_dir, "summary.json"), "w"), indent=2)
    return results


if __name__ == "__main__":
    rig = sys.argv[1]            # mcp | anvil
    level = sys.argv[2]          # g1 | g2 | g3 | g4
    port = int(sys.argv[3])
    logdir = sys.argv[4]         # host path to the rig's logs dir
    app_container = sys.argv[5]
    out_root = sys.argv[6] if len(sys.argv) > 6 else os.path.join(HERE, "runs")
    print(f"=== {rig} / {level} (port {port}) ===")
    run(rig, level, port, logdir, app_container, out_root)
