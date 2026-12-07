#!/usr/bin/env python3
"""PLAN17 WS-2 -- GATE COP, one shot on held-out-3.

Runs every arm `heldout/PLAN17_MANIFEST.md` pre-registered, computing BOTH
candidate front ends (so whichever WS-1 selects as "the frozen
configuration" is already covered, and the comparison the gate needs --
COP+aligned vs g-sim+aligned directly -- does not require a second run):
COP + the aligned objective, g-sim + the aligned objective, plain g-sim
(A), and random x3 seeds. Strict metric (ID-105), budgets 10/20.

No configuration is re-chosen here based on what this script finds --
GATE COP is computed once and reported whichever way it lands.

Writes `results/plan17_heldout3_batch5.csv`,
`results/plan17_heldout3_trit.csv` and `results/plan17_gate_cop.csv`.
"""
import functools
import json
import os
import re
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import RESULTS
from src.bridge.adapter import load_vendored
from src.cop.analysis import controllability as cop_controllability
from src.cop.analysis import rarity as cop_rarity
from src.eval.exposure import arm_observation
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.rank.aligned import first_exposure_aligned
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan
from src.trojanatpg.targets import to_faults

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import SEED, podem_patterns, random_rows, rows_from_patterns
from plan9_armg import THETA, rare_net_front_end
from plan13_ws1_dev import _on_confirmed, _per_vector_exposed
from plan17_seal_heldout3 import draw as trit_draw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
RANDOM_SEEDS = (1, 2, 3)
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def _batch5_comb_population():
    d = os.path.join(ROOT, "benchmarks", "inhouse_batch5")
    from src.parser.verilog import load as load_verilog
    import glob
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        name = os.path.basename(f)[:-5]
        gt = json.load(open(f, encoding="utf-8"))
        if gt.get("kind") != "Comb":
            continue
        c = load_verilog(f[:-5] + ".v", name)
        yield dict(benchmark=name, circuit=gt.get("circuit", name.split("_")[0]),
                   kind=gt["kind"], circuit_obj=c,
                   trigger_root=c.net_id[gt["trigger_net_name"]])


def _trit3_population():
    import src.parser.trit as trit
    corpus = os.path.join(ROOT, "netlists", "trit_full", "TRIT-TC")
    _pools, drawn, _already = trit_draw()
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    for nm in drawn:
        v = os.path.join(corpus, nm, nm + ".v")
        logp = os.path.join(corpus, nm, "log.txt")
        c = trit.parse_trit(v, nm)
        log = trit.parse_log_path(logp)
        roots = [n for n in c.net_id
                if re.match(r"^Trigger_en\d*(_\d+)?$", n)]
        if not roots:
            continue
        fam = name_re.match(nm).group(1)
        yield dict(benchmark="TRIT-TC/%s" % nm, circuit=fam, kind="ext",
                  circuit_obj=c, trigger_root=c.net_id[sorted(roots)[0]])


def measure(rec):
    c = rec["circuit_obj"]
    tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    f1_of, f2_of = _feature_fns(c, sc)
    on_confirmed = _on_confirmed(c, tj)

    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"], kind=rec["kind"])

    # ---- A: plain g-sim (two-stage, native order) --------------------------
    vc = load_vendored(c)
    rare, _ = rare_net_front_end(c)
    rare_targets = rare[THETA]
    gsim_nets = {t.net for t in rare_targets}
    gp, _ = to_faults(rare_targets, vc)
    gpat = podem_patterns(vc, gp)
    g_rows = rows_from_patterns(vc, gpat, np.random.default_rng(SEED))
    g_exp = _per_vector_exposed(c, tj, g_rows)
    row["a_n_vectors"] = len(g_rows)
    row["a_exposed_at"] = int(np.argmax(g_exp)) + 1 if g_exp.any() else None

    # ---- g-sim + aligned objective -------------------------------------------
    cand_gsim = localize_feature_boundary(c, gsim_nets, f1_of, f2_of, variant="f2")
    t0 = time.time()
    res_g = first_exposure_aligned(c, cand_gsim, sc, sources, obs, k_max=K_MAX,
                                   on_confirmed=on_confirmed, budget_s=RANK_BUDGET_S)
    row["gsim_aligned_exposed_at"] = res_g.exposed_at
    row["gsim_aligned_n_attempts"] = len(res_g.attempts)
    row["gsim_aligned_seconds"] = round(time.time() - t0, 1)
    row["gsim_aligned_n_cands"] = len(cand_gsim)

    # ---- COP + aligned objective ----------------------------------------------
    t0 = time.time()
    cop_p1 = cop_controllability(c)
    cop_r = cop_rarity(cop_p1)
    active = c.active_nets()
    cop_ranked = sorted(active, key=lambda n: cop_r[n])
    cop_nets = set(cop_ranked[:len(gsim_nets)])
    front_end_seconds = round(time.time() - t0, 4)
    cand_cop = localize_feature_boundary(c, cop_nets, f1_of, f2_of, variant="f2")
    t0 = time.time()
    res_c = first_exposure_aligned(c, cand_cop, sc, sources, obs, k_max=K_MAX,
                                   on_confirmed=on_confirmed, budget_s=RANK_BUDGET_S)
    row["cop_aligned_exposed_at"] = res_c.exposed_at
    row["cop_aligned_n_attempts"] = len(res_c.attempts)
    row["cop_aligned_seconds"] = round(time.time() - t0, 1)
    row["cop_aligned_n_cands"] = len(cand_cop)
    row["cop_front_end_seconds"] = front_end_seconds
    row["cop_list_size"] = len(cop_nets)
    row["gsim_list_size"] = len(gsim_nets)

    # ---- random, 3 seeds, matched to arm A's vector budget -------------------
    B = max(len(g_rows), 1)
    rand_at = []
    for s in RANDOM_SEEDS:
        rr = random_rows(vc, B, np.random.default_rng(SEED + s))
        rexp = _per_vector_exposed(c, tj, rr)
        rand_at.append(int(np.argmax(rexp)) + 1 if rexp.any() else None)
    row["random_exposed_at"] = rand_at

    return row


