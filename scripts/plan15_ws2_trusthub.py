#!/usr/bin/env python3
"""PLAN15 WS-2 -- Trust-Hub confirmatory run, the same five arms as PLAN13.

DEV-status confirmatory data (ID-99): Trust-Hub was DEV data in earlier
campaigns, so it cannot serve as sealed held-out. Never pooled with the 117
PLAN13 held-out Trojans; PLAN13's held-out verdict stands unchanged.

Five arms only (PLAN15's own scope -- no GNJ-pool, which ID-92/97 already
showed to fail structurally and to be computationally impractical, and which
this plan does not ask for):

* **ranked (raw-SS pool)** -- PLAN12's frozen +F2 boundary redefinition
  (`rank-frozen`, unmodified), candidates from the improved-COTD SS.
* **arm (g)** -- the rare-net-paradigm proxy, unmodified.
* **arm (g) + same ranker (fairness control, mandatory)**.
* **method-v2** -- the frozen PLAN10 pipeline, unmodified.
* **random x3 seeds**, matched to arm (g)'s own vector budget.

**Ground truth and the exposed definition are NOT PLAN13's in-house
`single_vector_metrics`/`SimpleNamespace(trigger_net=root, cone_net=root)`.**
That hardcodes activation-value=1, correct only for this project's own HT
platform. Trust-Hub triggers can activate at either polarity (ID-100):
`src.eval.trusthub_eval.analyze_trojan`/`exposure_metrics` is reused exactly
as `int_phase13_trusthub.py` already uses it -- polarity-aware via
`rare_value`, quiescent-value forcing at the real injection nets. The one new
function, `_per_vector_exposed_trusthub`, is `exposure_metrics`'s own
arithmetic returned as a per-vector array instead of a summed count; its
consistency with `exposure_metrics` is pinned by
`tests/test_plan15_ws2.py::test_per_vector_adapter_sums_to_exposure_metrics`.

Writes `results/plan15_ws2_trusthub.csv` (one row per eligible benchmark).
"""
import functools
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import RESULTS
from src.bridge.adapter import evaluate_many, load_vendored, observation_points
from src.cotd.cotd import improved_cotd
from src.eval.exposure import arm_observation
from src.eval.trusthub_eval import analyze_trojan
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.parser.trusthub import load_trusthub
from src.rank import first_exposure
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan
from src.trojanatpg.targets import ss_targets, to_faults

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import SEED, podem_patterns, random_rows, rows_from_patterns
from plan10_methodv2 import prioritize, sat_fallback
from plan9_armg import THETA, rare_net_front_end

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
BUDGETS = (1, 5, 10, 20, 50, 100)
RANDOM_SEEDS = (1, 2, 3)
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def _per_vector_exposed_trusthub(circuit, info, rows, arm="realistic"):
    """`src.eval.trusthub_eval.exposure_metrics`'s own force/compare
    arithmetic, returned as a per-vector boolean array instead of a summed
    count -- needed for "rank of first exposure", which an aggregate cannot
    give. Not a new definition: see ID-100/ID-101."""
    if not rows:
        return np.zeros(0, dtype=bool)
    if arm == "realistic":
        qs = {q for q, _ in info["ht_flops"]}
        rows = [{k: (0 if k in qs else v) for k, v in r.items()} for r in rows]
        exclude = {d for _, d in info["ht_flops"]}
    else:
        exclude = set()
    trig = circuit.nets[info["trigger_net"]]
    v1 = evaluate_many(circuit, rows)
    v0 = evaluate_many(circuit, rows, force=dict(info["quiescent"]))
    hit = v1[trig] == info["rare_value"]
    diff = np.zeros(len(rows), dtype=bool)
    for o in observation_points(circuit, exclude=exclude):
        diff |= v1[o] != v0[o]
    return hit & diff


def _on_confirmed_trusthub(circuit, info):
    def cb(row):
        exp = _per_vector_exposed_trusthub(circuit, info, [row])
        return bool(exp[0]) if len(exp) else False
    return cb


