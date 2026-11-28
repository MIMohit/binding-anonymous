// B1 (# fragment) against AxisCommunications/go-dpop v1.1.2 (github.com/AxisCommunications/go-dpop),
// a maintained Go DPoP resource-server library.
//
// How the URI is obtained: CALLER-SUPPLIED *url.URL. dpop.Parse(tokenString, httpMethod, httpURL, opts)
// takes the request URL as *url.URL (in a net/http server this is r.URL). Parse then does, verbatim:
//     httpURL.RawQuery = ""
//     httpURL.Fragment = ""           // RFC 9449 §4.3 point 9 - strips query AND fragment
//     if httpMethod != claims.Method || httpURL.String() != claims.URL { reject }
// So it is RFC-9449-conformant: the fragment is dropped before the htu compare.
//
// Three trials: proof minted for htu=https://api.test/r/1; request URL (1) /r/1 (2) /r/1#/sub (3) /r/2#/sub.
// Verification = Parse (htu/htm) + Proof.Validate (ath + cnf.jkt binding to a DPoP-bound access token).
package main

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"fmt"
	"net/url"
	"time"

	dpop "github.com/AxisCommunications/go-dpop"
	"github.com/golang-jwt/jwt/v5"
)

const token = "mF_9.B5f-4.1JqM-access-token-value"

func ath() string {
	h := sha256.Sum256([]byte(token))
	return base64.RawURLEncoding.EncodeToString(h[:]) // RFC 9449 ath = base64url(sha256(token))
}

func mint(priv *ecdsa.PrivateKey, htu string) string {
	claims := dpop.ProofTokenClaims{
		RegisteredClaims: &jwt.RegisteredClaims{
			ID:       fmt.Sprintf("jti-%d", time.Now().UnixNano()),
			IssuedAt: jwt.NewNumericDate(time.Now()),
		},
		Method:          dpop.GET,
		URL:             htu, // no fragment, as a client naturally mints
		AccessTokenHash: ath(),
	}
	s, err := dpop.Create(jwt.SigningMethodES256, &claims, priv)
	if err != nil {
		panic(err)
	}
	return s
}

func trial(priv *ecdsa.PrivateKey, name, htu, reqURL string) string {
	proofStr := mint(priv, htu)
	u, _ := url.Parse(reqURL)
	proof, err := dpop.Parse(proofStr, dpop.GET, u, dpop.ParseOptions{})
	if err != nil {
		fmt.Printf("%s: REJECTED   %v   (proof htu=%s  request url=%s)\n", name, err, htu, reqURL)
		return "REJECTED"
	}
	// Bind to a DPoP-bound access token (cnf.jkt = this proof's key thumbprint; ath = hash of token).
	boundToken := &jwt.Token{Claims: &dpop.BoundAccessTokenClaims{
		RegisteredClaims: &jwt.RegisteredClaims{},
		Confirmation:     dpop.Confirmation{JWKThumbprint: proof.PublicKey()},
	}}
	if err := proof.Validate([]byte(ath()), boundToken); err != nil {
		fmt.Printf("%s: REJECTED(bind)   %v   (proof htu=%s  request url=%s)\n", name, err, htu, reqURL)
		return "REJECTED"
	}
	fmt.Printf("%s: ACCEPTED   (proof htu=%s  request url=%s)\n", name, htu, reqURL)
	return "ACCEPTED"
}

func main() {
	fmt.Println("go-dpop v1.1.2  golang-jwt/jwt v5.2.1")
	priv, _ := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	base := "https://api.test"
	r1 := trial(priv, "control same  (proof /r/1, request /r/1)     ", base+"/r/1", base+"/r/1")
	b1 := trial(priv, "B1 fragment   (proof /r/1, request /r/1#/sub)", base+"/r/1", base+"/r/1#/sub")
	r3 := trial(priv, "control other (proof /r/1, request /r/2#/sub)", base+"/r/1", base+"/r/2#/sub")
	fmt.Printf("\nRESULT: {\"same_path\":%q,\"b1_fragment\":%q,\"other_path\":%q}\n", r1, b1, r3)
}
