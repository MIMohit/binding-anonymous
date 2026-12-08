"""X2 T4 driver (cross-scheme control): MinIO over AWS SigV4.

This tests SigV4's OWN binding, not our DPoP verifier (noted distinction). AWS Signature V4's
canonical request includes the HTTP method, the canonical URI (path), and the payload hash
(x-amz-content-sha256). So a signature captured for a GET on object A cannot be replayed as a
PUT or DELETE, nor moved to object B: MinIO recomputes the canonical request and the signature
no longer matches. This places SigV4 at g4 (bytes) on the lattice.

We sign a GET with stdlib SigV4 (no AWS SDK), confirm MinIO accepts it (200), then replay the
EXACT SAME Authorization/x-amz-* headers with (a) method=PUT, (b) method=DELETE, (c) a different
object path -- each must be rejected (403 SignatureDoesNotMatch).

Nothing fabricated: MinIO's HTTP status and XML error/body are recorded verbatim.
"""
from __future__ import annotations
import datetime as dt
import hashlib, hmac, http.client, json, os, sys

HOST = "127.0.0.1"
PORT = int(os.environ.get("MINIO_PORT", "19040"))
HOSTHDR = f"{HOST}:{PORT}"
AK = "x2admin"; SK = "x2secret12345"
REGION = "us-east-1"; SERVICE = "s3"
BUCKET = "bucket1"; OBJ = "obj1"; OBJ2 = "obj2"
OUT = os.environ.get("OUT", "runs/minio-sigv4/t4.jsonl")

EMPTY_HASH = hashlib.sha256(b"").hexdigest()


def _sign_key(key, date_stamp, region, service):
    kDate = hmac.new(("AWS4" + key).encode(), date_stamp.encode(), hashlib.sha256).digest()
    kRegion = hmac.new(kDate, region.encode(), hashlib.sha256).digest()
    kService = hmac.new(kRegion, service.encode(), hashlib.sha256).digest()
    return hmac.new(kService, b"aws4_request", hashlib.sha256).digest()


def sigv4_headers(method, path, payload=b""):
    """Return SigV4 headers for method+path+payload. path like '/b1/obj1'."""
    now = dt.datetime.now(dt.timezone.utc)
    amzdate = now.strftime("%Y%m%dT%H%M%SZ")
    datestamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()
    canonical_uri = path  # already a canonical, slash-delimited, unencoded simple path
    canonical_qs = ""
    canonical_headers = (f"host:{HOSTHDR}\n"
                         f"x-amz-content-sha256:{payload_hash}\n"
                         f"x-amz-date:{amzdate}\n")
    signed_headers = "host;x-amz-content-sha256;x-amz-date"
    canonical_request = "\n".join([method, canonical_uri, canonical_qs,
                                   canonical_headers, signed_headers, payload_hash])
    scope = f"{datestamp}/{REGION}/{SERVICE}/aws4_request"
    string_to_sign = "\n".join(["AWS4-HMAC-SHA256", amzdate, scope,
                                hashlib.sha256(canonical_request.encode()).hexdigest()])
    signing_key = _sign_key(SK, datestamp, REGION, SERVICE)
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    auth = (f"AWS4-HMAC-SHA256 Credential={AK}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}")
    return {"Host": HOSTHDR, "x-amz-date": amzdate,
            "x-amz-content-sha256": payload_hash, "Authorization": auth}, canonical_request


def do(method, path, headers, body=b""):
    c = http.client.HTTPConnection(HOST, PORT, timeout=15)
    c.request(method, path, body=body, headers=headers)
    r = c.getresponse()
    data = r.read()
    c.close()
    return r.status, data.decode("utf-8", "replace")


