// B1 (# fragment) against the Nimbus OAuth 2.0 SDK DPoP resource-server verifier.
// com.nimbusds:oauth2-oidc-sdk:11.26 — the verifier Spring Security's resource server delegates to.
//
// How the URI is obtained: CALLER-SUPPLIED. DPoPProtectedResourceRequestVerifier.verify(httpMethod,
// httpURI, ...) takes a java.net.URI built by the caller. In Spring Security this URI is built from the
// HttpServletRequest (request URL + servlet path). We hand it the edge-forwarded raw target so we can
// observe what the verifier does with a fragment.
//
// Three trials, as in the oauth4webapi check: proof minted for htu=https://api.test/r/1, presented with
// request URIs (1) /r/1 (2) /r/1#/sub (3) /r/2#/sub.
import com.nimbusds.jose.*;
import com.nimbusds.jose.crypto.ECDSASigner;
import com.nimbusds.jose.jwk.*;
import com.nimbusds.jose.jwk.gen.ECKeyGenerator;
import com.nimbusds.jose.util.Base64URL;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;
import com.nimbusds.oauth2.sdk.dpop.JWKThumbprintConfirmation;
import com.nimbusds.oauth2.sdk.dpop.verifiers.DPoPIssuer;
import com.nimbusds.oauth2.sdk.dpop.verifiers.DPoPProtectedResourceRequestVerifier;
import com.nimbusds.oauth2.sdk.id.ClientID;
import com.nimbusds.oauth2.sdk.token.DPoPAccessToken;

import java.net.URI;
import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.util.*;

public class B1 {

    static ECKey clientKey;
    static DPoPAccessToken accessToken;
    static JWKThumbprintConfirmation cnf;
    static ClientID clientID = new ClientID("cli1");

    static SignedJWT proof(String htu) throws Exception {
        // ath = base64url( sha256( ascii(access-token) ) )  (RFC 9449 §4.2 / §7.1)
        byte[] hash = MessageDigest.getInstance("SHA-256")
                .digest(accessToken.getValue().getBytes(StandardCharsets.US_ASCII));
        String ath = Base64URL.encode(hash).toString();

        JWTClaimsSet claims = new JWTClaimsSet.Builder()
                .jwtID(UUID.randomUUID().toString())
                .claim("htm", "GET")
                .claim("htu", htu)                 // NO fragment, as a client naturally mints
                .claim("ath", ath)
                .issueTime(new Date())
                .build();
        JWSHeader header = new JWSHeader.Builder(JWSAlgorithm.ES256)
                .type(new JOSEObjectType("dpop+jwt"))
                .jwk(clientKey.toPublicJWK())
                .build();
        SignedJWT jwt = new SignedJWT(header, claims);
        jwt.sign(new ECDSASigner(clientKey));
        return jwt;
    }

    static String trial(DPoPProtectedResourceRequestVerifier v, String name, String htu, String reqUri) {
        try {
            SignedJWT p = proof(htu);
            v.verify("GET", new URI(reqUri), new DPoPIssuer(clientID), p, accessToken, cnf);
            System.out.println(name + ": ACCEPTED   (proof htu=" + htu + "  request uri=" + reqUri + ")");
            return "ACCEPTED";
        } catch (Exception e) {
            System.out.println(name + ": REJECTED   " + e.getClass().getSimpleName() + ": " + e.getMessage()
                    + "   (proof htu=" + htu + "  request uri=" + reqUri + ")");
            return "REJECTED: " + e.getMessage();
        }
    }

    public static void main(String[] args) throws Exception {
        String ver = DPoPProtectedResourceRequestVerifier.class.getPackage().getImplementationVersion();
        System.out.println("oauth2-oidc-sdk " + (ver == null ? "11.26" : ver)
                + "  nimbus-jose-jwt " + (JWSObject.class.getPackage().getImplementationVersion()));

        clientKey = new ECKeyGenerator(Curve.P_256).keyID("c1").generate();
        cnf = new JWKThumbprintConfirmation(clientKey.toPublicJWK().computeThumbprint());

        // A DPoP-bound access token. Value is opaque to the RS verifier (only its ath hash + cnf matter here).
        accessToken = new DPoPAccessToken("mF_9.B5f-4.1JqM-access-token-value");

        // Accept ES256 only, 10s clock skew, no single-use/replay checker (null => disabled).
        DPoPProtectedResourceRequestVerifier verifier =
                new DPoPProtectedResourceRequestVerifier(
                        Collections.singleton(JWSAlgorithm.ES256), 10, null);

        String base = "https://api.test";
        String r1 = trial(verifier, "control same  (proof /r/1, request /r/1)     ", base + "/r/1", base + "/r/1");
        String b1 = trial(verifier, "B1 fragment   (proof /r/1, request /r/1#/sub)", base + "/r/1", base + "/r/1#/sub");
        String r3 = trial(verifier, "control other (proof /r/1, request /r/2#/sub)", base + "/r/1", base + "/r/2#/sub");

        System.out.println("\nRESULT: {\"same_path\":\"" + tag(r1) + "\",\"b1_fragment\":\"" + tag(b1)
                + "\",\"other_path\":\"" + tag(r3) + "\"}");
    }

    static String tag(String r) { return r.startsWith("ACCEPTED") ? "ACCEPTED" : "REJECTED"; }
}
