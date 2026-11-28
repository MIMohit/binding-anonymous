"""W22 replay-cache precondition test: is a single verifier's jti cache a reliable replay defence in
a MULTI-REPLICA deployment? One leaked proof, presented repeatedly:
  /pool1 : one verifier replica (shared in-memory jti cache)   -> expect 1 accept, then jti_replay
  /pool2 : two replicas, independent caches, round-robin        -> expect each replica to accept once
Honest-first framing: attempt 1 is the client's legitimate use; attempts 2.. are the attacker
replaying the SAME leaked proof (same jti). Nothing fabricated: the verifier JSON decision is recorded
verbatim per attempt.
"""
from __future__ import annotations
import json, os, sys
HERE=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,HERE)
import probe_lib as P

def present(port, path, authz, proof):
    hdrs=[("Host",P.HOST),("Authorization",authz),("DPoP",proof),
          ("X-Original-Method","GET"),("X-Original-URI","/api/v1/me"),
          ("X-Original-Host",P.HOST),("X-Original-Proto","http")]
    raw=P.build_raw("POST",path,hdrs,b"")
    r=P.send("127.0.0.1",port,raw,timeout=10)
    try: o=json.loads(r.body.decode("utf-8","replace"))
    except Exception: o={}
    return {"status":r.status,"decision":o.get("decision"),"reason":o.get("reason")}

def run(port, out_path, n=6):
    os.makedirs(os.path.dirname(out_path),exist_ok=True)
    res={}
    for path,label in (("/pool1","1-replica"),("/pool2","2-replica")):
        authz,proof,jti=P.mint("alice","GET","/api/v1/me")  # ONE leaked proof (one jti) per scenario
        seq=[]
        for i in range(n):
            rec=present(port,path,authz,proof)
            rec["attempt"]=i+1; rec["role"]="honest" if i==0 else "replay"
            seq.append(rec)
            print(f'  {label} attempt{i+1:2} ({rec["role"]:6}): http={rec["status"]} {rec["decision"]}/{rec["reason"]}')
        accepts=sum(1 for s in seq if s["decision"]=="allow")
        replay_accepts=sum(1 for s in seq if s["decision"]=="allow" and s["role"]=="replay")
        res[label]={"jti":jti,"attempts":seq,"total_accepts":accepts,"replay_accepts":replay_accepts}
        print(f'  -> {label}: total_accepts={accepts} replay_accepts={replay_accepts}\n')
    json.dump(res,open(out_path,"w"),indent=1)
    return res

if __name__=="__main__":
    out=sys.argv[1] if len(sys.argv)>1 else "runs/replay/replay.json"
    run(int(os.environ.get("PORT","18130")), out)