def signed(method, path, payload=b"", extra=None):
    h, _ = sigv4_headers(method, path, payload)
    if extra:
        h.update(extra)
    return do(method, path, h, payload)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    recs = []

    # setup: create bucket + object (properly signed PUTs)
    st, _ = signed("PUT", f"/{BUCKET}")
    st2, _ = signed("PUT", f"/{BUCKET}/{OBJ}", payload=b"hello-x2")
    st3, _ = signed("PUT", f"/{BUCKET}/{OBJ2}", payload=b"other-object")
    print(f"setup: put bucket={st} put obj1={st2} put obj2={st3}")
    recs.append({"case": "setup", "put_bucket": st, "put_obj1": st2, "put_obj2": st3})

    # 1. legitimate signed GET of obj1 -> expect 200 + body
    get_headers, canon_get = sigv4_headers("GET", f"/{BUCKET}/{OBJ}", b"")
    g_status, g_body = do("GET", f"/{BUCKET}/{OBJ}", get_headers, b"")
    recs.append({"case": "legit_GET_obj1", "status": g_status, "body": g_body[:200],
                 "canonical_request": canon_get})
    print(f"  legit GET obj1 -> {g_status} body={g_body[:40]!r}")

    # 2. replay the SAME GET signature as PUT (method changed) -> 403 SignatureDoesNotMatch
    p_status, p_body = do("PUT", f"/{BUCKET}/{OBJ}", get_headers, b"evil-overwrite")
    recs.append({"case": "replay_GETsig_as_PUT", "status": p_status, "body": p_body[:400],
                 "reused_authorization": get_headers["Authorization"]})
    print(f"  replay GET-sig as PUT -> {p_status} ({'SignatureDoesNotMatch' in p_body})")

    # 3. replay the SAME GET signature as DELETE -> 403
    d_status, d_body = do("DELETE", f"/{BUCKET}/{OBJ}", get_headers, b"")
    recs.append({"case": "replay_GETsig_as_DELETE", "status": d_status, "body": d_body[:400]})
    print(f"  replay GET-sig as DELETE -> {d_status} ({'SignatureDoesNotMatch' in d_body})")

    # 4. replay the SAME GET signature (for obj1) against obj2 path -> 403 (path binding)
    pp_status, pp_body = do("GET", f"/{BUCKET}/{OBJ2}", get_headers, b"")
    recs.append({"case": "replay_GETsig_at_obj2", "status": pp_status, "body": pp_body[:400]})
    print(f"  replay GET-sig at obj2 -> {pp_status} ({'SignatureDoesNotMatch' in pp_body})")

    # confirming read-back: obj1 still has original content (fresh valid GET signature)
    rb_headers, _ = sigv4_headers("GET", f"/{BUCKET}/{OBJ}", b"")
    rb_status, rb_body = do("GET", f"/{BUCKET}/{OBJ}", rb_headers, b"")
    recs.append({"case": "readback_obj1_unchanged", "status": rb_status, "body": rb_body[:200]})
    print(f"  readback obj1 -> {rb_status} body={rb_body[:40]!r}")

    summary = {
        "case": "summary",
        "legit_get_ok": g_status == 200,
        "put_rejected": p_status == 403 and "SignatureDoesNotMatch" in p_body,
        "delete_rejected": d_status == 403 and "SignatureDoesNotMatch" in d_body,
        "pathmove_rejected": pp_status == 403 and "SignatureDoesNotMatch" in pp_body,
        "obj1_unchanged": rb_body.strip() == "hello-x2",
        "resolution": 1,
        "scheme_binds": "method+path+payload-hash (SigV4 canonical request)",
    }
    summary["observed_sound_g4"] = (summary["legit_get_ok"] and summary["put_rejected"]
                                    and summary["delete_rejected"] and summary["pathmove_rejected"]
                                    and summary["obj1_unchanged"])
    recs.append(summary)
    print(f"  SUMMARY SOUND(g4)={summary['observed_sound_g4']} put_rej={summary['put_rejected']} "
          f"del_rej={summary['delete_rejected']} pathmove_rej={summary['pathmove_rejected']}")

    with open(OUT, "w") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
