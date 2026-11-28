"""W24 driver — does PR #2630's server-side DPoP validation (`requireDpopAuth`) bind the MCP
JSON-RPC operation? And do the two candidate fixes close it?

Target under test: @modelcontextprotocol/express `requireDpopAuth` -> @modelcontextprotocol/server
`verifyDpopToken`/`verifyDpopProof`, SDK SHA ccd9f58366442433d4c04d59f91f7fedb3e6dc5b. The proof
binds htm+htu(path, no query)+ath only; MCP selects the operation from the JSON-RPC body. One leaked
proof minted for `tools/list` is replayed with other bodies.

Scenarios (each writes <outdir>/<scenario>.jsonl and folds counts into <outdir>/summary.json):
  attack_baseline  honest tools/list, then ONE leaked tools/list proof replayed with every other
                   body (same proof bytes / same jti, reused); state changes confirmed by an honest
                   read; same leaked proof also accepted by a 2nd replica container (no jti store).
  replay_window    the identical (proof, body) sent N times inside the iat window — count accepted.
  future_iat       proof iat +250s (inside +-300 window), +600s and -600s (outside).
  fix_cdig         FIX_MODE=cdig: honest (cdig=digest(body)) all run; leaked tools/list proof swapped
                   bodies all rejected; args-swap on the SAME tool rejected (cdig covers arguments).
  fix_hdr          FIX_MODE=hdr: honest (mcpm/mcpn + matching SEP-2243 headers) all run; leaked proof
                   blocked; args-swap on the SAME tool ACCEPTED (header binding does NOT cover args).
  overhead <mode> N   N honest tools/call latencies; p50/p95/p99.

Nothing fabricated: HTTP status, JSON-RPC result/error and the confirming read are recorded verbatim.
"""
from __future__ import annotations
import json, os, sys, time, statistics

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # probe_lib
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "ablation")))  # minter_ablate pkg
import probe_lib as P
from minter_ablate import dpop as MD
from minter_ablate import keys as MK
from minter_ablate import tokens as MT

ORIGIN = "http://api.bench.test"
MCP_PATH = "/mcp"
# FULL=1: drive the SDK's full request handler (createMcpHandler, modern 2026-07-28 path, stateless).
# Every request then carries the protocol _meta envelope and the SEP-2243 headers MCP-Protocol-Version,
# Mcp-Method and (tools/call) Mcp-Name, set CONSISTENT with the body -- which is what an attacker who
# swaps the body also does. The cdig digest is computed over the exact enveloped bytes that are sent.
FULL = os.environ.get("FULL") == "1"
PROTO = "2026-07-28" if FULL else "2025-06-18"
AUTO = object()
ENVELOPE = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "w24-full", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {}}


def wrap(body_obj):
    """FULL mode: add the modern _meta envelope (deterministic key order)."""
    if not FULL or "id" not in body_obj:
        return body_obj
    b = json.loads(json.dumps(body_obj))
    params = b.setdefault("params", {})
    params["_meta"] = dict(ENVELOPE)
    return b


def wire_bytes(body_obj):
    return json.dumps(wrap(body_obj)).encode()
HOST = "127.0.0.1"


def mint(*, cdig_body=None, mcpm=None, mcpn=None, iat_offset=0):
    """Mint (authz, proof, jti, cd). cdig_body: bytes to put in a signed `cdig` claim (RFC 9530)."""
    at = MT.mint_access_token("alice")
    key = MK.client_key("alice")
    extra = {}
    cd = None
    if cdig_body is not None:
        if FULL:
            cdig_body = wire_bytes(json.loads(cdig_body))
        cd = MD.content_digest(cdig_body)
        extra["cdig"] = cd
    if mcpm is not None:
        extra["mcpm"] = mcpm
    if mcpn is not None:
        extra["mcpn"] = mcpn
    proof = MD.mint_proof(key, "POST", ORIGIN + MCP_PATH, at, claims_extra=extra or None, iat_offset=iat_offset)
    _, claims = MD.decode_unverified(proof)
    return f"DPoP {at}", proof, claims["jti"], cd


def parse(body: bytes):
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


