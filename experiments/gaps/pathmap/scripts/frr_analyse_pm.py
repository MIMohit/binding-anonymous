"""W24 FRR analysis for the path-map runs (frr_analyse.py assumes one file per (cfg, fw) and the
w17 dir naming, so it cannot read the per-scenario w23-frrpm-* dirs).

Configs (rows of runs/frr/<cfg>/w23-frrpm-<cfg>-<fw>-<scen>/frr.jsonl):
  dbpm, dapm         per-scenario topology, scenario's map pushed (S1/S2 rule, identity otherwise)
  dbpm-id, dapm-id   the same :pathmap images, ONE topology for all scenarios, identity map (dir suffix '-s')
  bedge, db, da      same-day controls, one topology for all scenarios (dir suffix '-s')
  db-w17, da-w17, bedge-w17   original runs (experiments/defence/runs/frr), for reference
Requests are matched across configs by (framework, scenario, expected_op, target).
Attributable FRR = config fails a request that B-edge (same framework, same request) served, / requests B-edge served.
B-edge baseline = same-day bedge when present, else w17 bedge. Wilson 95% CI (analysis/stats.py).
Writes ../analysis/{frr_pm_long.csv, frr_pm_tables.md, frr_pm_summary.json}."""
import collections, csv, glob, json, os, sys

def wilson_ci(k, n, z=1.959963984540054):
    """Wilson score interval, same formula as ${BH_ROOT}/analysis/stats.py (inlined: no scipy here)."""
    if n == 0: return 0.0, 0.0, 0.0
    p = k / n; d = 1 + z * z / n; c = (p + z * z / (2 * n)) / d
    m = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return p, max(0.0, c - m), min(1.0, c + m)
G = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEF = os.path.abspath(os.path.join(G, "..", "..", "defence"))
OUT = os.path.join(G, "analysis"); os.makedirs(OUT, exist_ok=True)
SUF = "" if os.environ.get("RUNS", "runs") == "runs" else "_" + os.environ["RUNS"]  # earlier rounds (pm configs only)
FWS = ["fastapi", "express", "spring", "aspnet"]
SCEN = ["S0-identity", "S1-strip-prefix", "S2-version-rewrite", "S3-trailing-slash", "S4-pct-id", "S5-h2-to-h1"]
ORDER = ["bedge-w17", "da-w17", "db-w17", "bedge", "da", "db", "dapm-id", "dbpm-id", "dapm", "dbpm", "dapm-comb", "dbpm-comb"]
NAME = {"bedge-w17": "B-edge (orig)", "da-w17": "D-A (orig)", "db-w17": "D-B (orig)", "bedge": "B-edge (today)",
        "da": "D-A (today)", "db": "D-B (today)", "dapm-id": "D-A+pm, identity map", "dbpm-id": "D-B+pm, identity map",
        "dapm": "D-A+pm", "dbpm": "D-B+pm",
        "dapm-comb": "D-A+pm, combined S1+S2 map", "dbpm-comb": "D-B+pm, combined S1+S2 map"}
def grp(s): return "S4-pct-id" if s.startswith("S4") else s

def load():
    R = {}  # (cfg, fw, key) -> row
    def add(cfg, fw, path):
        for l in open(path):
            x = json.loads(l); R[(cfg, fw, (x["scenario"], x["expected_op"], x["target"]))] = x
    for fw in FWS:
        for c in ("bedge", "da", "db"):
            p = os.path.join(DEF, "runs", "frr", c, f"w17-frr-{c}-{fw}", "frr.jsonl")
            if os.path.exists(p): add(c + "-w17", fw, p)
    for d in glob.glob(os.path.join(G, os.environ.get("RUNS", "runs"), "frr", "*", "w23-frrpm-*")):
        cfg = d.split("/")[-2]; tail = os.path.basename(d)[len(f"w23-frrpm-{cfg}-"):]
        fw, scen = tail.split("-", 1)
        p = os.path.join(d, "frr.jsonl")
        if not os.path.exists(p) or not os.path.getsize(p): continue
        if scen == "s-combined": add(cfg + "-comb", fw, p); continue      # W24: one combined S1+S2 map, all traffic
        add(cfg + "-id" if (scen == "s" and cfg in ("dapm", "dbpm")) else cfg, fw, p)
    return R