def _run(pop, gen, out_csv):
    rows = []
    for rec in gen:
        t0 = time.time()
        try:
            r = measure(rec)
            r["status"] = "ok"
        except Exception as exc:
            r = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                     kind=rec["kind"], status="%s: %s" % (type(exc).__name__,
                                                          str(exc)[:100]))
        r["population"] = pop
        r["seconds"] = round(time.time() - t0, 1)
        rows.append(r)
        print("  %-30s A@%-5s gsim'@%-5s COP'@%-5s [%.0fs]"
             % (r["benchmark"], r.get("a_exposed_at"),
                r.get("gsim_aligned_exposed_at"), r.get("cop_aligned_exposed_at"),
                r["seconds"]))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, out_csv), index=False)
    return rows


def gate_cop(df):
    def rate_at(col, s, k):
        return float(((s[col].notna()) & (s[col] <= k)).mean())

    rows = []
    for pop, s in list(df.groupby("population")) + [("pooled", df)]:
        for k in (10, 20):
            rows.append(dict(population=pop, budget=k, n=len(s),
                             rate_a=round(rate_at("a_exposed_at", s, k), 4),
                             rate_gsim_aligned=round(rate_at("gsim_aligned_exposed_at", s, k), 4),
                             rate_cop_aligned=round(rate_at("cop_aligned_exposed_at", s, k), 4)))
    out = pd.DataFrame(rows)
    at10 = out[out.budget == 10]
    cop_matches_or_beats = bool((at10.rate_cop_aligned >= at10.rate_gsim_aligned).all())
    cop_beats_a = bool((at10.rate_cop_aligned > at10.rate_a).all())
    gsim_beats_a = bool((at10.rate_gsim_aligned > at10.rate_a).all())
    both_collapse = bool((at10.rate_cop_aligned < 0.10).all()
                         and (at10.rate_gsim_aligned < 0.10).all())
    if both_collapse:
        verdict = "(iii) both collapse on held-out-3 -- report as composition effect (ID-112-style)"
    elif cop_matches_or_beats and cop_beats_a:
        verdict = "(i) COP+aligned matches or beats g-sim+aligned -- simulation-free front end confirmed"
    else:
        verdict = "(ii) COP+aligned is worse -- g-sim stays the frozen configuration"
    out["gate_cop_verdict"] = verdict
    return out, verdict


def main():
    print("=== PLAN17 WS-2 -- held-out-3, one shot ===\n")
    b5 = _run("batch5", _batch5_comb_population(), "plan17_heldout3_batch5.csv")
    trit3 = _run("trit3", _trit3_population(), "plan17_heldout3_trit.csv")
    df = pd.DataFrame(b5 + trit3)
    df = df[df.status == "ok"]

    gate_df, verdict = gate_cop(df)
    gout = os.path.join(RESULTS, "plan17_gate_cop.csv")
    gate_df.to_csv(gout, index=False)
    print("\nGATE COP:", verdict)
    print(gate_df.to_string(index=False))
    print("\nwrote", gout)
    return df, gate_df


if __name__ == "__main__":
    main()