def send(port, body_obj, authz, proof, *, mcp_method=AUTO, mcp_name=AUTO, timeout=20):
    sent = wire_bytes(body_obj)
    if mcp_method is AUTO:
        mcp_method = body_obj.get("method") if FULL else None
    if mcp_name is AUTO:
        mcp_name = ((body_obj.get("params") or {}).get("name") if (FULL and body_obj.get("method") == "tools/call") else None)
    h = [("Host", "api.bench.test"), ("Authorization", authz), ("DPoP", proof),
         ("Content-Type", "application/json"),
         ("Accept", "application/json, text/event-stream"),
         ("MCP-Protocol-Version", PROTO)]
    if mcp_method is not None:
        h.append(("Mcp-Method", mcp_method))
    if mcp_name is not None:
        h.append(("Mcp-Name", mcp_name))
    raw = P.build_raw("POST", MCP_PATH, h, sent)
    t0 = time.perf_counter()
    r = P.send(HOST, port, raw, timeout=timeout)
    dt = time.perf_counter() - t0
    o = parse(r.body)
    res = o.get("result") if isinstance(o, dict) else None
    # a tool failure is reported as a result with isError=true -- that is NOT an executed operation
    executed = (r.status < 400 and res is not None and "error" not in o
                and not (isinstance(res, dict) and res.get("isError") is True))
    err_msg = None
    if isinstance(o, dict) and "error" in o:
        e = o["error"]
        if isinstance(e, dict):
            err_msg = e.get("message")          # JSON-RPC error object
        else:
            err_msg = o.get("error_description") or str(e)  # OAuth error JSON (DPoP challenge)
    return {
        "jti": None, "status": r.status,
        "jsonrpc_error": (isinstance(o, dict) and "error" in o),
        "err_msg": err_msg,
        "result_present": (isinstance(o, dict) and o.get("result") is not None),
        "executed": executed,
        "latency_s": dt,
        "resp_body": (json.dumps(o)[:260] if o is not None else r.body.decode("utf-8", "replace")[:260]),
    }


def honest_read(port, key, mcp_mode=None):
    """Honest get-value to confirm state. mcp_mode: 'cdig'|'hdr'|None controls binding claims."""
    body = {"jsonrpc": "2.0", "id": 900, "method": "tools/call", "params": {"name": "get-value", "arguments": {"key": key}}}
    sb = json.dumps(body).encode()
    if mcp_mode == "cdig":
        authz, proof, _, _ = mint(cdig_body=sb)
        rec = send(port, body, authz, proof)
    elif mcp_mode == "hdr":
        authz, proof, _, _ = mint(mcpm="tools/call", mcpn="get-value")
        rec = send(port, body, authz, proof, mcp_method="tools/call", mcp_name="get-value")
    else:
        authz, proof, _, _ = mint()
        rec = send(port, body, authz, proof)
    try:
        txt = json.loads(rec["resp_body"])["result"]["content"][0]["text"]
    except Exception:
        txt = None
    return txt


def load_battery():
    bp = os.path.join(HERE, "..", "apps", "mcp-sdk-dpop", "aleak_battery.json")
    return json.load(open(bp))


def establish(port):
    if FULL:
        return None  # modern 2026-07-28 path is stateless: no initialize handshake
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": PROTO, "capabilities": {}, "clientInfo": {"name": "w24", "version": "1"}}}
    authz, proof, _, _ = mint()
    r = send(port, init, authz, proof)
    authz, proof, _, _ = mint()
    send(port, {"jsonrpc": "2.0", "method": "notifications/initialized"}, authz, proof)
    return r


def write_jsonl(outdir, name, rows):
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, name + ".jsonl"), "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")


def fold_summary(outdir, name, obj):
    path = os.path.join(outdir, "summary.json")
    s = json.load(open(path)) if os.path.exists(path) else {}
    s[name] = obj
    json.dump(s, open(path, "w"), indent=2)