def _rank_arm(circuit, candidates, sc, sources, obs, info, budget_s=RANK_BUDGET_S):
    t0 = time.time()
    res = first_exposure(circuit, candidates, sc, sources, obs, k_max=K_MAX,
                         on_confirmed=_on_confirmed_trusthub(circuit, info),
                         budget_s=budget_s)
    return res, round(time.time() - t0, 1)


def measure(name):
    c = load_trusthub(name)
    info = analyze_trojan(c)
    # cone_net == trigger_net: the trigger IS the Trojan's own conjunction
    # root by `analyze_trojan`'s own construction (ID-100), the same
    # structural role PLAN13's in-house trigger_root/cone_net collapse plays.
    tj = SimpleNamespace(trigger_net=info["trigger_net"],
                         cone_net=info["trigger_net"])
    sc = analyze(c, make_scan(c, "FS"))
    keys, X = sc.signal_values()
    cotd = improved_cotd(X, seed=0)
    ss_nets = {t.net for t in ss_targets(c, sc, cotd.ss, keys)}
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    f1_of, f2_of = _feature_fns(c, sc)

    row = dict(benchmark=name, n_gates=len(c.gates), n_ss=len(ss_nets),
              payload_kind=info["payload_kind"], rare_value=info["rare_value"])

    # ---- ranked (raw-SS pool) ----------------------------------------------
    cand_ss = localize_feature_boundary(c, ss_nets, f1_of, f2_of, variant="f2")
    res_ss, sec_ss = _rank_arm(c, cand_ss, sc, sources, obs, info)
    row["ss_n_cands"] = len(cand_ss)
    row["ss_exposed_at"] = res_ss.exposed_at
    row["ss_n_attempts"] = len(res_ss.attempts)
    row["ss_seconds"] = sec_ss
    row["ss_truncated"] = res_ss.truncated

    # ---- arm (g) and its fairness control ----------------------------------
    vc = load_vendored(c)
    rare, fe_sec = rare_net_front_end(c)
    rare_targets = rare[THETA]
    rare_nets = {t.net for t in rare_targets}
    gp, _ = to_faults(rare_targets, vc)
    gpat = podem_patterns(vc, gp)
    g_rows = rows_from_patterns(vc, gpat, np.random.default_rng(SEED))
    g_exp = _per_vector_exposed_trusthub(c, info, g_rows)
    row["g_n_vectors"] = len(g_rows)
    row["g_exposed_at"] = int(np.argmax(g_exp)) + 1 if g_exp.any() else None

    cand_fair = localize_feature_boundary(c, rare_nets, f1_of, f2_of, variant="f2")
    res_fair, sec_fair = _rank_arm(c, cand_fair, sc, sources, obs, info)
    row["fair_n_cands"] = len(cand_fair)
    row["fair_exposed_at"] = res_fair.exposed_at
    row["fair_n_attempts"] = len(res_fair.attempts)
    row["fair_seconds"] = sec_fair
    row["fair_truncated"] = res_fair.truncated

    # ---- method-v2 -----------------------------------------------------------
    targets = ss_targets(c, sc, cotd.ss, keys)
    pr = prioritize(c, targets)
    pp, _ = to_faults(pr, vc)
    ppat = podem_patterns(vc, pp)
    v2_rows = rows_from_patterns(vc, ppat, np.random.default_rng(SEED))
    v2_exp = _per_vector_exposed_trusthub(c, info, v2_rows)
    v2_at = int(np.argmax(v2_exp)) + 1 if v2_exp.any() else None
    if v2_at is None:
        fb = sat_fallback(c, c.nets[tj.cone_net])
        if fb is not None:
            fb_exp = _per_vector_exposed_trusthub(c, info, [fb])
            if len(fb_exp) and fb_exp[0]:
                v2_rows = v2_rows + [fb]
                v2_at = len(v2_rows)
    row["v2_n_vectors"] = len(v2_rows)
    row["v2_exposed_at"] = v2_at

    # ---- random, 3 seeds, matched to arm (g)'s vector budget ----------------
    B = max(len(g_rows), 1)
    rand_at = []
    for s in RANDOM_SEEDS:
        rr = random_rows(vc, B, np.random.default_rng(SEED + s))
        rexp = _per_vector_exposed_trusthub(c, info, rr)
        rand_at.append(int(np.argmax(rexp)) + 1 if rexp.any() else None)
    row["random_exposed_at"] = rand_at

    return row


