#!/usr/bin/env python3
"""PLAN20 WS-1 -- extend every not-yet-exposed cell (SS/COP/g-sim, all 5
external populations) from k_max=100 to the operationally-bounded "FULL"
(k_max=300, budget_s=300.0, ID-124 point 2). Reuses every already-
committed k_max=100 result unchanged -- only the not-yet-exposed subset
is re-run, per benchmark per arm, never regenerated wholesale.

Writes `results/plan20_extend_<population>.csv` (one row per benchmark
that needed extension, all three arms it needed extension for).
"""
import functools
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import pandas as pd

from src.benchmarks import RESULTS
from src.eval.exposure import arm_observation
from src.eval.trusthub_eval import analyze_trojan
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.parser.trusthub import load_trusthub
from src.rank.aligned import first_exposure_aligned
from src.rank.frontends import cop_nets_size_matched, gsim_nets
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan13_ws1_dev import _on_confirmed
from plan13_ws2_heldout import _stratified_trit_combinational
from plan15_ws2_trusthub import _on_confirmed_trusthub
from plan16_ws6_heldout2 import _trit2_population
from plan17_ws2_heldout3 import _trit3_population
from plan19_ws3_eval import _trit4_population
from plan20_ws1_ss_pool import ss_nets

K_MAX_FULL = 300
BUDGET_S_FULL = 300.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def extend_one(c, on_confirmed, nets, obs_arm="realistic"):
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    obs = list(arm_observation(c, obs_arm))
    f1_of, f2_of = _feature_fns(c, sc)
    t0 = time.time()
    cand = localize_feature_boundary(c, nets, f1_of, f2_of, variant="f2")
    res = first_exposure_aligned(c, cand, sc, sources, obs, k_max=K_MAX_FULL,
                                 on_confirmed=on_confirmed, budget_s=BUDGET_S_FULL)
    return res, cand, round(time.time() - t0, 1)


def _need_extension(baseline, benchmark, col):
    row = baseline[baseline.benchmark == benchmark]
    if not len(row):
        return True   # no baseline row at all -> treat as needing a full run
    v = row.iloc[0][col]
    return pd.isna(v)


def process_population(pop, gen, baseline_specs, out_csv, on_confirmed_fn,
                       obs_arm="realistic"):
    """`baseline_specs`: dict {"ss": (csv, col), "cop": (csv, col), "gsim": (csv, col)}."""
    baselines = {}
    for arm, (csv, col) in baseline_specs.items():
        path = os.path.join(RESULTS, csv)
        baselines[arm] = (pd.read_csv(path) if os.path.exists(path) else
                          pd.DataFrame(columns=["benchmark", col]), col)

    rows = []
    for rec in gen:
        c = rec["circuit_obj"]
        trigger_id = rec["trigger_root"]
        bench = rec["benchmark"]
        needed = {arm: _need_extension(bdf, bench, col)
                 for arm, (bdf, col) in baselines.items()}
        if not any(needed.values()):
            continue

        tj = SimpleNamespace(trigger_net=trigger_id, cone_net=trigger_id)
        oc = on_confirmed_fn(c, tj) if on_confirmed_fn is _on_confirmed else on_confirmed_fn
        row = dict(benchmark=bench, circuit=rec["circuit"])

        g_nets = gsim_nets(c)
        pool_builders = {
            "gsim": lambda: g_nets,
            "cop": lambda: cop_nets_size_matched(c, len(g_nets)),
            "ss": lambda: ss_nets(c, analyze(c, make_scan(c, "FS")))[0],
        }

        for arm, need in needed.items():
            if not need:
                continue
            try:
                nets = pool_builders[arm]()
                res, cand, seconds = extend_one(c, oc, nets, obs_arm=obs_arm)
                row["%s_ext_exposed_at" % arm] = res.exposed_at
                row["%s_ext_n_attempts" % arm] = len(res.attempts)
                row["%s_ext_n_candidates" % arm] = len(cand)
                row["%s_ext_truncated" % arm] = res.truncated
                row["%s_ext_seconds" % arm] = seconds
                row["%s_ext_status" % arm] = "ok"
            except Exception as exc:
                row["%s_ext_status" % arm] = "%s: %s" % (type(exc).__name__, str(exc)[:100])
        rows.append(row)
        print("  [%s] %-28s %s" % (pop, bench,
             " ".join("%s@%s" % (a, row.get("%s_ext_exposed_at" % a, "-"))
                     for a in needed if needed[a])))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, out_csv), index=False)

    return rows