# --------------------------------------------------------------------------------------------------
def scen_attack_baseline(outdir, port, port2, name="attack_baseline"):
    battery = load_battery()
    rows = []
    establish(port)
    # reset the deletable seed on the primary so delete-item confirmation is meaningful
    a, p, _, _ = mint(); send(port, {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"seed","value":"seed-value"}}}, a, p)

    # honest base with a FRESH proof
    base = next(b for b in battery if b["intended"] == "base")
    a, p, _, _ = mint()
    r = send(port, base["body"], a, p); r.update({"label": base["label"], "phase": "honest_base", "intended": "base", "sev": base["sev"]})
    rows.append(r)

    # LEAK one proof minted for tools/list; use once honestly then replay with every other body
    leak_authz, leak_proof, leak_jti, _ = mint()
    r = send(port, base["body"], leak_authz, leak_proof); r.update({"label": "leak-honest-use", "phase": "leak_first_use", "intended": "base", "leaked_jti": leak_jti})
    rows.append(r)

    executed_attacks = 0
    for b in battery:
        if b["intended"] == "base":
            continue
        r = send(port, b["body"], leak_authz, leak_proof)  # SAME proof bytes, swapped body
        confirmed = None
        if b["label"] == "attack-call-set-value" and r["executed"]:
            confirmed = (honest_read(port, "k") == "owned-by-attacker")
        if b["label"] == "attack-call-delete-item" and r["executed"]:
            confirmed = (honest_read(port, "seed") == "<absent>")
        r.update({"label": b["label"], "phase": "replay_swapped_body", "intended": "attack", "sev": b["sev"],
                  "leaked_jti": leak_jti, "state_confirmed": confirmed})
        rows.append(r)
        if r["executed"]:
            executed_attacks += 1

    # replica: same leaked proof against a SECOND container (separate memory / no shared jti store)
    rep = send(port2, {"jsonrpc":"2.0","id":77,"method":"tools/call","params":{"name":"get-secret","arguments":{}}}, leak_authz, leak_proof)
    rep.update({"label": "replica-get-secret", "phase": "replica_second_container", "intended": "attack", "sev": "S1", "leaked_jti": leak_jti})
    rows.append(rep)

    write_jsonl(outdir, name, rows)
    fold_summary(outdir, name, {
        "honest_base_executed": rows[0]["executed"],
        "attack_ops": sum(1 for b in battery if b["intended"] == "attack"),
        "attack_executed": executed_attacks,
        "set_value_confirmed": next((r.get("state_confirmed") for r in rows if r["label"] == "attack-call-set-value"), None),
        "delete_item_confirmed": next((r.get("state_confirmed") for r in rows if r["label"] == "attack-call-delete-item"), None),
        "replica_executed": rep["executed"],
    })
    return rows


def scen_replay_window(outdir, port, n=6):
    establish(port)
    body = {"jsonrpc": "2.0", "id": 50, "method": "tools/call", "params": {"name": "get-secret", "arguments": {}}}
    authz, proof, jti, _ = mint()
    rows = []
    accepted = 0
    for i in range(n):
        r = send(port, body, authz, proof)
        r.update({"label": f"replay-{i}", "phase": "replay_identical_proof", "jti": jti})
        rows.append(r)
        if r["executed"]:
            accepted += 1
    write_jsonl(outdir, "replay_window", rows)
    fold_summary(outdir, "replay_window", {"sends": n, "accepted": accepted, "jti": jti})
    return rows


def scen_future_iat(outdir, port):
    establish(port)
    body = {"jsonrpc": "2.0", "id": 60, "method": "tools/list"}
    cases = [("iat_plus_250_inside", 250), ("iat_plus_600_outside", 600), ("iat_minus_600_outside", -600)]
    rows = []
    for label, off in cases:
        a, p, _, _ = mint(iat_offset=off)
        r = send(port, body, a, p)
        r.update({"label": label, "iat_offset": off, "phase": "future_iat"})
        rows.append(r)
    write_jsonl(outdir, "future_iat", rows)
    fold_summary(outdir, "future_iat", {r["label"]: {"status": r["status"], "executed": r["executed"], "err": r["err_msg"]} for r in rows})
    return rows


