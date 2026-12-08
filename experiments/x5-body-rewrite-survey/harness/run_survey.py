#!/usr/bin/env python3
"""X5 body-rewrite survey driver.

For each of the 6 harness gateways, in the `default` and `recommended` profile,
route fixed JSON bodies through the gateway (placement=origin, i.e. plain proxy,
reusing the paper's own gateway renderers and pinned images) to the byte-echo
upstream, and compare the entity body bytes the upstream received to the bytes
sent (sha256). Records transfer-level framing too (chunked vs content-length).

Ports: gateway published on 18701 (one gateway at a time); echo on 18700.
Network: x5net. Everything torn down by teardown() / the wrapper script.

Run from binding/ :  python3 experiments/.../harness/run_survey.py
Requires: docker, curl, and the harness `gateways` package (binding/harness).
"""
import gzip
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BINDING = HERE.parents[2]  # .../binding
HARNESS = BINDING / "harness"
CONFIGS = HERE / "configs"
RESULTS = HERE / "results.json"

NET = "x5net"
ECHO_NAME = "executor"          # must match the renderers' upstream host
ECHO_PORT = 18700
GW_NAME = "x5gw"
GW_PORT = 18701

ECHO_IMAGE = "python:3.12.16-slim-trixie"
PY_IMAGE = ECHO_IMAGE

GATEWAYS = ["envoy", "traefik", "nginx", "kong", "apisix", "haproxy"]
PROFILES = ["default", "recommended"]

sys.path.insert(0, str(HARNESS))


def sh(cmd, check=True, capture=False, timeout=120):
    return subprocess.run(cmd, check=check, text=True, timeout=timeout,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.STDOUT if capture else None)


def dq(*args, **kw):
    return sh(["docker", *args], **kw)


# ---------------------------------------------------------------- body cases
def build_cases():
    """Return list of dicts: name, file (Path), sent_sha256, extra curl args, note."""
    cdir = HERE / "bodies"
    cdir.mkdir(exist_ok=True)
    cases = []

    def add(name, raw: bytes, extra=None, note=""):
        f = cdir / f"{name}.bin"
        f.write_bytes(raw)
        cases.append({
            "name": name,
            "file": f,
            "sent_sha256": hashlib.sha256(raw).hexdigest(),
            "sent_len": len(raw),
            "extra": extra or [],
            "note": note,
        })

    canonical = b'{"amount":100,"currency":"USD","to":"acct-42","memo":"rent"}'
    add("canonical", canonical, note="baseline compact JSON, Content-Length")
    add("reordered_keys",
        b'{"memo":"rent","to":"acct-42","currency":"USD","amount":100}',
        note="same object, keys permuted")
    add("odd_whitespace",
        b'{\n\t"amount" :   100 ,\n\t  "currency":"USD",   "to" : "acct-42",\n"memo"\t:\t"rent"\n}',
        note="irregular whitespace / tabs / newlines")
    add("unicode_escapes",
        b'{"memo":"caf\\u00e9 \\u5b86 \\uD83D\\uDE00","amount":100}',
        note=r"JSON \uXXXX escapes incl. surrogate pair")
    add("big_numbers",
        b'{"a":123456789012345678901234567890,"b":3.141592653589793238462643383279,'
        b'"c":1e308,"d":-0.00000000000000000001}',
        note="large int / high-precision / exp / tiny decimal")
    add("nested",
        b'{"a":{"b":{"c":{"d":{"e":[1,2,{"f":"g"}]}}}},"h":[[[]]],"i":{}}',
        note="deeply nested objects and arrays")
    add("chunked", canonical,
        extra=["-H", "Transfer-Encoding: chunked"],
        note="canonical body sent with chunked transfer-encoding")
    add("gzip", gzip.compress(canonical, mtime=0),
        extra=["-H", "Content-Encoding: gzip"],
        note="canonical body gzipped, Content-Encoding: gzip (entity = gzip bytes)")
    return cases


# ---------------------------------------------------------------- docker net / echo
def teardown():
    for n in (GW_NAME, ECHO_NAME):
        dq("rm", "-f", n, check=False, capture=True)
    dq("network", "rm", NET, check=False, capture=True)


def start_network_and_echo():
    dq("network", "create", NET, capture=True)
    dq("run", "-d", "--name", ECHO_NAME, "--network", NET,
       "-p", f"{ECHO_PORT}:8080",
       "-v", f"{HERE / 'echo_upstream.py'}:/echo.py:ro",
       ECHO_IMAGE, "python3", "-I", "/echo.py", capture=True)
    # wait for echo
    for _ in range(50):
        r = subprocess.run(["curl", "-sS", "--max-time", "2", "-X", "POST",
                            "--data-binary", "ping", f"http://127.0.0.1:{ECHO_PORT}/"],
                           capture_output=True, text=True)
        if r.returncode == 0 and '"entity_sha256"' in r.stdout:
            return
        time.sleep(0.3)
    raise RuntimeError("echo upstream did not come up: " + r.stdout + r.stderr)


# ---------------------------------------------------------------- gateway run
def render_gateway(gw, profile):
    import importlib
    mod = importlib.import_module(f"gateways.{gw}.render")
    out = CONFIGS / f"{gw}-{profile}"
    out.mkdir(parents=True, exist_ok=True)
    svc = mod.render(profile, "origin", out)
    return out, svc


