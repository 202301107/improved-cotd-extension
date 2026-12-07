#!/usr/bin/env python3
"""PLAN16 WS-4 -- objective alignment: does trying the candidate itself as
its own victim (`src.rank.aligned.combined_objective_aligned`, ID-108) close
the D-vs-B gap PLAN15's ablation found on Trust-Hub (ID-104), without
regressing batch3/trit_comb?

D' is arm D (F2-ranked candidates from arm(g)'s own rare-net list, ID-102)
run through the aligned objective instead of the original
`combined_objective`. A and B are read from the already-committed CSVs,
unchanged (ID-102's own discipline: never recompute what is already
correct). Only D' is fresh compute here.

GATE M2 (declared in PLAN16.md before this script's results are read): the
aligned objective is adopted only if D' >= B on every population at budget
10 under the strict metric, and D' > B on at least one. Otherwise the final
form is ranking-only (B), and the paper claims the simpler method.

Writes `results/plan16_ws4_alignment.csv`.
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
from src.cotd.cotd import improved_cotd
from src.eval.exposure import arm_observation
from src.eval.trusthub_eval import analyze_trojan
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.parser.trusthub import load_trusthub
from src.rank.aligned import first_exposure_aligned
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan9_armg import THETA, rare_net_front_end
from plan13_ws1_dev import _on_confirmed
from plan13_ws2_heldout import _batch3_comb_population, _stratified_trit_combinational
from plan15_ws2_trusthub import _on_confirmed_trusthub

K_MAX = 100
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def _d_prime(c, on_confirmed):
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    f1_of, f2_of = _feature_fns(c, sc)
    rare, _ = rare_net_front_end(c)
    rare_nets = {t.net for t in rare[THETA]}
    cand_fair = localize_feature_boundary(c, rare_nets, f1_of, f2_of, variant="f2")
    t0 = time.time()
    res = first_exposure_aligned(c, cand_fair, sc, sources, obs, k_max=K_MAX,
                                 on_confirmed=on_confirmed, budget_s=RANK_BUDGET_S)
    return dict(n_cands=len(cand_fair), dprime_exposed_at=res.exposed_at,
               dprime_n_attempts=len(res.attempts),
               dprime_seconds=round(time.time() - t0, 1),
               dprime_truncated=res.truncated)


def gate_m2(df):
    """PLAN16's own pre-registered criterion (declared in PLAN16.md before
    this script ran): the aligned objective is adopted only if D' >= B on
    EVERY population at budget 10, and D' > B on at least one. `df` must
    carry `b_exposed_at` (joined in by the caller from PLAN15's ablation)
    and `dprime_exposed_at`."""
    def rate_at(col, s, k=10):
        return float(((s[col].notna()) & (s[col] <= k)).mean())

    rows = []
    strictly_better = []
    all_pass = True
    for pop, s in list(df.groupby("population")) + [("pooled", df)]:
        b = rate_at("b_exposed_at", s)
        dp = rate_at("dprime_exposed_at", s)
        d = rate_at("d_exposed_at", s)
        rows.append(dict(population=pop, n=len(s), rate_b=round(b, 4),
                         rate_d_original=round(d, 4), rate_d_aligned=round(dp, 4)))
        if pop != "pooled":
            if dp < b:
                all_pass = False
            if dp > b:
                strictly_better.append(pop)
    verdict = "ADOPTED" if (all_pass and strictly_better) else "NOT ADOPTED"
    out = pd.DataFrame(rows)
    out["gate_m2_verdict"] = verdict
    return out, verdict, strictly_better


def main():
    rows = []

    for rec in _batch3_comb_population():
        c = rec["circuit_obj"]
        tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
        r = _d_prime(c, _on_confirmed(c, tj))
        r.update(population="batch3", benchmark=rec["benchmark"])
        rows.append(r)
        print("batch3     %-28s D'@=%s (%dattempt) [%.0fs]" % (
            rec["benchmark"], r["dprime_exposed_at"], r["dprime_n_attempts"],
            r["dprime_seconds"]))
        sys.stdout.flush()

    for rec in _stratified_trit_combinational():
        c = rec["circuit_obj"]
        tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
        r = _d_prime(c, _on_confirmed(c, tj))
        r.update(population="trit_comb", benchmark=rec["benchmark"])
        rows.append(r)
        print("trit_comb  %-28s D'@=%s (%dattempt) [%.0fs]" % (
            rec["benchmark"], r["dprime_exposed_at"], r["dprime_n_attempts"],
            r["dprime_seconds"]))
        sys.stdout.flush()

    elig = pd.read_csv(os.path.join(RESULTS, "plan15_eligibility.csv"))
    for name in elig[elig.eligible].benchmark:
        c = load_trusthub(name)
        info = analyze_trojan(c)
        r = _d_prime(c, _on_confirmed_trusthub(c, info))
        r.update(population="trusthub", benchmark=name)
        rows.append(r)
        print("trusthub   %-28s D'@=%s (%dattempt) [%.0fs]" % (
            name, r["dprime_exposed_at"], r["dprime_n_attempts"], r["dprime_seconds"]))
        sys.stdout.flush()

    df = pd.DataFrame(rows)
    out = os.path.join(RESULTS, "plan16_ws4_alignment.csv")
    df.to_csv(out, index=False)
    print("\nwrote", out, "(%d rows)" % len(df))

    ablation = pd.read_csv(os.path.join(RESULTS, "plan15_ws3_ablation.csv"))
    joined = df.merge(ablation[["benchmark", "a_exposed_at", "b_exposed_at",
                                "c_exposed_at", "d_exposed_at"]],
                      on="benchmark", how="left", validate="one_to_one")
    gate_df, verdict, strictly_better = gate_m2(joined)
    gout = os.path.join(RESULTS, "plan16_gate_m2.csv")
    gate_df.to_csv(gout, index=False)
    print("\nGATE M2:", verdict, "(strictly better on: %s)" % strictly_better)
    print(gate_df.to_string(index=False))
    print("\nwrote", gout)
    return df, gate_df


if __name__ == "__main__":
    main()
