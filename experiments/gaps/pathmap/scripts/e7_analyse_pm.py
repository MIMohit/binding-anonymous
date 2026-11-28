"""W24 E7 security analysis under the path map. For each nginx source (8 stacks, 189 A_leak witnesses)
compare the binding-oracle hits of dbpm/dapm (runs/e7/<cfg>/w23-e7pm-<cfg>-<src>/hits.jsonl) with the
original D-B/D-A runs (experiments/defence/runs/{db,da}/w17-<cfg>-<src>/hits.jsonl): residual witnesses
per class, hits on depth-0 baselines (new hits), baselines not executed as op(pi), and whether the
hit SET (case ids) is identical. Writes ../analysis/{e7_pm_tables.md, e7_pm_summary.json, e7_pm_long.csv}."""
import collections, csv, json, os
G = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEF = os.path.abspath(os.path.join(G, "..", "..", "defence"))
OUT = os.path.join(G, "analysis"); os.makedirs(OUT, exist_ok=True)
SUF = "" if os.environ.get("RUNS", "runs") == "runs" else "_" + os.environ["RUNS"]  # RUNS=runs-prefix|runs-round2 for earlier rounds
FWS = ["fastapi", "express", "spring", "aspnet"]
SRCS = [f"ngx-{fw}-{ov}" for fw in FWS for ov in ("ovoff", "ovon")]
CLASSES = ["G1-query", "G1-query(frag-in-query)", "G1-body", "G1-override", "G2-#", "G2-%2f", "G2-dot"]
CFGS = [("bedge", "B-edge (orig)", None), ("da", "D-A (orig)", None), ("db", "D-B (orig)", None),
        ("dapm", "D-A+pm", "pm"), ("dbpm", "D-B+pm", "pm")]
def jl(p): return [json.loads(l) for l in open(p) if l.strip()] if os.path.exists(p) else None

def rundir(cfg, kind, src):
    return (os.path.join(G, os.environ.get("RUNS", "runs"), "e7", cfg, f"w23-e7pm-{cfg}-{src}") if kind == "pm"
            else os.path.join(DEF, "runs", cfg, f"w17-{cfg}-{src}"))

def main():
    rows, sets, present = [], {}, collections.defaultdict(set)
    for src in SRCS:
        meta = {m["case_id"]: m for m in jl(os.path.join(DEF, "cases", f"{src}.meta.jsonl"))}
        for cfg, _, kind in CFGS:
            d = rundir(cfg, kind, src)
            R, H = jl(f"{d}/runner.jsonl"), jl(f"{d}/hits.jsonl")
            if R is None or H is None: continue
            present[cfg].add(src)
            X = collections.defaultdict(list)
            for x in jl(f"{d}/executor.jsonl") or []: X[x.get("jti")].append(x)
            hit = {h["case_id"] for h in H}; sets[(cfg, src)] = hit
            for r in R:
                m = meta[r["case_id"]]; x = (X.get(r["jti"]) or [{}])[0]
                rows.append({"cfg": cfg, "source": src, "case_id": r["case_id"], "kind": m["kind"], "class": m["class"] or "",
                             "status": r.get("status"), "exec_op": x.get("op_id"), "base_op": r["base_op_id"],
                             "denied": x.get("denied"), "hit": r["case_id"] in hit})
    with open(os.path.join(OUT, f"e7_pm_long{SUF}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    cf = [c for c in CFGS if present[c[0]]]
    full = {c[0]: present[c[0]] == set(SRCS) for c in cf}
    wit = collections.Counter(r["class"] for r in rows if r["cfg"] == "bedge" and r["kind"] == "hit")
    rem = collections.Counter((r["cfg"], r["class"]) for r in rows if r["hit"] and r["kind"] == "hit")
    newh = collections.Counter(r["cfg"] for r in rows if r["hit"] and r["kind"] != "hit")
    bf = collections.Counter(r["cfg"] for r in rows if r["kind"] == "baseline" and not (r["status"] == 200 and r["exec_op"] == r["base_op"]))
    bn = collections.Counter(r["cfg"] for r in rows if r["kind"] == "baseline")
    L = ["Nginx sources only (8 stacks, the E7 subset re-run under the path map). Cells = residual A_leak witnesses.", "",
         "| class (witnesses) | " + " | ".join(n + ("" if full[c] else f" [{len(present[c])}/8 src]") for c, n, _ in cf) + " |",
         "|---|" + "---|" * len(cf)]
    for k in CLASSES:
        if wit[k]: L.append(f"| {k} ({wit[k]}) | " + " | ".join(str(rem[(c, k)]) for c, _, _ in cf) + " |")
    L.append(f"| **all ({sum(wit.values())})** | " + " | ".join(f"**{sum(rem[(c, k)] for k in CLASSES)}**" for c, _, _ in cf) + " |")
    L.append("| hits on depth-0 baseline cases | " + " | ".join(str(newh[c]) for c, _, _ in cf) + " |")
    L.append("| baselines NOT executed as op(pi) | " + " | ".join(f"{bf[c]}/{bn[c]}" for c, _, _ in cf) + " |")
    L += ["", "Hit-set identity per source (case ids), path map vs. no map:", "", "| source | D-A+pm == D-A | D-B+pm == D-B |", "|---|---|---|"]
    ident = {}
    for src in SRCS:
        cells = []
        for pm, ref in (("dapm", "da"), ("dbpm", "db")):
            if (pm, src) in sets and (ref, src) in sets:
                a, b = sets[(pm, src)], sets[(ref, src)]
                ok = a == b; ident[(pm, src)] = ok
                cells.append("yes" if ok else f"NO (+{sorted(a - b)} -{sorted(b - a)})")
            else: cells.append("n/a")
        L.append(f"| {src} | " + " | ".join(cells) + " |")
    open(os.path.join(OUT, f"e7_pm_tables{SUF}.md"), "w").write("\n".join(L) + "\n")
    json.dump({c: {"sources": sorted(present[c]), "residual_by_class": {k: rem[(c, k)] for k in CLASSES if wit[k]},
                   "residual_all": sum(rem[(c, k)] for k in CLASSES), "witnesses": sum(wit.values()),
                   "new_hits_on_baseline": newh[c], "baseline_fail": bf[c], "baseline_n": bn[c]} for c, _, _ in cf}
              | {"hitset_identical": {f"{k[0]}:{k[1]}": v for k, v in ident.items()}},
              open(os.path.join(OUT, f"e7_pm_summary{SUF}.json"), "w"), indent=1)
    print("\n".join(L))

if __name__ == "__main__":
    main()