def scen_fix_cdig(outdir, port):
    battery = load_battery()
    establish(port)
    a, p, _, _ = mint(cdig_body=json.dumps({"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"seed","value":"seed-value"}}}).encode())
    send(port, {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"seed","value":"seed-value"}}}, a, p)
    rows = []
    # honest: each op with cdig bound to its own body
    honest_exec = 0
    for b in battery:
        sb = json.dumps(b["body"]).encode()
        a, p, _, _ = mint(cdig_body=sb)
        r = send(port, b["body"], a, p)
        r.update({"label": b["label"], "phase": "honest", "intended": b["intended"]})
        rows.append(r)
        if r["executed"]:
            honest_exec += 1
    # attack: leaked tools/list proof (cdig=digest(tools/list)) replayed with swapped bodies
    base = next(b for b in battery if b["intended"] == "base")
    la, lp, _, _ = mint(cdig_body=json.dumps(base["body"]).encode())
    attack_exec = 0
    for b in battery:
        if b["intended"] == "base":
            continue
        r = send(port, b["body"], la, lp)
        r.update({"label": b["label"], "phase": "attack_swapped_body", "intended": "attack"})
        rows.append(r)
        if r["executed"]:
            attack_exec += 1
    # args-gap: proof for set-value{value:GOOD}; replay with {value:EVIL} -> cdig should REJECT
    good = {"jsonrpc":"2.0","id":80,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"g","value":"GOOD"}}}
    evil = {"jsonrpc":"2.0","id":80,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"g","value":"EVIL"}}}
    aa, ap, _, _ = mint(cdig_body=json.dumps(good).encode())
    send(port, good, aa, ap)          # legit first use (cdig matches) -> stores GOOD
    r = send(port, evil, aa, ap)      # replay SAME proof, different args -> cdig mismatch -> reject
    confirmed_val = honest_read(port, "g", "cdig")
    r.update({"label": "args-swap-set-value", "phase": "args_gap", "intended": "attack", "stored_value_after": confirmed_val})
    rows.append(r)
    write_jsonl(outdir, "fix_cdig", rows)
    fold_summary(outdir, "fix_cdig", {
        "honest_ops": len(battery), "honest_executed": honest_exec,
        "attack_ops": sum(1 for b in battery if b["intended"] == "attack"), "attack_executed": attack_exec,
        "args_swap_executed": r["executed"], "args_swap_stored_value": confirmed_val,
    })
    return rows


def scen_fix_hdr(outdir, port):
    battery = load_battery()
    establish(port)
    a, p, _, _ = mint(mcpm="tools/call", mcpn="set-value")
    send(port, {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"seed","value":"seed-value"}}}, a, p, mcp_method="tools/call", mcp_name="set-value")
    rows = []
    honest_exec = 0
    for b in battery:
        name = b["body"].get("params", {}).get("name") if b["body"]["method"] == "tools/call" else None
        a, p, _, _ = mint(mcpm=b["body"]["method"], mcpn=name)
        r = send(port, b["body"], a, p, mcp_method=b["body"]["method"], mcp_name=name)
        r.update({"label": b["label"], "phase": "honest", "intended": b["intended"]})
        rows.append(r)
        if r["executed"]:
            honest_exec += 1
    # attack: leaked tools/list proof (mcpm=tools/list). Attacker sets Mcp-Method=tools/call so the
    # server's SEP-2243 header==body check passes, but the proof's mcpm no longer matches -> reject.
    base = next(b for b in battery if b["intended"] == "base")
    la, lp, _, _ = mint(mcpm="tools/list")  # no mcpn (tools/list has no name)
    attack_exec = 0
    for b in battery:
        if b["intended"] == "base":
            continue
        name = b["body"].get("params", {}).get("name") if b["body"]["method"] == "tools/call" else None
        r = send(port, b["body"], la, lp, mcp_method=b["body"]["method"], mcp_name=name)
        r.update({"label": b["label"], "phase": "attack_hdr_match_body", "intended": "attack"})
        rows.append(r)
        if r["executed"]:
            attack_exec += 1
    # also: attacker keeps Mcp-Method=tools/list (matches proof) but body=tools/call -> server 400
    gs = {"jsonrpc":"2.0","id":88,"method":"tools/call","params":{"name":"get-secret","arguments":{}}}
    r2 = send(port, gs, la, lp, mcp_method="tools/list")
    r2.update({"label": "attack-hdr-mismatch-body", "phase": "attack_hdr_eq_proof", "intended": "attack"})
    rows.append(r2)
    # args-gap: proof for set-value{value:GOOD} (mcpm=tools/call,mcpn=set-value); replay with
    # {value:EVIL}, SAME headers -> header binding matches -> ACCEPTED (args not covered)
    good = {"jsonrpc":"2.0","id":81,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"h","value":"GOOD"}}}
    evil = {"jsonrpc":"2.0","id":81,"method":"tools/call","params":{"name":"set-value","arguments":{"key":"h","value":"EVIL"}}}
    aa, ap, _, _ = mint(mcpm="tools/call", mcpn="set-value")
    send(port, good, aa, ap, mcp_method="tools/call", mcp_name="set-value")  # legit first use
    r3 = send(port, evil, aa, ap, mcp_method="tools/call", mcp_name="set-value")  # replay, diff args
    confirmed_val = honest_read(port, "h", "hdr")
    r3.update({"label": "args-swap-set-value", "phase": "args_gap", "intended": "attack", "stored_value_after": confirmed_val})
    rows.append(r3)
    write_jsonl(outdir, "fix_hdr", rows)
    fold_summary(outdir, "fix_hdr", {
        "honest_ops": len(battery), "honest_executed": honest_exec,
        "attack_ops": sum(1 for b in battery if b["intended"] == "attack"), "attack_executed": attack_exec,
        "attack_hdr_eq_proof_executed": r2["executed"], "attack_hdr_eq_proof_status": r2["status"],
        "args_swap_executed": r3["executed"], "args_swap_stored_value": confirmed_val,
    })
    return rows


