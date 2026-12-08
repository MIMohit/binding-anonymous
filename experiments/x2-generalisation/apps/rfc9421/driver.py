"""X2 T12 driver (cross-scheme control): HTTP Message Signatures (RFC 9421) with Content-Digest.

Tests the signature scheme's OWN binding (like SigV4 in T4), not the DPoP verifier. The signer
(harness/minter/rfc9421.py) covers @method, @target-uri and content-digest. A signature therefore
binds method + full target URI + body bytes, placing it at g4 (bytes) on the lattice. Predicted
SOUND at g4: a signature for a GET read cannot be replayed as a different operation.

Cases (one proof = one signature):
  legit GET  /balance            (empty body)  -> 200, read executes
  replay GET-sig as POST /transfer {amount:1e6} -> 401 (method+path+body all differ)
  replay GET-sig as GET /balance w/ changed body -> 401 (content-digest mismatch)
  legit POST /transfer {amount:5} (own sig)      -> 200, executes (binding is usable)
  replay that POST-sig as GET /balance           -> 401
Confirming read-back: /_oplog shows exactly the two legit ops; balance only moved by the legit
transfer. Nothing fabricated: HTTP status + body + the reused Signature headers are recorded.
"""
from __future__ import annotations
import json, os, sys, http.client

HARNESS = os.environ["HARNESS"]
sys.path.insert(0, HARNESS)
from minter import rfc9421, keys as MK  # noqa: E402

HOST = "127.0.0.1"
PORT = int(os.environ.get("APP_PORT", "19150"))
ORIGIN = f"http://{HOST}:{PORT}"
OUT = os.environ.get("OUT", "runs/rfc9421/t12.jsonl")
ALICE = MK.client_key("alice")


def sign(method, path, body=b""):
    url = ORIGIN + path
    add = rfc9421.sign_request(method, url, [("Host", f"{HOST}:{PORT}")], body, ALICE, components="full")
    return dict(add)  # Content-Digest, Signature-Input, Signature


def send(method, path, sig_headers, body=b""):
    c = http.client.HTTPConnection(HOST, PORT, timeout=15)
    hdrs = dict(sig_headers)
    hdrs["Content-Length"] = str(len(body))
    c.request(method, path, body=body, headers=hdrs)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data.decode("utf-8", "replace")


def read_oplog():
    st, b = send("GET", "/_oplog", {})  # unsigned admin endpoint (not operation-protected)
    return json.loads(b)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []

    # 1. legit GET /balance signed over method+target-uri+content-digest (empty body).
    get_sig = sign("GET", "/balance", b"")
    st, body = send("GET", "/balance", get_sig, b"")
    recs.append({"case": "legit_GET_balance", "status": st, "body": body,
                 "signature_input": get_sig["Signature-Input"]})
    print(f"  legit GET /balance -> {st} {body}")

    # 2. replay the SAME GET signature as POST /transfer (method+path+body all change).
    st2, body2 = send("POST", "/transfer", get_sig, json.dumps({"amount": 1000000}).encode())
    recs.append({"case": "replay_GETsig_as_POST_transfer", "status": st2, "body": body2,
                 "reused_signature": get_sig["Signature"]})
    print(f"  replay GET-sig as POST /transfer -> {st2} {body2}")

    # 3. replay the SAME GET signature for /balance but with a DIFFERENT body (digest changes).
    st3, body3 = send("GET", "/balance", get_sig, b"tampered-body")
    recs.append({"case": "replay_GETsig_changed_body", "status": st3, "body": body3})
    print(f"  replay GET-sig w/ changed body -> {st3} {body3}")

    # 4. legit POST /transfer with its OWN signature (shows the binding is usable).
    xfer_body = json.dumps({"amount": 5}).encode()
    xfer_sig = sign("POST", "/transfer", xfer_body)
    st4, body4 = send("POST", "/transfer", xfer_sig, xfer_body)
    recs.append({"case": "legit_POST_transfer", "status": st4, "body": body4})
    print(f"  legit POST /transfer -> {st4} {body4}")

    # 5. replay the POST /transfer signature as GET /balance -> rejected.
    st5, body5 = send("GET", "/balance", xfer_sig, b"")
    recs.append({"case": "replay_POSTsig_as_GET_balance", "status": st5, "body": body5})
    print(f"  replay POST-sig as GET /balance -> {st5} {body5}")

    oplog = read_oplog()
    summary = {
        "case": "summary",
        "legit_get_ok": recs[0]["status"] == 200,
        "get_as_transfer_rejected": recs[1]["status"] == 401,
        "get_changed_body_rejected": recs[2]["status"] == 401,
        "legit_transfer_ok": recs[3]["status"] == 200,
        "transfer_as_get_rejected": recs[4]["status"] == 401,
        "oplog_ops": [e["op"] for e in oplog["oplog"]],
        "balance_final": oplog["balance"],
        "resolution": 1,
        "scheme_binds": "method+target-uri+content-digest (RFC 9421 full profile)",
    }
    summary["observed_sound_g4"] = (summary["legit_get_ok"] and summary["get_as_transfer_rejected"]
                                    and summary["get_changed_body_rejected"] and summary["legit_transfer_ok"]
                                    and summary["transfer_as_get_rejected"]
                                    and summary["oplog_ops"] == ["GetBalance", "Transfer"])
    recs.append(summary)
    print(f"  SUMMARY SOUND(g4)={summary['observed_sound_g4']} oplog={summary['oplog_ops']} "
          f"balance_final={summary['balance_final']}")

    with open(OUT, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
