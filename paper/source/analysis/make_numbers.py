#!/usr/bin/env python3
"""Computes every number used in the paper and the talk from committed CSVs and
the two post-hoc experiment CSVs in paper/source/data/. Writes
paper/source/data/paper_numbers.json. Nothing in the paper is typed by hand that
is not in this file's output.
"""
import ast
import json
import math
import os
from math import comb

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
R = os.path.join(ROOT, "results")
D = os.path.join(os.path.dirname(HERE), "data")
POPS = ["trit2", "trit3", "trit4", "trit_comb", "trusthub"]
SEALED = ["trit2", "trit3", "trit4"]
BUDGETS = [1, 5, 10, 20, 50, 100]


def hit(s, k):
    return s.notna() & (s <= k)


def rate(s, k):
    return round(100.0 * hit(s, k).mean(), 2)


def mcnemar(a, b):
    """Exact two-sided McNemar on paired booleans; returns (a_only, b_only, p)."""
    a, b = np.asarray(a, bool), np.asarray(b, bool)
    x, y = int((a & ~b).sum()), int((~a & b).sum())
    n = x + y
    if n == 0:
        return x, y, 1.0
    k = min(x, y)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) * 0.5 ** n)
    return x, y, round(p, 4)


def parse_rand(v):
    if isinstance(v, str):
        try:
            return ast.literal_eval(v)
        except Exception:
            return []
    return []


# ---------------------------------------------------------------- load
sat = pd.read_csv(os.path.join(R, "plan20_saturation_per_benchmark.csv"))
nat = pd.read_csv(os.path.join(D, "cop_native_external.csv"))
m = sat.merge(nat, on=["population", "benchmark"], how="inner", validate="one_to_one")
assert len(m) == 352, len(m)

src = {
    "trit2": ("plan16_heldout2_trit.csv", "a_exposed_at", "a_n_vectors"),
    "trit3": ("plan17_heldout3_trit.csv", "a_exposed_at", "a_n_vectors"),
    "trit4": ("plan19_trit4_eval.csv", "a_exposed_at", "a_n_vectors"),
    "trit_comb": ("plan13_heldout_trit.csv", "g_exposed_at", "g_n_vectors"),
    "trusthub": ("plan19_trusthub_eval.csv", "a_exposed_at", "a_n_vectors"),
}
base = []
for pop, (f, ca, cn) in src.items():
    d = pd.read_csv(os.path.join(R, f))
    d = d.assign(population=pop, a_at=d[ca], a_n=d[cn], rand=d["random_exposed_at"].apply(parse_rand))
    base.append(d[["population", "benchmark", "a_at", "a_n", "rand"]])
base = pd.concat(base)
m = m.merge(base, on=["population", "benchmark"], how="left", validate="one_to_one")
assert m.a_n.notna().all()

ARMS = {"ss": "ss_exposed_at", "gsim": "gsim_exposed_at", "cop_sm": "cop_exposed_at", "cop": "exposed_at", "plain": "a_at"}


def rand_rate(g, k):
    vals = []
    for lst in g.rand:
        lst = lst or [None]
        vals.append(np.mean([1.0 if (x is not None and x <= k) else 0.0 for x in lst]))
    return round(100.0 * float(np.mean(vals)), 2)


def block(g):
    out = dict(n=int(len(g)))
    for name, col in ARMS.items():
        out[name] = {str(k): rate(g[col], k) for k in BUDGETS}
        ex = g[col].dropna()
        out[name]["median_rank"] = None if ex.empty else float(ex.median())
        out[name]["n_exposed_100"] = int(hit(g[col], 100).sum())
    out["random"] = {str(k): rand_rate(g, k) for k in BUDGETS}
    out["random"]["all"] = rand_rate(g, 10 ** 9)
    out["plain"]["all"] = rate(g.a_at, 10 ** 9)
    out["mean_vectors_plain"] = round(float(g.a_n.mean()), 1)
    out["capture"] = dict(cop=round(100 * g.trigger_in_cop_list.mean(), 1), gsim=round(100 * g.trigger_in_gsim_list.mean(), 1))
    out["list"] = dict(cop=round(float(g.cop_list.mean()), 1), gsim=round(float(g.gsim_list.mean()), 1),
                       jaccard=round(float((g.overlap / (g.cop_list + g.gsim_list - g.overlap)).mean()), 3))
    out["gates"] = dict(min=int(g.n_gates.min()), max=int(g.n_gates.max()), mean=round(float(g.n_gates.mean())))
    out["t"] = {k: round(float(g[k].mean()), 4) for k in ["t_scoap", "t_cop", "t_gsim", "t_rank", "t_search"]}
    return out


