#!/usr/bin/env python3
"""PLAN15 WS-3 -- the two-ingredient ablation.

Plain arm (g) differs from the ranked arms in BOTH the candidate ORDER
(F2 ranking, ID-86) and the OBJECTIVE (`src.rank.first_exposure`'s combined
fire-and-expose SAT search vs the old two-stage flow: PODEM activates one
target, a separate simulation pass checks whether the effect propagated).
Four arms, factorial, same candidate population wherever the population is
held fixed (ID-102):

* **A. plain arm (g)** -- no ranking, two-stage objective. The PLAN13
  baseline, read from the already-committed CSVs, never recomputed.
* **B. ranking only** -- the SAME F2-ranked candidate list arm D uses
  (`cand_fair`), tried one at a time in that order through the OLD two-stage
  objective (one PODEM-detected pattern per candidate, then a separate
  simulated exposure check) -- isolates ranking from the SAT objective.
* **C. objective only** -- the SAME candidate SET as B/D, re-sorted to
  structural (gate, t, v) order (the front end's native enumeration order,
  not F2-ranked), through `first_exposure`'s combined SAT objective --
  isolates the objective from ranking.
* **D. both** -- F2-ranked + combined SAT = arm (g) + same ranker
  (fairness). Read from the already-committed CSVs, never recomputed.

Pre-registered reading (PLAN15's own framing): B-A attributes the ranking;
C-A attributes the objective; D vs (B, C) shows whether they are additive or
one dominates.

Runs on all three populations: batch3 (57), trit_comb (60, TRIT-TC strata),
and the 8 Trust-Hub-eligible benchmarks (DEV-status confirmatory, ID-99 --
kept in its own population row, never pooled with the other two). Writes
`results/plan15_ws3_ablation.csv` (one row per benchmark, all four arms).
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
from src.bridge.adapter import load_vendored
from src.cotd.cotd import improved_cotd
from src.eval.exposure import arm_observation
from src.eval.trusthub_eval import analyze_trojan
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.parser.trusthub import load_trusthub
from src.rank import first_exposure
from src.rank.activate import _rare_value
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan
from src.trojanatpg.targets import ss_targets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import LIMIT, SEED
from plan9_armg import THETA, rare_net_front_end
from plan13_ws1_dev import _on_confirmed, _per_vector_exposed
from plan13_ws2_heldout import _batch3_comb_population, _stratified_trit_combinational
from plan15_ws2_trusthub import _on_confirmed_trusthub, _per_vector_exposed_trusthub

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
BUDGETS = (10, 20)
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def _two_stage_arm(circuit, candidates, sc, vc, exposed_fn, k_max=K_MAX,
                   budget_s=RANK_BUDGET_S, seed=SEED):
    """Arm B: F2-ranked ORDER (candidates, already sorted), old two-stage
    objective. One PODEM engine, reused across the ranked loop -- exactly how
    `int_phase8_sweep.podem_patterns` reuses one engine across a fault list,
    just consumed one candidate at a time so the search can stop early."""
    from smartatpg import Fault, PodemEngine, Status, make_strategy
    eng = PodemEngine(vc, make_strategy("scoap"), backtrack_limit=LIMIT)
    rng = np.random.default_rng(seed)
    t0 = time.time()
    n_vectors = 0
    n_tried = 0
    for rank, cand in enumerate(candidates[:k_max], start=1):
        if budget_s is not None and time.time() - t0 > budget_s:
            return dict(exposed_at=None, n_tried=n_tried, n_vectors=n_vectors,
                       truncated=True, seconds=round(time.time() - t0, 1))
        n_tried = rank
        name = circuit.nets[cand.t]
        node = vc.name_to_id.get(name)
        if node is None:
            continue
        value = _rare_value(sc, cand.t)
        r = eng.run(Fault(node, 1 - value))
        if r.status is not Status.DETECTED:
            continue
        pat = r.pattern(vc)
        row = {vc.node_names[p]: (int(rng.integers(0, 2)) if ch == "X" else int(ch))
              for p, ch in zip(vc.pis, pat)}
        n_vectors += 1
        if exposed_fn([row]).any():
            return dict(exposed_at=rank, n_tried=n_tried, n_vectors=n_vectors,
                       truncated=False, seconds=round(time.time() - t0, 1))
    return dict(exposed_at=None, n_tried=n_tried, n_vectors=n_vectors,
               truncated=False, seconds=round(time.time() - t0, 1))


def _measure_bc(c, sc, cotd, keys, sources, obs, on_confirmed, exposed_fn):
    """Arms B and C on one circuit -- the shared candidate population and its
    two re-orderings, so B-A/C-A/D-vs-(B,C) are comparable (ID-102)."""
    f1_of, f2_of = _feature_fns(c, sc)
    rare, _ = rare_net_front_end(c)
    rare_nets = {t.net for t in rare[THETA]}
    cand_fair = localize_feature_boundary(c, rare_nets, f1_of, f2_of, variant="f2")
    cand_native = sorted(cand_fair, key=lambda x: (x.gate, x.t, x.v))

    vc = load_vendored(c)
    b = _two_stage_arm(c, cand_fair, sc, vc, exposed_fn)

    t0 = time.time()
    res_c = first_exposure(c, cand_native, sc, sources, obs, k_max=K_MAX,
                           on_confirmed=on_confirmed, budget_s=RANK_BUDGET_S)
    c_seconds = round(time.time() - t0, 1)

    return dict(n_cand_fair=len(cand_fair),
               b_exposed_at=b["exposed_at"], b_n_tried=b["n_tried"],
               b_n_vectors=b["n_vectors"], b_seconds=b["seconds"],
               b_truncated=b["truncated"],
               c_exposed_at=res_c.exposed_at, c_n_attempts=len(res_c.attempts),
               c_seconds=c_seconds, c_truncated=res_c.truncated)


def _run_inhouse(pop_label, records):
    rows = []
    for rec in records:
        c = rec["circuit_obj"]
        tj = SimpleNamespace(trigger_net=rec["trigger_root"],
                             cone_net=rec["trigger_root"])
        sc = analyze(c, make_scan(c, "FS"))
        keys, X = sc.signal_values()
        cotd = improved_cotd(X, seed=0)
        sources = justification_sources(c)
        obs = list(arm_observation(c, "realistic"))
        on_confirmed = _on_confirmed(c, tj)
        exposed_fn = lambda rows_, c=c, tj=tj: _per_vector_exposed(c, tj, rows_)
        t0 = time.time()
        bc = _measure_bc(c, sc, cotd, keys, sources, obs, on_confirmed, exposed_fn)
        bc.update(population=pop_label, benchmark=rec["benchmark"],
                 circuit=rec["circuit"], seconds=round(time.time() - t0, 1))
        rows.append(bc)
        print("%-10s %-24s cand=%3d  B@=%s(%dtried/%dvec)  C@=%s(%dattempt)  [%.0fs]"
             % (pop_label, rec["benchmark"], bc["n_cand_fair"], bc["b_exposed_at"],
                bc["b_n_tried"], bc["b_n_vectors"], bc["c_exposed_at"],
                bc["c_n_attempts"], bc["seconds"]))
    return rows


def _run_trusthub():
    elig = pd.read_csv(os.path.join(RESULTS, "plan15_eligibility.csv"))
    names = list(elig[elig.eligible].benchmark)
    rows = []
    for name in names:
        c = load_trusthub(name)
        info = analyze_trojan(c)
        sc = analyze(c, make_scan(c, "FS"))
        keys, X = sc.signal_values()
        cotd = improved_cotd(X, seed=0)
        sources = justification_sources(c)
        obs = list(arm_observation(c, "realistic"))
        on_confirmed = _on_confirmed_trusthub(c, info)
        exposed_fn = lambda rows_, c=c, info=info: _per_vector_exposed_trusthub(c, info, rows_)
        t0 = time.time()
        bc = _measure_bc(c, sc, cotd, keys, sources, obs, on_confirmed, exposed_fn)
        bc.update(population="trusthub", benchmark=name, circuit=name,
                 seconds=round(time.time() - t0, 1))
        rows.append(bc)
        print("%-10s %-24s cand=%3d  B@=%s(%dtried/%dvec)  C@=%s(%dattempt)  [%.0fs]"
             % ("trusthub", name, bc["n_cand_fair"], bc["b_exposed_at"],
                bc["b_n_tried"], bc["b_n_vectors"], bc["c_exposed_at"],
                bc["c_n_attempts"], bc["seconds"]))
    return rows


def _join_a_d(df):
    """A (plain arm g) and D (arm g + ranker) are never recomputed here --
    read from the already-committed CSVs (ID-90/ID-100) and joined by
    benchmark name, so a discrepancy in B/C cannot silently move A/D too."""
    b3 = pd.read_csv(os.path.join(RESULTS, "plan13_heldout_batch3.csv"))
    trit = pd.read_csv(os.path.join(RESULTS, "plan13_heldout_trit.csv"))
    th = pd.read_csv(os.path.join(RESULTS, "plan15_ws2_trusthub.csv"))
    ad = pd.concat([
        b3[["benchmark", "g_exposed_at", "g_n_vectors",
           "fair_exposed_at", "fair_n_attempts", "fair_seconds"]],
        trit[["benchmark", "g_exposed_at", "g_n_vectors",
             "fair_exposed_at", "fair_n_attempts", "fair_seconds"]],
        th[["benchmark", "g_exposed_at", "g_n_vectors",
           "fair_exposed_at", "fair_n_attempts", "fair_seconds"]],
    ], ignore_index=True).rename(columns={
        "g_exposed_at": "a_exposed_at", "g_n_vectors": "a_n_vectors",
        "fair_exposed_at": "d_exposed_at", "fair_n_attempts": "d_n_attempts",
        "fair_seconds": "d_seconds"})
    out = df.merge(ad, on="benchmark", how="left", validate="one_to_one")
    missing = out[out.a_exposed_at.isna() & out.d_exposed_at.isna()
                 & out.a_n_vectors.isna()]
    assert len(out) == len(df), "join dropped or duplicated rows"
    return out


ABLATION_ARMS = (
    ("A (plain arm g)", "a_exposed_at"),
    ("B (ranking only)", "b_exposed_at"),
    ("C (objective only)", "c_exposed_at"),
    ("D (both, = arm g+ranker)", "d_exposed_at"),
)


def _rate_at(col, subset, k):
    return float(((subset[col].notna()) & (subset[col] <= k)).mean())


def _median_within(col, subset, k):
    e = subset[col].dropna()
    e = e[e <= k]
    return round(float(e.median()), 1) if len(e) else float("nan")


def gate_ablation(df):
    """B-A attributes the ranking; C-A attributes the objective; D vs (B,C)
    shows whether they are additive or one dominates (PLAN15's own
    pre-registered reading). Never pooled into one headline without the
    per-population rows alongside it."""
    rows = []
    for pop, subset in list(df.groupby("population")) + [("pooled", df)]:
        for label, col in ABLATION_ARMS:
            for k in (10, 20):
                rows.append(dict(population=pop, arm=label, budget=k,
                                 n=len(subset),
                                 rate=round(_rate_at(col, subset, k), 4),
                                 median_within_budget=_median_within(col, subset, k)))
    return pd.DataFrame(rows)


def cost_lines(df):
    """Vectors / SAT calls / wall time, per arm per population -- reported
    separately from rate/median (ID-102): B's cost is `n_vectors` (PODEM
    detections that produced a pattern); C/D's cost is `n_attempts`
    (`combined_objective` calls, i.e. SAT calls); A's cost is `n_vectors`
    (its own batched PODEM pattern count, read from the committed CSVs)."""
    rows = []
    for pop, s in list(df.groupby("population")) + [("pooled", df)]:
        rows.append(dict(population=pop, arm="A (plain arm g)", n=len(s),
                         mean_vectors=round(float(s.a_n_vectors.mean()), 1),
                         mean_sat_calls=float("nan"),
                         mean_seconds=float("nan"), n_truncated=0))
        rows.append(dict(population=pop, arm="B (ranking only)", n=len(s),
                         mean_vectors=round(float(s.b_n_vectors.mean()), 1),
                         mean_sat_calls=float("nan"),
                         mean_seconds=round(float(s.b_seconds.mean()), 1),
                         n_truncated=int(s.b_truncated.sum())))
        rows.append(dict(population=pop, arm="C (objective only)", n=len(s),
                         mean_vectors=float("nan"),
                         mean_sat_calls=round(float(s.c_n_attempts.mean()), 1),
                         mean_seconds=round(float(s.c_seconds.mean()), 1),
                         n_truncated=int(s.c_truncated.sum())))
        rows.append(dict(population=pop, arm="D (both, = arm g+ranker)", n=len(s),
                         mean_vectors=float("nan"),
                         mean_sat_calls=round(float(s.d_n_attempts.mean()), 1),
                         mean_seconds=round(float(s.d_seconds.mean()), 1),
                         n_truncated=0))
    return pd.DataFrame(rows)


def main():
    print("PLAN15 WS-3 -- the two-ingredient ablation\n")
    rows = []
    rows += _run_inhouse("batch3", _batch3_comb_population())
    rows += _run_inhouse("trit_comb", _stratified_trit_combinational())
    rows += _run_trusthub()
    df = pd.DataFrame(rows)
    df = _join_a_d(df)
    out = os.path.join(RESULTS, "plan15_ws3_ablation.csv")
    df.to_csv(out, index=False)
    print("\nwrote", out, "(%d rows)" % len(df))

    gate = gate_ablation(df)
    gout = os.path.join(RESULTS, "plan15_gate_ws3.csv")
    gate.to_csv(gout, index=False)
    print("wrote", gout)
    print("\n" + gate.to_string(index=False))

    cost = cost_lines(df)
    cout = os.path.join(RESULTS, "plan15_ws3_cost.csv")
    cost.to_csv(cout, index=False)
    print("\nwrote", cout)
    print("\n" + cost.to_string(index=False))
    return df


if __name__ == "__main__":
    main()