# container config-mount paths per gateway (origin placement; from each render.py)
MOUNTS = {
    "nginx":   [("nginx.conf", "/etc/nginx/nginx.conf")],
    "envoy":   [("envoy.yaml", "/etc/envoy/envoy.yaml")],
    "haproxy": [("haproxy.cfg", "/usr/local/etc/haproxy/haproxy.cfg")],
    "traefik": [("traefik.yml", "/etc/traefik/traefik.yml"),
                ("dynamic.yml", "/etc/traefik/dynamic.yml")],
    "kong":    [("kong.yml", "/kong/kong.yml")],
    "apisix":  [("config.yaml", "/usr/local/apisix/conf/config.yaml"),
                ("apisix.yaml", "/usr/local/apisix/conf/apisix.yaml")],
}
IMAGES = {
    "envoy": "envoyproxy/envoy:v1.39.6",
    "traefik": "traefik:v3.7.19",
    "nginx": "nginx:1.30.7-alpine",
    "kong": "kong:3.9.5",
    "apisix": "apache/apisix:3.21.0-debian",
    "haproxy": "haproxy:3.2.27",
}


def start_gateway(gw, profile, outdir, svc):
    dq("rm", "-f", GW_NAME, check=False, capture=True)
    args = ["run", "-d", "--name", GW_NAME, "--network", NET,
            "-p", f"{GW_PORT}:8000"]
    for fname, target in MOUNTS[gw]:
        args += ["-v", f"{outdir / fname}:{target}:ro"]
    for k, v in (svc.get("environment") or {}).items():
        args += ["-e", f"{k}={v}"]
    args.append(IMAGES[gw])
    args += svc.get("command", [])
    dq(*args, capture=True)


def wait_gateway():
    """Wait until the gateway routes POST /api/echo to the echo upstream."""
    last = ""
    for _ in range(80):
        r = subprocess.run(
            ["curl", "-sS", "--max-time", "3", "-X", "POST",
             "--data-binary", "warmup", "-H", "Content-Type: application/json",
             f"http://127.0.0.1:{GW_PORT}/api/echo"],
            capture_output=True, text=True)
        last = (r.stdout or "") + (r.stderr or "")
        if r.returncode == 0 and '"entity_sha256"' in r.stdout:
            try:
                j = json.loads(r.stdout)
                if hashlib.sha256(b"warmup").hexdigest() == j["entity_sha256"]:
                    return True
            except Exception:
                pass
        time.sleep(0.5)
    print(f"    WARN gateway not ready, last: {last[:200]}")
    return False


def send_case(case):
    args = ["curl", "-sS", "--max-time", "10", "-X", "POST",
            "-H", "Content-Type: application/json",
            "--data-binary", f"@{case['file']}",
            *case["extra"],
            f"http://127.0.0.1:{GW_PORT}/api/echo"]
    r = subprocess.run(args, capture_output=True, text=True)
    if r.returncode != 0:
        return {"ok": False, "error": (r.stderr or r.stdout)[:200]}
    try:
        j = json.loads(r.stdout)
    except Exception:
        return {"ok": False, "error": "non-JSON: " + r.stdout[:200]}
    if "error" in j and "entity_sha256" not in j:
        return {"ok": False, "error": j["error"]}
    identical = (j.get("entity_sha256") == case["sent_sha256"])
    return {
        "ok": True,
        "identical": identical,
        "sent_sha256": case["sent_sha256"],
        "recv_sha256": j.get("entity_sha256"),
        "sent_len": case["sent_len"],
        "recv_len": j.get("entity_len"),
        "recv_te": j.get("transfer_encoding", ""),
        "recv_cl": j.get("content_length", ""),
        "recv_ce": j.get("content_encoding", ""),
        "recv_headers": j.get("headers", {}),
    }


# ---------------------------------------------------------------- baseline
def baseline_direct(cases):
    """Send each case straight to the echo (no gateway) to confirm the rig."""
    out = {}
    for c in cases:
        args = ["curl", "-sS", "--max-time", "10", "-X", "POST",
                "-H", "Content-Type: application/json",
                "--data-binary", f"@{c['file']}", *c["extra"],
                f"http://127.0.0.1:{ECHO_PORT}/api/echo"]
        r = subprocess.run(args, capture_output=True, text=True)
        j = json.loads(r.stdout)
        out[c["name"]] = {
            "identical": j.get("entity_sha256") == c["sent_sha256"],
            "recv_te": j.get("transfer_encoding", ""),
            "recv_sha256": j.get("entity_sha256"),
        }
    return out


def main():
    teardown()
    cases = build_cases()
    print("cases:", ", ".join(f"{c['name']}={c['sent_sha256'][:12]}" for c in cases))
    start_network_and_echo()

    results = {"cases": {c["name"]: {"sent_sha256": c["sent_sha256"],
                                     "sent_len": c["sent_len"], "note": c["note"]}
                         for c in cases},
               "baseline_direct": baseline_direct(cases),
               "gateways": {}}
    print("baseline direct-to-echo done")

    for gw in GATEWAYS:
        results["gateways"][gw] = {}
        for profile in PROFILES:
            print(f"=== {gw} / {profile} ===")
            outdir, svc = render_gateway(gw, profile)
            start_gateway(gw, profile, outdir, svc)
            ready = wait_gateway()
            prof_res = {"ready": ready, "cases": {}}
            if ready:
                for c in cases:
                    res = send_case(c)
                    prof_res["cases"][c["name"]] = res
                    tag = "OK " if res.get("ok") else "ERR"
                    ident = res.get("identical")
                    print(f"    {c['name']:16} {tag} identical={ident} "
                          f"te={res.get('recv_te','')!r} len {c['sent_len']}->{res.get('recv_len')}")
            else:
                logs = dq("logs", "--tail", "25", GW_NAME, check=False, capture=True)
                prof_res["logs_tail"] = (logs.stdout or "")[-2000:]
            results["gateways"][gw][profile] = prof_res
            dq("rm", "-f", GW_NAME, check=False, capture=True)

    RESULTS.write_text(json.dumps(results, indent=2) + "\n")
    print("wrote", RESULTS)
    teardown()


if __name__ == "__main__":
    main()