N = dict(populations={p: block(m[m.population == p]) for p in POPS})
N["sealed"] = block(m[m.population.isin(SEALED)])
N["external"] = block(m)

# hosts per population
N["hosts"] = {p: m[m.population == p].circuit.value_counts().to_dict() for p in POPS}

# per host circuit, sealed only
s = m[m.population.isin(SEALED)]
N["by_host"] = {h: block(g) for h, g in s.groupby("circuit")}

# significance (budget 10, sealed and all external)
sig = {}
for label, g in (("sealed", s), ("external", m)):
    h = {a: hit(g[c], 10).values for a, c in ARMS.items()}
    sig[label] = {
        "cop_vs_gsim": mcnemar(h["cop"], h["gsim"]),
        "cop_vs_cop_sm": mcnemar(h["cop"], h["cop_sm"]),
        "cop_vs_ss": mcnemar(h["cop"], h["ss"]),
        "cop_vs_plain": mcnemar(h["cop"], h["plain"]),
        "gsim_vs_ss": mcnemar(h["gsim"], h["ss"]),
    }
    h100 = {a: hit(g[c], 100).values for a, c in ARMS.items()}
    sig[label]["cop_vs_gsim_100"] = mcnemar(h100["cop"], h100["gsim"])
N["mcnemar_at10"] = sig

# SCOAP-SS trigger capture (external)
cap = []
for p in POPS:
    d = pd.read_csv(os.path.join(R, "plan20_ss_pool_%s.csv" % p))
    cap.append(d[["population", "benchmark", "trigger_in_list", "n_ss_raw", "ss_list_size"]])
cap = pd.concat(cap)
N["ss_capture"] = dict(external=round(100 * cap.trigger_in_list.mean(), 1), n=int(len(cap)),
                       sealed=round(100 * cap[cap.population.isin(SEALED)].trigger_in_list.mean(), 1),
                       mean_ss_nets=round(float(cap.ss_list_size.mean()), 1))

# ablation, external DEV only (trit_comb + trusthub), original objective
ab = pd.read_csv(os.path.join(R, "plan15_ws3_ablation.csv"))
ab = ab[ab.population.isin(["trit_comb", "trusthub"])]
N["ablation_ext"] = dict(n=int(len(ab)), plain=rate(ab.a_exposed_at, 10), ranking=rate(ab.b_exposed_at, 10),
                         objective=rate(ab.c_exposed_at, 10), both=rate(ab.d_exposed_at, 10))

# ceiling + test points
rec = pd.read_csv(os.path.join(R, "plan21_per_trojan_reconciliation.csv"))
c = rec[rec.arm == "cop"].iloc[0]
N["ceiling"] = dict(total=int(c.total_trojans), exposed=int(c.exposed_without_testpoints),
                    rescuable=int(c.additionally_exposable_with_testpoints), impossible=int(c.cannot_be_exposed_hard_ceiling),
                    undetermined=int(c.undetermined_recall_or_budget), dead_trigger=int(c.n_3a_dead + c.n_2b),
                    payload_masked=int(c.n_payload_masked))
dft = pd.read_csv(os.path.join(R, "plan21_dft_curve.csv"))
N["dft_pooled"] = {str(int(r.K)): [int(r.n_rescued), int(r.n_trojans)] for r in dft[dft.population == "pooled"].itertuples()}

# detector reproduction (Improved COTD), from results/headline.md
N["repro"] = dict(configs=20, all_ht_in_ss="20/20", detected="15/20", fpr_ss=98.29, fpr_ss_paper=98.43,
                  fpr_final=2.03, fpr_final_paper=3.40, reduction=14.6, reduction_paper=17.7)

