// B1 (# fragment) against Spring Security 6.5.1 resource-server DPoP support.
// org.springframework.security.oauth2.server.resource.authentication.DPoPAuthenticationProvider
// (+ DPoPProofJwtDecoderFactory in spring-security-oauth2-jose), driven directly.
//
// How the URI is obtained: CALLER-SUPPLIED, and — unlike oauth4webapi / Nimbus-SDK / go-dpop — the
// Spring DPoP *verifier does NOT strip anything*. The htu check in DPoPProofJwtDecoderfactory is:
//     new JwtClaimValidator<>("htu", context.getTargetUri()::equals)   // exact String.equals
// and DPoPAuthenticationToken's Javadoc states resourceUri is "the value of the HTTP resource URI of
// the request, WITHOUT query and fragment parts" — i.e. the upstream converter/servlet must pre-strip.
//
// So we feed the provider the raw edge-forwarded target as targetUri (fragment NOT pre-stripped) for
// the three canonical trials; the proof's htu is always https://api.test/r/1 .
import com.nimbusds.jose.*;
import com.nimbusds.jose.crypto.ECDSASigner;
import com.nimbusds.jose.jwk.*;
import com.nimbusds.jose.jwk.gen.ECKeyGenerator;
import com.nimbusds.jwt.JWTClaimsSet;
import com.nimbusds.jwt.SignedJWT;

import org.springframework.security.authentication.AuthenticationManager;
import org.springframework.security.core.Authentication;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.server.resource.authentication.DPoPAuthenticationProvider;
import org.springframework.security.oauth2.server.resource.authentication.DPoPAuthenticationToken;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;

import java.security.MessageDigest;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.*;

public class B1Spring {

    static ECKey clientKey;
    static String clientJkt;
    static final String RAW_ACCESS_TOKEN = "mF_9.B5f-4.1JqM-access-token-value";
    static String ath;

    static String b64urlSha256(String v) throws Exception {
        byte[] d = MessageDigest.getInstance("SHA-256").digest(v.getBytes(StandardCharsets.UTF_8));
        return Base64.getUrlEncoder().withoutPadding().encodeToString(d);
    }

    static String proof(String htu) throws Exception {
        JWTClaimsSet claims = new JWTClaimsSet.Builder()
                .jwtID(UUID.randomUUID().toString())   // fresh jti each time (Spring enforces single-use)
                .claim("htm", "GET")
                .claim("htu", htu)
                .claim("ath", ath)
                .issueTime(new Date())
                .build();
        JWSHeader header = new JWSHeader.Builder(JWSAlgorithm.ES256)
                .type(new JOSEObjectType("dpop+jwt"))
                .jwk(clientKey.toPublicJWK())
                .build();
        SignedJWT jwt = new SignedJWT(header, claims);
        jwt.sign(new ECDSASigner(clientKey));
        return jwt.serialize();
    }

    static String trial(DPoPAuthenticationProvider p, String name, String htu, String targetUri) {
        try {
            DPoPAuthenticationToken token =
                    new DPoPAuthenticationToken(RAW_ACCESS_TOKEN, proof(htu), "GET", targetUri);
            p.authenticate(token);
            System.out.println(name + ": ACCEPTED   (proof htu=" + htu + "  targetUri=" + targetUri + ")");
            return "ACCEPTED";
        } catch (Exception e) {
            String msg = (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage());
            System.out.println(name + ": REJECTED   " + msg + "   (proof htu=" + htu + "  targetUri=" + targetUri + ")");
            return "REJECTED";
        }
    }

    public static void main(String[] args) throws Exception {
        String ver = DPoPAuthenticationProvider.class.getPackage().getImplementationVersion();
        System.out.println("spring-security " + (ver == null ? "6.5.1" : ver));

        clientKey = new ECKeyGenerator(Curve.P_256).keyID("c1").generate();
        clientJkt = clientKey.toPublicJWK().computeThumbprint().toString();
        ath = b64urlSha256(RAW_ACCESS_TOKEN);

        // The DPoP-bound access token the RS "introspects": a Jwt carrying cnf.jkt, tokenValue = RAW.
        Jwt accessToken = Jwt.withTokenValue(RAW_ACCESS_TOKEN)
                .header("alg", "ES256")
                .claim("cnf", Map.of("jkt", clientJkt))
                .claim("sub", "alice")
                .issuedAt(Instant.now()).expiresAt(Instant.now().plusSeconds(300))
                .build();

        // Stub token AuthenticationManager: returns the bound access token (we are testing the DPoP
        // proof/htu validation, not access-token signature verification).
        AuthenticationManager am = (Authentication a) -> new JwtAuthenticationToken(accessToken);
        DPoPAuthenticationProvider provider = new DPoPAuthenticationProvider(am);

        String base = "https://api.test";
        String r1 = trial(provider, "control same  (proof /r/1, targetUri /r/1)     ", base + "/r/1", base + "/r/1");
        String b1 = trial(provider, "B1 fragment   (proof /r/1, targetUri /r/1#/sub)", base + "/r/1", base + "/r/1#/sub");
        String r3 = trial(provider, "control other (proof /r/1, targetUri /r/2#/sub)", base + "/r/1", base + "/r/2#/sub");

        System.out.println("\nRESULT: {\"same_path\":\"" + r1 + "\",\"b1_fragment\":\"" + b1
                + "\",\"other_path\":\"" + r3 + "\"}");
    }
}
