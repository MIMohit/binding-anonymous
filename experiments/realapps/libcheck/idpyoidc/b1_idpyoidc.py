# B1 (# fragment) against idpyoidc's DPoP-protected-resource verifier.
# IdentityPython idpyoidc 5.0.0 — idpyoidc.server.oauth2.add_on.dpop.userinfo_post_parse_request,
# the function documented "for DPoP-protected resources" (the resource-server path).
#
# How the URI is obtained: CALLER-SUPPLIED http_info dict. The function reads http_info["url"];
# the application/framework builds that string. The htu check is:
#     _dpop["htu"] != _http_info["url"].split('?')[0]
# i.e. it strips the QUERY only, and KEEPS any fragment -> NOT RFC 9449 §4.3 conformant
# (the RFC says ignore query *and* fragment).
#
# Three trials: proof minted for htu=https://api.test/r/1; request url (1) /r/1 (2) /r/1#/sub (3) /r/2#/sub.
import json, time, uuid
from hashlib import sha256
import idpyoidc
from idpyoidc.server.oauth2.add_on.dpop import userinfo_post_parse_request
from cryptojwt.jwk.ec import new_ec_key
from cryptojwt.jws.jws import JWS

print("idpyoidc", getattr(idpyoidc, "__version__", "5.0.0"))

TOKEN = "mF_9.B5f-4.1JqM-access-token-value"
# idpyoidc computes ath as sha256(token).hexdigest() (see add_on/dpop.py), so we mint the same.
ATH = sha256(TOKEN.encode("utf8")).hexdigest()

client_key = new_ec_key("P-256")

def proof(htu):
    payload = {"jti": uuid.uuid4().hex, "htm": "GET", "htu": htu, "iat": int(time.time()), "ath": ATH}
    headers = {"typ": "dpop+jwt", "jwk": client_key.serialize(private=False)}
    jws = JWS(json.dumps(payload), alg="ES256")
    return jws.sign_compact(keys=[client_key], **headers)

def trial(name, htu, url):
    request = {}
    http_info = {"headers": {"dpop": proof(htu)}, "url": url, "method": "GET"}
    auth_info = {"token": TOKEN}
    try:
        userinfo_post_parse_request(request, "cli1", None, auth_info, http_info=http_info)
        print(f"{name}: ACCEPTED   (proof htu={htu}  request url={url})")
        return "ACCEPTED"
    except Exception as e:
        print(f"{name}: REJECTED   {type(e).__name__}: {e}   (proof htu={htu}  request url={url})")
        return "REJECTED"

base = "https://api.test"
r1 = trial("control same  (proof /r/1, request /r/1)     ", base + "/r/1", base + "/r/1")
b1 = trial("B1 fragment   (proof /r/1, request /r/1#/sub)", base + "/r/1", base + "/r/1#/sub")
r3 = trial("control other (proof /r/1, request /r/2#/sub)", base + "/r/1", base + "/r/2#/sub")
print('\nRESULT: {"same_path":"%s","b1_fragment":"%s","other_path":"%s"}' % (r1, b1, r3))
