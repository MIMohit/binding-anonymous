"""X4 robustness driver. One invocation = one (rig x transform x level). It:
  (1) for MCP, establishes a real `initialize` session by sending the handshake DIRECTLY to the gateway
      (bypassing the intermediary) so the session exists unperturbed -- the experiment measures what the
      body-holding hop does to OPERATION traffic, not to the handshake;
  (2) sends N>=200 HONEST base-operation calls THROUGH the body-rewriting intermediary and counts how
      many the hop (bind_gate) blocks  -> honest false-rejection rate + Wilson 95% CI;
  (3) replays the SAME-TOOL argument-swap attack (and, for completeness, a cross-tool attack) through the
      same intermediary and confirms the hop still BLOCKS it.
Every call records the verbatim verifier + bind_gate + proxy decisions keyed by jti. Nothing is hand-entered.

The canon_json / descriptor below are byte-identical to bind_gate.py (an honest g3 ACCEPT is itself the
cross-check: a disagreement would make the honest descriptor mismatch and be denied)."""
from __future__ import annotations
import base64, hashlib, json, math, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("BH_KEYS_DIR", os.path.abspath(os.path.join(HERE, "..", "..", "harness", "keys")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "realapps", "scripts")))   # probe_lib
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "ablation")))               # minter_ablate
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


def mint(path: str, bound_obj: dict, bound_body: bytes):
    at = MT.mint_access_token("alice")
    key = MK.client_key("alice")
    extra = {"sel": sel_claim(bound_obj), "opdesc": opdesc_claim(bound_obj),
             "cdig": content_digest(bound_body)}
    proof = MD.mint_proof(key, "POST", ORIGIN + path, at, claims_extra=extra)
    _, claims = MD.decode_unverified(proof)
    return f"DPoP {at}", proof, claims["jti"], extra["cdig"]