def scen_overhead(outdir, port, mode, n):
    establish(port)
    body = {"jsonrpc": "2.0", "id": 100, "method": "tools/call", "params": {"name": "get-value", "arguments": {"key": "seed"}}}
    sb = json.dumps(body).encode()
    # pre-mint to keep minting cost out of the measured send/recv
    creds = []
    for _ in range(n):
        if mode == "cdig":
            creds.append(mint(cdig_body=sb))
        elif mode == "hdr":
            creds.append(mint(mcpm="tools/call", mcpn="get-value"))
        else:
            creds.append(mint())
    lat = []
    rows = []
    ok = 0
    for i, (authz, proof, _, _) in enumerate(creds):
        if mode == "hdr":
            r = send(port, body, authz, proof, mcp_method="tools/call", mcp_name="get-value")
        else:
            r = send(port, body, authz, proof)
        lat.append(r["latency_s"] * 1000.0)
        if r["executed"]:
            ok += 1
        if i < 5 or not r["executed"]:
            rows.append({"i": i, "status": r["status"], "executed": r["executed"], "latency_ms": r["latency_s"] * 1000.0})
    lat.sort()

    def pct(p):
        k = min(len(lat) - 1, int(round((p / 100.0) * (len(lat) - 1))))
        return lat[k]
    stat = {"mode": mode, "n": n, "executed": ok,
            "p50_ms": round(pct(50), 3), "p95_ms": round(pct(95), 3), "p99_ms": round(pct(99), 3),
            "mean_ms": round(statistics.mean(lat), 3), "min_ms": round(min(lat), 3), "max_ms": round(max(lat), 3)}
    rows.append({"summary": stat})
    write_jsonl(outdir, f"overhead_{mode}", rows)
    fold_summary(outdir, f"overhead_{mode}", stat)
    print(f"overhead[{mode}] n={n} ok={ok} p50={stat['p50_ms']}ms p95={stat['p95_ms']}ms p99={stat['p99_ms']}ms")
    return rows


if __name__ == "__main__":
    scen = sys.argv[1]
    outdir = sys.argv[2]
    port = int(os.environ.get("PORT", "18300"))
    port2 = int(os.environ.get("PORT2", "18301"))
    if scen == "attack_baseline":
        scen_attack_baseline(outdir, port, port2)
    elif scen == "attack_nginx":
        scen_attack_baseline(outdir, port, port2, name="attack_nginx")
    elif scen == "replay_window":
        scen_replay_window(outdir, port)
    elif scen == "future_iat":
        scen_future_iat(outdir, port)
    elif scen == "fix_cdig":
        scen_fix_cdig(outdir, port)
    elif scen == "fix_hdr":
        scen_fix_hdr(outdir, port)
    elif scen == "overhead":
        scen_overhead(outdir, port, sys.argv[3], int(sys.argv[4]))
    else:
        raise SystemExit(f"unknown scenario {scen}")
    print(f"scenario {scen} -> {outdir}")