# timing at budget 10 (if the experiment has finished)
tb = os.path.join(D, "timing_budget10.csv")
if os.path.exists(tb):
    t = pd.read_csv(tb)
    N["timing_n"] = int(len(t))
    def tblock(g):
        o = dict(n=int(len(g)), prepare=round(float(g.t_prepare.mean()), 4))
        for a in ("cop", "gsim"):
            tot = g.t_prepare + g[a + "_t_fe"] + g[a + "_t_rank"] + g[a + "_t_search"]
            o[a] = dict(fe=round(float(g[a + "_t_fe"].mean()), 4), rank=round(float(g[a + "_t_rank"].mean()), 4),
                        search=round(float(g[a + "_t_search"].mean()), 3), total=round(float(tot.mean()), 3),
                        total_median=round(float(tot.median()), 3), total_max=round(float(tot.max()), 2),
                        rate10=rate(g[a + "_exposed_at"], 10),
                        total_exposed=round(float(tot[g[a + "_exposed_at"].notna()].mean()), 3) if g[a + "_exposed_at"].notna().any() else None)
        o["fe_speedup"] = round(float(g.gsim_t_fe.mean() / g.cop_t_fe.mean()), 1)
        o["total_saving_pct"] = round(100 * (1 - o["cop"]["total"] / o["gsim"]["total"]), 1)
        return o
    N["timing10"] = {p: tblock(t[t.population == p]) for p in POPS if (t.population == p).any()}
    if t.population.isin(SEALED).any():
        N["timing10"]["sealed"] = tblock(t[t.population.isin(SEALED)])
    N["timing10"]["external"] = tblock(t)
    N["timing10_by_host"] = {h: tblock(g) for h, g in t[t.population.isin(SEALED)].groupby("circuit")}
fn = os.path.join(D, "frontend_vs_patterns.csv")
if os.path.exists(fn):
    f = pd.read_csv(fn)
    N["fe_sweep"] = {h: {("cop" if r.method == "COP" else str(int(r.n_patterns))): round(float(r.seconds), 4) for r in g.itertuples()} | {"gates": int(g.n_gates.iloc[0])}
                     for h, g in f.groupby("host")}

json.dump(N, open(os.path.join(D, "paper_numbers.json"), "w"), indent=1)


def show(lbl, b):
    print("%-10s n=%3d | rand@10 %5.2f plain@10 %5.2f (all %5.2f, %.0f vec) | SS %5.2f | sim %5.2f | COPsm %5.2f | COP %5.2f || @100 SS %5.2f sim %5.2f COP %5.2f | med rank COP %s"
          % (lbl, b["n"], b["random"]["10"], b["plain"]["10"], b["plain"]["all"], b["mean_vectors_plain"], b["ss"]["10"], b["gsim"]["10"],
             b["cop_sm"]["10"], b["cop"]["10"], b["ss"]["100"], b["gsim"]["100"], b["cop"]["100"], b["cop"]["median_rank"]))


for p in POPS:
    show(p, N["populations"][p])
show("SEALED", N["sealed"]); show("EXTERNAL", N["external"])
print("random all-vectors: sealed %.2f" % N["sealed"]["random"]["all"])
print("mcnemar@10:", json.dumps(N["mcnemar_at10"]))
print("ss capture:", N["ss_capture"], "| ablation ext:", N["ablation_ext"])
print("ceiling:", N["ceiling"], "dft:", N["dft_pooled"])
print("by host (sealed):")
for h, b in N["by_host"].items():
    print("  %-7s n=%3d gates~%5d COP@10 %5.1f sim@10 %5.1f SS@10 %5.1f plain@10 %4.1f | t_cop %.3f t_gsim %.3f" % (h, b["n"], b["gates"]["mean"], b["cop"]["10"], b["gsim"]["10"], b["ss"]["10"], b["plain"]["10"], b["t"]["t_cop"], b["t"]["t_gsim"]))
if "timing10" in N:
    for k, v in N["timing10"].items():
        print("T10 %-9s n=%3d prep %.3f | COP fe %.4f rank %.3f search %.2f total %.2f (exposed %.2f) rate %.1f | SIM fe %.3f search %.2f total %.2f rate %.1f | fe x%.0f saving %.1f%%"
              % (k, v["n"], v["prepare"], v["cop"]["fe"], v["cop"]["rank"], v["cop"]["search"], v["cop"]["total"], v["cop"]["total_exposed"] or -1, v["cop"]["rate10"],
                 v["gsim"]["fe"], v["gsim"]["search"], v["gsim"]["total"], v["gsim"]["rate10"], v["fe_speedup"], v["total_saving_pct"]))