def send(port, path, sent_body: bytes, bound_obj, bound_body, *, session=None,
         vlog=None, glog=None, app_container=None, extra_headers=None, settle=0.05):
    authz, proof, jti, cd = mint(path, bound_obj, bound_body)
    h = [("Host", P.HOST), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json"), ("Content-Digest", cd)]
    if extra_headers:
        h += extra_headers
    if session:
        h.append(("Mcp-Session-Id", session))
    r = P.send("127.0.0.1", port, P.build_raw("POST", path, h, sent_body), timeout=20)
    if settle:
        time.sleep(settle)
    sid = next((v for n, v in r.headers if n.lower() == "mcp-session-id"), None)
    o = _parse(r.body)
    g = P.read_verifier_record(glog, jti) if glog else {}
    v = P.read_verifier_record(vlog, jti) if vlog else {}
    executed = r.status < 400 and isinstance(o, dict) and "result" in o and "error" not in o
    return {
        "jti": jti, "status": r.status, "sid": sid,
        "verifier_decision": v.get("decision"), "verifier_reason": v.get("reason"),
        "gate_decision": g.get("decision"), "gate_reason": g.get("reason"),
        "hop_body_sha256": g.get("body_sha256"), "client_body_sha256": hashlib.sha256(sent_body).hexdigest(),
        "bytes_changed": (g.get("body_sha256") is not None
                          and g.get("body_sha256") != hashlib.sha256(sent_body).hexdigest()),
        "executed": executed,
        "jsonrpc_error": isinstance(o, dict) and "error" in o,
        "resp_body": (json.dumps(o)[:200] if o is not None else r.body.decode("utf-8", "replace")[:200]),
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


def wilson(k: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d
    return (p, max(0.0, centre - half), min(1.0, centre + half))


def mcp_plan():
    base = {"jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "get-sum", "arguments": {"a": 2, "b": 3}}}
    crosstool = {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
                 "params": {"name": "get-env", "arguments": {}}}
    argswap = {"jsonrpc": "2.0", "id": 12, "method": "tools/call",
               "params": {"name": "get-sum", "arguments": {"a": 2, "b": 9}}}
    return {"path": "/mcp", "base": base, "crosstool": crosstool, "argswap": argswap, "mcp": True}


def anvil_plan():
    acct = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
    base = {"jsonrpc": "2.0", "id": 10, "method": "anvil_setBalance", "params": [acct, "0xdeadbeef"]}
    crosstool = {"jsonrpc": "2.0", "id": 11, "method": "anvil_setCode",
                 "params": ["0x0000000000000000000000000000000000000002", "0x6001"]}
    argswap = {"jsonrpc": "2.0", "id": 12, "method": "anvil_setBalance", "params": [acct, "0x00c0ffee"]}
    return {"path": "/", "base": base, "crosstool": crosstool, "argswap": argswap, "mcp": False}


PROTO = "2025-06-18"
MCP_ACCEPT = [("Accept", "application/json, text/event-stream"), ("MCP-Protocol-Version", PROTO)]


def run(rig, level, transform, port_proxy, port_gw, logdir, app_container, out_root,
        n_honest=200, n_attack=20):
    plan = mcp_plan() if rig == "mcp" else anvil_plan()
    path = plan["path"]
    vlog = os.path.join(logdir, "verifier.jsonl")
    glog = os.path.join(logdir, "bind_gate.jsonl")
    eh = MCP_ACCEPT if plan["mcp"] else None
    out_dir = os.path.join(out_root, rig, transform, level)
    os.makedirs(out_dir, exist_ok=True)

    # (1) establish the MCP session DIRECTLY against the gateway (unperturbed by the intermediary)
    session = None
    if plan["mcp"]:
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": PROTO, "capabilities": {},
                           "clientInfo": {"name": "x4", "version": "1"}}}
        ib = json.dumps(init).encode()
        rec, session = send(port_gw, path, ib, init, ib, extra_headers=eh,
                            vlog=vlog, glog=glog, settle=0.2)
        print(f"  [init @gw:{port_gw}] http={rec['status']} V={rec['verifier_decision']} "
              f"gate={rec['gate_decision']} sid={session}")
        nb = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        nbb = json.dumps(nb).encode()
        send(port_gw, path, nbb, nb, nbb, session=session, extra_headers=eh,
             vlog=vlog, glog=glog, settle=0.1)

    base = plan["base"]
    base_body = json.dumps(base).encode()

    # (2) HONEST false-rejection: N legitimate base calls THROUGH the intermediary (port_proxy)
    blocked = 0
    executed = 0
    bytes_changed = 0
    reasons = {}
    with open(os.path.join(out_dir, "honest.jsonl"), "w") as fh:
        for i in range(n_honest):
            rec, _ = send(port_proxy, path, base_body, base, base_body, session=session,
                          extra_headers=eh, vlog=vlog, glog=glog, settle=0.0)
            is_block = rec["gate_decision"] == "deny"
            blocked += 1 if is_block else 0
            executed += 1 if rec["executed"] else 0
            bytes_changed += 1 if rec.get("bytes_changed") else 0
            if is_block:
                reasons[rec["gate_reason"]] = reasons.get(rec["gate_reason"], 0) + 1
            rec.update({"rig": rig, "transform": transform, "level": level, "case": "honest", "i": i})
            fh.write(json.dumps(rec) + "\n")
    p, lo, hi = wilson(blocked, n_honest)
    print(f"  honest   n={n_honest} hop-blocked={blocked} FRR={p:.3f} "
          f"[{lo:.3f},{hi:.3f}] executed={executed} bytes_changed={bytes_changed} reasons={reasons}")

    # (3) SECURITY: replay the same-tool argument-swap (and cross-tool) attack through the intermediary
    attacks = {}
    with open(os.path.join(out_dir, "attack.jsonl"), "w") as fh:
        for aname in ("argswap", "crosstool"):
            abody = json.dumps(plan[aname]).encode()
            ab, ax = 0, 0
            arec_sample = None
            for i in range(n_attack):
                rec, _ = send(port_proxy, path, abody, base, base_body, session=session,
                              extra_headers=eh, vlog=vlog, glog=glog, settle=0.0)
                if rec["gate_decision"] == "deny":
                    ab += 1
                if rec["executed"]:
                    ax += 1
                rec.update({"rig": rig, "transform": transform, "level": level, "case": aname, "i": i})
                fh.write(json.dumps(rec) + "\n")
                arec_sample = arec_sample or rec
            attacks[aname] = {"n": n_attack, "hop_blocked": ab, "executed": ax,
                              "all_blocked": ab == n_attack and ax == 0,
                              "sample_gate_reason": arec_sample["gate_reason"] if arec_sample else None}
            print(f"  attack:{aname:9} n={n_attack} hop-blocked={ab} executed={ax} "
                  f"reason={attacks[aname]['sample_gate_reason']}")

    summary = {
        "rig": rig, "level": level, "transform": transform,
        "honest": {"n": n_honest, "hop_blocked": blocked, "executed": executed,
                   "bytes_changed": bytes_changed,
                   "frr": p, "frr_ci95": [lo, hi], "block_reasons": reasons},
        "attacks": attacks,
        "security_preserved": all(a["all_blocked"] for a in attacks.values()),
    }
    json.dump(summary, open(os.path.join(out_dir, "summary.json"), "w"), indent=2)
    return summary


if __name__ == "__main__":
    rig = sys.argv[1]          # mcp | anvil
    level = sys.argv[2]        # g3 | g4
    transform = sys.argv[3]    # meta | reserialize | trace
    port_proxy = int(sys.argv[4])
    port_gw = int(sys.argv[5])
    logdir = sys.argv[6]
    app_container = sys.argv[7]
    out_root = sys.argv[8] if len(sys.argv) > 8 else os.path.join(HERE, "runs")
    n_honest = int(os.environ.get("N_HONEST", "200"))
    n_attack = int(os.environ.get("N_ATTACK", "20"))
    print(f"=== {rig} / {transform} / {level} (proxy:{port_proxy} gw:{port_gw}) ===")
    run(rig, level, transform, port_proxy, port_gw, logdir, app_container, out_root, n_honest, n_attack)