ARM_COLUMNS = (
    ("ranked (raw-SS pool)", "ss_exposed_at", "ss_n_attempts"),
    ("arm (g)", "g_exposed_at", "g_n_vectors"),
    ("arm (g) + same ranker (fairness)", "fair_exposed_at", "fair_n_attempts"),
    ("method-v2", "v2_exposed_at", "v2_n_vectors"),
)


def _exposure_rate_at(col, k, s):
    return float(((s[col].notna()) & (s[col] <= k)).mean())


def _random_rate_at(k, s):
    import ast
    if not len(s):
        return float("nan")
    hits = []
    for ats in s.random_exposed_at:
        if not isinstance(ats, list):
            ats = ast.literal_eval(str(ats))
        hits.append(sum(1 for a in ats if a is not None and a <= k) / len(ats))
    return float(np.mean(hits))


def summarize(df):
    curve_rows = []
    for label, at_col, n_col in ARM_COLUMNS:
        exposed = df[at_col].dropna()
        row = dict(population="trusthub (DEV-status confirmatory)", arm=label,
                  n=len(df), reach=round(len(exposed) / max(len(df), 1), 4),
                  median_vectors=round(float(exposed.median()), 1)
                  if len(exposed) else float("nan"),
                  mean_cost=round(float(df[n_col].mean()), 1))
        for k in BUDGETS:
            row["rate_at_%d" % k] = round(_exposure_rate_at(at_col, k, df), 4)
        curve_rows.append(row)
    row = dict(population="trusthub (DEV-status confirmatory)",
              arm="random (3 seeds)", n=len(df), reach=float("nan"),
              median_vectors=float("nan"), mean_cost=float("nan"))
    for k in BUDGETS:
        row["rate_at_%d" % k] = round(_random_rate_at(k, df), 4)
    curve_rows.append(row)
    return pd.DataFrame(curve_rows)


def main():
    elig_path = os.path.join(RESULTS, "plan15_eligibility.csv")
    elig = pd.read_csv(elig_path)
    names = list(elig[elig.eligible].benchmark)
    print("PLAN15 WS-2 -- Trust-Hub confirmatory run, %d eligible benchmarks\n"
         % len(names))

    rows = []
    for name in names:
        t0 = time.time()
        r = measure(name)
        r["seconds"] = round(time.time() - t0, 1)
        rows.append(r)
        print("%-12s |SS|=%4d  ss@=%s(%dcand/%dattempt)  g@=%s(%dvec)  "
             "fair@=%s(%dcand)  v2@=%s(%dvec)  random@=%s  [%.0fs]"
             % (name, r["n_ss"], r["ss_exposed_at"], r["ss_n_cands"],
                r["ss_n_attempts"], r["g_exposed_at"], r["g_n_vectors"],
                r["fair_exposed_at"], r["fair_n_cands"], r["v2_exposed_at"],
                r["v2_n_vectors"], r["random_exposed_at"], r["seconds"]))

    df = pd.DataFrame(rows)
    out = os.path.join(RESULTS, "plan15_ws2_trusthub.csv")
    df.to_csv(out, index=False)
    print("\nwrote", out)

    summ = summarize(df)
    sout = os.path.join(RESULTS, "plan15_ws2_summary.csv")
    summ.to_csv(sout, index=False)
    print("wrote", sout)
    print("\n" + summ.to_string(index=False))
    return df


if __name__ == "__main__":
    main()
