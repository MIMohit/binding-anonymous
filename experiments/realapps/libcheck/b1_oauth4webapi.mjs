// B1 (# fragment) against the real panva/oauth4webapi DPoP resource-server validator, fully offline.
// Shows: a proof minted for htu=.../r/1 is ACCEPTED for a request whose URL is .../r/1#/sub
// (normalizeHtu drops the fragment, RFC 9449 §4.3). Control: .../r/2#/sub is rejected (htu mismatch),
// proving only the fragment is ignored. The verifier never sees #/sub; a backend that keeps it routes
// to /r/1/sub -> the differential is intrinsic to conformant DPoP, not our verifier.
import * as oauth from 'oauth4webapi'
import * as jose from 'jose'

const ORIGIN = 'https://api.test'
const AUD = 'https://api.test'
const ISS = 'https://as.test'

// 1. AS signing key + client DPoP key (real ES256), via jose.
const asKey = await jose.generateKeyPair('ES256', { extractable: true })
const asJwkPub = { ...(await jose.exportJWK(asKey.publicKey)), use: 'sig', alg: 'ES256', kid: 'as1' }
const clientKey = await jose.generateKeyPair('ES256', { extractable: true })
const clientJwkPub = await jose.exportJWK(clientKey.publicKey)
const jkt = await jose.calculateJwkThumbprint(clientJwkPub)

// 2. DPoP-bound JWT access token (cnf.jkt), signed by the AS.
const at = await new jose.SignJWT({ cnf: { jkt }, scope: "read", client_id: "cli1" })
  .setProtectedHeader({ alg: 'ES256', kid: 'as1', typ: 'at+jwt' })
  .setIssuer(ISS).setAudience(AUD).setSubject('alice')
  .setIssuedAt().setExpirationTime('5m').setJti(crypto.randomUUID())
  .sign(asKey.privateKey)
const ath = jose.base64url.encode(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(at))))

// 3. DPoP proof: htm=GET, htu=ORIGIN/r/1 (NO fragment, as a client naturally mints).
async function proof(htu) {
  return await new jose.SignJWT({ htm: 'GET', htu, ath, jti: crypto.randomUUID() })
    .setProtectedHeader({ alg: 'ES256', typ: 'dpop+jwt', jwk: clientJwkPub })
    .setIssuedAt().sign(clientKey.privateKey)
}

// AS metadata; intercept the jwks_uri fetch so everything stays offline.
const as = { issuer: ISS, jwks_uri: `${ISS}/jwks` }
const jwks = JSON.stringify({ keys: [asJwkPub] })
const offline = (url, opts) => {
  if (String(url).endsWith('/jwks')) return new Response(jwks, { headers: { 'content-type': 'application/json' } })
  throw new Error('unexpected fetch ' + url)
}

function reqFor(rawPathWithFragment, dpopProof) {
  // A real edge forwards the raw target incl. '#...'; the RS builds a Request from it.
  return new Request(`${ORIGIN}${rawPathWithFragment}`, {
    method: 'GET',
    headers: { authorization: `DPoP ${at}`, dpop: dpopProof },
  })
}

async function trial(name, htu, rawTarget) {
  const p = await proof(htu)
  const req = reqFor(rawTarget, p)
  try {
    const res = await oauth.validateJwtAccessToken(as, req, AUD, { [oauth.customFetch]: offline })
    console.log(`${name}: ACCEPTED  sub=${res.sub}  (proof htu=${htu}  request target=${rawTarget})`)
    return 'ACCEPTED'
  } catch (e) {
    console.log(`${name}: REJECTED  ${e.message}  [${e.code||e.cause?.claim||''}]`)
    return 'REJECTED:' + (e.message)
  }
}

console.log('oauth4webapi', (await import('oauth4webapi/package.json', { with: { type: 'json' } })).default.version,
            ' jose', (await import('jose/package.json', { with: { type: 'json' } })).default.version)
const r1 = await trial('B1 fragment   (proof /r/1, request /r/1#/sub)', `${ORIGIN}/r/1`, '/r/1#/sub')
const r2 = await trial('control same  (proof /r/1, request /r/1)     ', `${ORIGIN}/r/1`, '/r/1')
const r3 = await trial('control other (proof /r/1, request /r/2#/sub)', `${ORIGIN}/r/1`, '/r/2#/sub')
console.log('\nRESULT:', JSON.stringify({ b1_fragment: r1.split(':')[0], same_path: r2.split(':')[0], other_path: r3.startsWith('REJECTED')?'REJECTED':'ACCEPTED' }))