def _trusthub_gen():
    elig = pd.read_csv(os.path.join(RESULTS, "plan15_eligibility.csv"))
    for name in elig[elig.eligible].benchmark:
        c = load_trusthub(name)
        info = analyze_trojan(c)
        yield dict(benchmark=name, circuit=name, circuit_obj=c,
                  trigger_root=info["trigger_net"]), info


def main():
    print("=== PLAN20 WS-1 extend -- k_max=%d, budget_s=%.0fs, not-yet-exposed only ===\n"
         % (K_MAX_FULL, BUDGET_S_FULL))

    print("-- trit_comb --")
    process_population(
        "trit_comb", _stratified_trit_combinational(),
        dict(ss=("plan20_ss_pool_trit_comb.csv", "ss_aligned_exposed_at"),
            cop=("plan17_cop_aligned.csv", "cop_aligned_exposed_at"),
            gsim=("plan16_ws4_alignment.csv", "dprime_exposed_at")),
        "plan20_extend_trit_comb.csv", _on_confirmed)

    print("\n-- trit2 --")
    process_population(
        "trit2", _trit2_population(),
        dict(ss=("plan20_ss_pool_trit2.csv", "ss_aligned_exposed_at"),
            cop=("plan17_posthoc_trit2_cop.csv", "cop_aligned_exposed_at"),
            gsim=("plan16_heldout2_trit.csv", "frozen_exposed_at")),
        "plan20_extend_trit2.csv", _on_confirmed)

    print("\n-- trit3 --")
    process_population(
        "trit3", _trit3_population(),
        dict(ss=("plan20_ss_pool_trit3.csv", "ss_aligned_exposed_at"),
            cop=("plan17_heldout3_trit.csv", "cop_aligned_exposed_at"),
            gsim=("plan17_heldout3_trit.csv", "gsim_aligned_exposed_at")),
        "plan20_extend_trit3.csv", _on_confirmed)

    print("\n-- trit4 --")
    process_population(
        "trit4", _trit4_population(),
        dict(ss=("plan20_ss_pool_trit4.csv", "ss_aligned_exposed_at"),
            cop=("plan19_trit4_eval.csv", "p1_cop_exposed_at"),
            gsim=("plan19_trit4_eval.csv", "p3_gsim_exposed_at")),
        "plan20_extend_trit4.csv", _on_confirmed)

    print("\n-- trusthub --")
    rows = []
    baselines = dict(
        ss=(pd.read_csv(os.path.join(RESULTS, "plan20_ss_pool_trusthub.csv")),
           "ss_aligned_exposed_at"),
        cop=(pd.read_csv(os.path.join(RESULTS, "plan17_cop_aligned.csv")),
            "cop_aligned_exposed_at"),
        gsim=(pd.read_csv(os.path.join(RESULTS, "plan16_ws4_alignment.csv")),
             "dprime_exposed_at"))
    for label, (bdf, _col) in baselines.items():
        if label in ("cop", "gsim"):
            baselines[label] = (bdf[bdf.population == "trusthub"], _col)
    for rec, info in _trusthub_gen():
        c = rec["circuit_obj"]
        bench = rec["benchmark"]
        needed = {arm: _need_extension(bdf, bench, col)
                 for arm, (bdf, col) in baselines.items()}
        if not any(needed.values()):
            continue
        oc = _on_confirmed_trusthub(c, info)
        row = dict(benchmark=bench, circuit=rec["circuit"])
        g_nets = gsim_nets(c)
        pool_builders = {
            "gsim": lambda: g_nets,
            "cop": lambda: cop_nets_size_matched(c, len(g_nets)),
            "ss": lambda: ss_nets(c, analyze(c, make_scan(c, "FS")))[0],
        }
        for arm, need in needed.items():
            if not need:
                continue
            try:
                nets = pool_builders[arm]()
                res, cand, seconds = extend_one(c, oc, nets, obs_arm="realistic")
                row["%s_ext_exposed_at" % arm] = res.exposed_at
                row["%s_ext_n_attempts" % arm] = len(res.attempts)
                row["%s_ext_n_candidates" % arm] = len(cand)
                row["%s_ext_truncated" % arm] = res.truncated
                row["%s_ext_seconds" % arm] = seconds
                row["%s_ext_status" % arm] = "ok"
            except Exception as exc:
                row["%s_ext_status" % arm] = "%s: %s" % (type(exc).__name__, str(exc)[:100])
        rows.append(row)
        print("  [trusthub] %-28s %s" % (bench,
             " ".join("%s@%s" % (a, row.get("%s_ext_exposed_at" % a, "-"))
                     for a in needed if needed[a])))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, "plan20_extend_trusthub.csv"),
                                  index=False)

    print("\n=== WS-1 extend done ===")


if __name__ == "__main__":
    main()