def main():
    R = load()
    base = "bedge" if any(k[0] == "bedge" for k in R) else "bedge-w17"
    cfgs = [c for c in ORDER if any(k[0] == c for k in R)]
    tot, bad, att, attn = (collections.Counter() for _ in range(4))
    reasons = collections.Counter(); rows = []
    for (cfg, fw, key), x in R.items():
        b = R.get((base, fw, key)); g = grp(x["scenario"])
        for gg in (g, "ALL"):
            for k in ((cfg, gg, "*"), (cfg, gg, fw)):
                tot[k] += 1; bad[k] += not x["ok"]
                if b and b["ok"]:
                    attn[k] += 1; att[k] += not x["ok"]
        attributable = bool(b and b["ok"] and not x["ok"])
        if attributable:
            r = x["reason"] if isinstance(x["reason"], str) else json.dumps(x["reason"])
            reasons[(cfg, g, fw, f"{x['status']} {r}".splitlines()[0][:80])] += 1
        rows.append({"cfg": cfg, "framework": fw, "baseline_ok": bool(b and b["ok"]), "attributable_reject": attributable,
                     **{k: x[k] for k in ("scenario", "expected_op", "method", "target", "status", "op_id", "http_version", "ok")},
                     "reason": x["reason"] if isinstance(x["reason"], str) else json.dumps(x["reason"])})
    with open(os.path.join(OUT, f"frr_pm_long{SUF}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    def cell(c, g, fw="*"):
        n, k = attn[(c, g, fw)], att[(c, g, fw)]
        if not tot[(c, g, fw)]: return "n/a"
        p, lo, hi = wilson_ci(k, n) if n else (0, 0, 0)
        return f"{k}/{n} = {100*p:.1f}% [{100*lo:.1f}, {100*hi:.1f}]"
    L = [f"Attribution baseline: `{base}`. Cell = attributable false rejects / requests B-edge served = FRR [Wilson 95% CI].", ""]
    L += ["| scenario | " + " | ".join(NAME[c] for c in cfgs) + " |", "|---|" + "---|" * len(cfgs)]
    for g in SCEN + ["ALL"]:
        L.append(f"| {g} | " + " | ".join(cell(c, g) for c in cfgs) + " |")
    L += ["", "Raw failures (any status>=400 or wrong op, incl. framework 404s) / all requests:", "",
          "| config | raw |", "|---|---|"]
    for c in cfgs:
        L.append(f"| {NAME[c]} | {bad[(c,'ALL','*')]}/{tot[(c,'ALL','*')]} |")
    L += ["", "Per framework (all scenarios):", "", "| framework | " + " | ".join(NAME[c] for c in cfgs) + " |", "|---|" + "---|" * len(cfgs)]
    for fw in FWS:
        L.append(f"| {fw} | " + " | ".join(cell(c, "ALL", fw) for c in cfgs) + " |")
    L += ["", "Attributable false rejects by cause:", "", "| config | scenario | fw | status reason | n |", "|---|---|---|---|---|"]
    for (c, g, fw, r), n in sorted(reasons.items(), key=lambda kv: (ORDER.index(kv[0][0]), kv[0][1:])):
        if c.endswith("-w17"): continue
        L.append(f"| {NAME[c]} | {g} | {fw} | `{r}` | {n} |")
    open(os.path.join(OUT, f"frr_pm_tables{SUF}.md"), "w").write("\n".join(L) + "\n")
    summ = {}
    for c in cfgs:
        summ[c] = {}
        for g in SCEN + ["ALL"]:
            n, k = attn[(c, g, "*")], att[(c, g, "*")]
            p, lo, hi = wilson_ci(k, n) if n else (None, None, None)
            summ[c][g] = {"att": k, "n": n, "frr": p, "lo": lo, "hi": hi, "raw": bad[(c, g, "*")], "raw_n": tot[(c, g, "*")]}
        summ[c]["per_fw"] = {fw: {"att": att[(c, "ALL", fw)], "n": attn[(c, "ALL", fw)]} for fw in FWS}
    json.dump({"baseline": base, "configs": summ}, open(os.path.join(OUT, f"frr_pm_summary{SUF}.json"), "w"), indent=1)
    with open(os.path.join(OUT, f"frr_pm_summary{SUF}.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["config", "scenario", "attributable", "n_bedge_served", "frr", "ci_lo", "ci_hi", "raw_fail", "raw_n"])
        for c in cfgs:
            for g in SCEN + ["ALL"]:
                s = summ[c][g]; w.writerow([c, g, s["att"], s["n"], s["frr"], s["lo"], s["hi"], s["raw"], s["raw_n"]])
    print("\n".join(L))

if __name__ == "__main__":
    main()
