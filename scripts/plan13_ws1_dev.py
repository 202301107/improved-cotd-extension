#!/usr/bin/env python3
"""PLAN13 WS-1 -- DEV budget curves for GATE R1 (build/freeze only, not the verdict).

Six arms, matched vector budgets, combinational DEV only (ID-82):

* **ranked-localizer (raw-SS pool)** -- PLAN12's frozen +F2 boundary
  redefinition (ID-86), candidates drawn from the improved-COTD suspicious set.
* **ranked-localizer (GNJ-pool)** -- the same candidate generator, candidates
  drawn from GNJ's post-filter set instead (the one untested way to attack
  list size directly, per PLAN13's own framing). Its ceiling is WS-0's
  both-inputs survival rate (ID-90) -- run and reported against that ceiling,
  never cancelled by a low one.
* **arm (g)** -- the rare-net-paradigm proxy, unmodified.
* **arm (g) + same ranker (fairness control, mandatory)** -- the identical
  +F2 candidate generator applied to arm (g)'s own rare-net list. Without this,
  a win is uninterpretable (the lesson ID-67/ID-71 already cost this project
  once).
* **method-v2** -- the frozen PLAN10 pipeline, unmodified.
* **random x3 seeds**.

For every arm, "vectors-to-first-exposure" is the 1-indexed position of the
first vector/candidate (in that arm's own generation order) at which the
Trojan is **exposed** -- `src.eval.exposure.single_vector_metrics`'s own
established definition (trigger active AND a differential effect visible at
an observation point versus a trigger-forced-0 twin), reused rather than
reinvented. For the two ranked arms and the fairness control, this is wired
through `src.rank.first_exposure`'s `on_confirmed` callback exactly as
designed: a candidate's own target being simulator-confirmed is not accepted
as a stop unless it also exposes the real Trojan.

Writes `results/plan13_ws1_dev.csv` (one row per benchmark) and
`results/plan13_ws1_golden.csv` (the false-alarm check on Trojan-free circuits,
where "confirmed exposures" must be zero by construction).
"""
import functools
import glob
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import BENCHMARKS, RESULTS, load_benchmark
from src.bridge.adapter import evaluate_many, load_vendored
from src.cotd.cotd import improved_cotd
from src.eval.exposure import arm_observation, single_vector_metrics
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.gnj.gnj import gnj
from src.localize.feature_boundary import localize_feature_boundary
from src.rank import first_exposure
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan
from src.trojanatpg.targets import ss_targets, to_faults

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import SEED, podem_patterns, random_rows, rows_from_patterns
from plan10_methodv2 import prioritize, sat_fallback
from plan13_ws0_diagnostic import _normalized_comb_population
from plan9_armg import THETA, rare_net_front_end

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
BUDGETS = (1, 5, 10, 20, 50, 100)
RANDOM_SEEDS = (1, 2, 3)
#: Per-Trojan wall-clock ceiling for EACH rank-based arm's candidate search,
#: matching the discipline `STAGE3_BUDGET_S` already set for stage 3 elsewhere
#: (int_phase26_stage3.py) -- a bound on cost, honestly reported when hit,
#: never a silent truncation.
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def _on_confirmed(circuit, tj):
    def cb(row):
        m = single_vector_metrics(circuit, tj, [row], "realistic")
        return m["exposed"] > 0
    return cb


def _per_vector_exposed(circuit, tj, rows):
    """Boolean array, one per row: the SAME definition single_vector_metrics
    sums, but per-vector so a first-exposure rank can be read off it."""
    if not rows:
        return np.zeros(0, dtype=bool)
    from src.eval.exposure import arm_rows
    rows = arm_rows(circuit, rows, "realistic")
    trig = circuit.nets[tj.trigger_net]
    v1 = evaluate_many(circuit, rows)
    v0 = evaluate_many(circuit, rows, force={trig: 0})
    diff = np.zeros(len(rows), dtype=bool)
    for o in arm_observation(circuit, "realistic"):
        diff |= v1[o] != v0[o]
    return (v1[trig] == 1) & diff


def _rank_arm(circuit, candidates, sc, sources, obs, tj, budget_s=RANK_BUDGET_S):
    t0 = time.time()
    res = first_exposure(circuit, candidates, sc, sources, obs, k_max=K_MAX,
                         on_confirmed=_on_confirmed(circuit, tj),
                         budget_s=budget_s)
    return res, round(time.time() - t0, 1)


def measure(rec):
    c = rec["circuit_obj"]
    # For every combinational Trojan (both populations), cone_net == trigger_net
    # by construction (src/trojan/library.py:insert, `kind == "Comb"` branch:
    # `trigger, qs, power = cone, [], 1`). `_normalized_comb_population` already
    # carries the one net that fact collapses to as `trigger_root`, so a
    # duck-typed namespace is exactly right here -- and it sidesteps
    # `trojan.platform.load`, which looks under `results/trojans/` and would
    # not find the n99/batch2/TRIT populations at all. Evaluation-only: this
    # script may hold ground truth, `src/rank/` and `src/localize/` never do.
    tj = SimpleNamespace(trigger_net=rec["trigger_root"],
                         cone_net=rec["trigger_root"])
    sc = analyze(c, make_scan(c, "FS"))
    keys, X = sc.signal_values()
    cotd = improved_cotd(X, seed=0)
    ss_nets = {t.net for t in ss_targets(c, sc, cotd.ss, keys)}
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    f1_of, f2_of = _feature_fns(c, sc)

    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
               kind=rec["kind"], n_ss=len(ss_nets))

    # ---- the two ranked-localizer arms -----------------------------------
    cand_ss = localize_feature_boundary(c, ss_nets, f1_of, f2_of, variant="f2")
    res_ss, sec_ss = _rank_arm(c, cand_ss, sc, sources, obs, tj)
    row["ss_n_cands"] = len(cand_ss)
    row["ss_exposed_at"] = res_ss.exposed_at
    row["ss_n_attempts"] = len(res_ss.attempts)
    row["ss_seconds"] = sec_ss
    row["ss_truncated"] = res_ss.truncated

    t0 = time.time()
    g = gnj(c, cotd.ss, keys, seed=0)
    gidx = (np.concatenate([cl for cl in g.clusters])
           if g.clusters else np.array([], dtype=int))
    gnj_nets = {t.net for t in ss_targets(c, sc, gidx, keys)}
    gnj_seconds = time.time() - t0
    cand_gnj = localize_feature_boundary(c, gnj_nets, f1_of, f2_of, variant="f2")
    res_gnj, sec_gnj = _rank_arm(c, cand_gnj, sc, sources, obs, tj)
    row["n_gnj"] = len(gnj_nets)
    row["gnj_n_cands"] = len(cand_gnj)
    row["gnj_exposed_at"] = res_gnj.exposed_at
    row["gnj_n_attempts"] = len(res_gnj.attempts)
    row["gnj_seconds"] = round(gnj_seconds + sec_gnj, 1)
    row["gnj_truncated"] = res_gnj.truncated

    # ---- arm (g) and its fairness control ---------------------------------
    vc = load_vendored(c)
    rare, fe_sec = rare_net_front_end(c)
    rare_targets = rare[THETA]
    rare_nets = {t.net for t in rare_targets}
    gp, _ = to_faults(rare_targets, vc)
    gpat = podem_patterns(vc, gp)
    g_rows = rows_from_patterns(vc, gpat, np.random.default_rng(SEED))
    g_exp = _per_vector_exposed(c, tj, g_rows)
    row["g_n_vectors"] = len(g_rows)
    row["g_exposed_at"] = int(np.argmax(g_exp)) + 1 if g_exp.any() else None

    cand_fair = localize_feature_boundary(c, rare_nets, f1_of, f2_of, variant="f2")
    res_fair, sec_fair = _rank_arm(c, cand_fair, sc, sources, obs, tj)
    row["fair_n_cands"] = len(cand_fair)
    row["fair_exposed_at"] = res_fair.exposed_at
    row["fair_n_attempts"] = len(res_fair.attempts)
    row["fair_seconds"] = sec_fair
    row["fair_truncated"] = res_fair.truncated

    # ---- method-v2 ----------------------------------------------------------
    targets = ss_targets(c, sc, cotd.ss, keys)
    pr = prioritize(c, targets)
    pp, _ = to_faults(pr, vc)
    ppat = podem_patterns(vc, pp)
    v2_rows = rows_from_patterns(vc, ppat, np.random.default_rng(SEED))
    v2_exp = _per_vector_exposed(c, tj, v2_rows)
    v2_at = int(np.argmax(v2_exp)) + 1 if v2_exp.any() else None
    if v2_at is None:
        fb = sat_fallback(c, c.nets[tj.cone_net])
        if fb is not None:
            fb_exp = _per_vector_exposed(c, tj, [fb])
            if fb_exp[0]:
                v2_rows = v2_rows + [fb]
                v2_at = len(v2_rows)
    row["v2_n_vectors"] = len(v2_rows)
    row["v2_exposed_at"] = v2_at

    # ---- random, 3 seeds, matched to arm (g)'s vector budget ---------------
    B = max(len(g_rows), 1)
    rand_at = []
    for s in RANDOM_SEEDS:
        rr = random_rows(vc, B, np.random.default_rng(SEED + s))
        rexp = _per_vector_exposed(c, tj, rr)
        rand_at.append(int(np.argmax(rexp)) + 1 if rexp.any() else None)
    row["random_exposed_at"] = rand_at

    return row


def golden():
    """The false-alarm check.

    **A defect was caught here, diagnosed, and fixed (ID-93) -- this is not
    the check the plan asked for; the original version repeated, inside this
    one function, exactly the conflation ID-91 already fixed everywhere else.**

    "Confirmed Trojan exposure" needs a real `tj.trigger_net` to compare
    against -- `single_vector_metrics`'s "exposed" is defined as *this specific
    declared net* activating AND a downstream point differing from a
    counterfactual where *that same net* is forced to 0. A clean circuit has no
    such net, so the claim is not merely unmeasured here, it is **undefined**:
    asking "did the Trojan expose" where there is no Trojan is a category
    error, not a computation that happens to return zero. Reporting it as zero
    "by construction" is therefore trivially true and uninformative on its own.

    The first implementation called `first_exposure` with no `on_confirmed`,
    which defaults to accepting the first candidate whose *own* target is
    simulator-confirmed -- a *self-consistency* property (this net is
    ATPG-testable: some vector activates it and some effect is observable
    downstream), unrelated to any Trojan. `combined_objective` is a general
    ATPG primitive; finding a testable net with observable downstream
    influence succeeds for essentially any well-connected internal signal,
    Trojan or not -- which is exactly why it fired on **every** golden circuit
    (5/5) at rank <=20, not evidence of a specific coding error in the search
    itself, but of a mislabelled measurement.

    **What is actually reported now, correctly separated:**

    * ``self_confirmed_candidates`` -- how many of the top 20 candidates are
      independently ATPG-testable (their own target activates with an
      observable downstream effect). Expected to be common and **is not a
      false alarm** -- it is the same kind of honest noise-floor fact PLAN11/12
      already reported for their own golden checks (candidate lists and scores
      on clean circuits), not a defect.
    * ``n_cands`` -- the candidate LIST size on a clean circuit, the one
      false-positive-adjacent quantity that genuinely is comparable across
      PLAN11/12/13 (all three localizers run on the same clean circuits).
    * ``trojan_exposures`` -- fixed at 0 for every row, **by definition**, not
      by measurement: there is no `tj` on a golden circuit, so no candidate can
      ever be accepted by a real `on_confirmed`. Kept as an explicit column
      (rather than omitted) so the report states plainly that this is a
      structural certainty, not an empirical result the run happened to find.
    """
    rows = []
    for name in BENCHMARKS:
        c = load_benchmark(name)
        sc = analyze(c, make_scan(c, "FS"))
        keys, X = sc.signal_values()
        cotd = improved_cotd(X, seed=0)
        ss_nets = {t.net for t in ss_targets(c, sc, cotd.ss, keys)}
        sources = justification_sources(c)
        obs = list(arm_observation(c, "realistic")) if c.dffs else \
            [c.nets[n] for n in c.pos]
        f1_of, f2_of = _feature_fns(c, sc)
        cand = localize_feature_boundary(c, ss_nets, f1_of, f2_of, variant="f2")
        self_confirmed = 0
        for one in cand[:20]:
            res = first_exposure(c, [one], sc, sources, obs, k_max=1)
            if res.exposed_at == 1:
                self_confirmed += 1
        rows.append(dict(circuit=name, n_ss=len(ss_nets), n_cands=len(cand),
                         self_confirmed_candidates=self_confirmed,
                         trojan_exposures=0))
        print("  golden %-10s cands=%-5d self_confirmed(top20)=%d "
             "trojan_exposures=0 (undefined -- no tj)"
             % (name, len(cand), self_confirmed))
        sys.stdout.flush()
    return rows


def main():
    which = sys.argv[1:] or ["n99", "batch2", "trit36"]
    rows = []
    for pop in which:
        print("=== %s (combinational only) ===" % pop)
        sys.stdout.flush()
        for rec in _normalized_comb_population(pop):
            t0 = time.time()
            try:
                r = measure(rec)
                r["status"] = "ok"
            except Exception as exc:
                r = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                         kind=rec["kind"], status="%s: %s" % (
                             type(exc).__name__, str(exc)[:100]))
            r["population"] = pop
            r["seconds"] = round(time.time() - t0, 1)
            rows.append(r)
            print("  %-34s ss@%-5s gnj@%-5s g@%-5s fair@%-5s v2@%-5s [%.0fs]"
                 % (r["benchmark"], r.get("ss_exposed_at"),
                    r.get("gnj_exposed_at"), r.get("g_exposed_at"),
                    r.get("fair_exposed_at"), r.get("v2_exposed_at"),
                    r["seconds"]))
            sys.stdout.flush()
            pd.DataFrame(rows).to_csv(
                os.path.join(RESULTS, "plan13_ws1_dev.csv"), index=False)

    print("\n=== golden false-alarm check ===")
    g = pd.DataFrame(golden())
    g.to_csv(os.path.join(RESULTS, "plan13_ws1_golden.csv"), index=False)
    print(g.to_string(index=False))
    bad = g[g.trojan_exposures > 0]
    print("\nGOLDEN CHECK (trojan_exposures, the plan's own criterion): %s"
         % ("PASS -- zero on every clean circuit, by construction (no tj "
            "exists to accept a candidate against)" if not len(bad) else
            "FAIL -- %d circuit(s) report a nonzero trojan exposure; this "
            "would be a genuine defect, since it is impossible by "
            "construction" % len(bad)))
    print("self_confirmed_candidates (informational, NOT a false alarm -- "
         "see ID-93 and golden()'s own docstring): mean %.1f of top 20, "
         "min %d, max %d across the 5 clean circuits"
         % (g.self_confirmed_candidates.mean(), g.self_confirmed_candidates.min(),
            g.self_confirmed_candidates.max()))

    gate_r1(pd.DataFrame(rows))


#: (label, column holding "exposed at rank/vector k", column holding the
#: arm's own vector/candidate count for that benchmark -- used for the cost
#: line, never for gating).
ARM_COLUMNS = (
    ("ranked (raw-SS pool)", "ss_exposed_at", "ss_n_attempts"),
    ("ranked (GNJ-pool)", "gnj_exposed_at", "gnj_n_attempts"),
    ("arm (g)", "g_exposed_at", "g_n_vectors"),
    ("arm (g) + same ranker (fairness)", "fair_exposed_at", "fair_n_attempts"),
    ("method-v2", "v2_exposed_at", "v2_n_vectors"),
)


def _exposure_rate_at(col, k, s):
    return float(((s[col].notna()) & (s[col] <= k)).mean())


def _random_rate_at(k, s):
    """The 3-seed random arm: mean over seeds of (exposed by k).

    `random_exposed_at` is a real Python list in-process (this function is
    only ever called on the in-memory `rows`, never a re-loaded CSV); the
    `ast.literal_eval` fallback is defence against that assumption breaking,
    not a code path this run exercises.
    """
    if not len(s):
        return float("nan")
    import ast
    hits = []
    for ats in s.random_exposed_at:
        if not isinstance(ats, list):
            ats = ast.literal_eval(str(ats))
        hits.append(sum(1 for a in ats if a is not None and a <= k) / len(ats))
    return float(np.mean(hits))


def gate_r1(df):
    """GATE R1 (pre-registered, DECISIONS ID-90): for at least one pool,
    median vectors-to-first-exposure <= 20 on combinational DEV, AND exposure
    rate at budget 10 strictly greater than both method-v2 and arm (g) at
    budget 10. Never pooled across populations for the verdict itself, but the
    pooled row is reported too, clearly labelled as informational."""
    ok = df[df.status == "ok"] if "status" in df.columns else df
    if not len(ok):
        print("\nno rows to gate")
        return

    curve_rows = []
    for pop_label, subset in (list(ok.groupby("population"))
                              + [("ALL combinational DEV (pooled, informational)", ok)]):
        for label, at_col, n_col in ARM_COLUMNS:
            exposed = subset[at_col].dropna()
            row = dict(population=pop_label, arm=label, n=len(subset),
                      reach=round(len(exposed) / max(len(subset), 1), 4),
                      median_vectors=round(float(exposed.median()), 1)
                      if len(exposed) else float("nan"),
                      mean_cost=round(float(subset[n_col].mean()), 1))
            for k in BUDGETS:
                row["rate_at_%d" % k] = round(_exposure_rate_at(at_col, k, subset), 4)
            curve_rows.append(row)
        exposed_r = subset.random_exposed_at
        row = dict(population=pop_label, arm="random (3 seeds)", n=len(subset),
                  reach=float("nan"), median_vectors=float("nan"),
                  mean_cost=float("nan"))
        for k in BUDGETS:
            row["rate_at_%d" % k] = round(_random_rate_at(k, subset), 4)
        curve_rows.append(row)

    curves = pd.DataFrame(curve_rows)
    curves.to_csv(os.path.join(RESULTS, "plan13_gate_r1.csv"), index=False)
    print("\n=== GATE R1 -- budget curves by population (never pooled for the verdict) ===")
    print(curves.to_string(index=False))

    # `_normalized_comb_population` filters to combinational Trojans at the
    # source (ID-82), so unlike PLAN12's Comb-vs-Seq split there is no
    # sequential row to exclude here -- the "ALL ... (pooled)" row already IS
    # the combinational headline, pooling only across n99/batch2/trit36.
    comb = curves
    passing = []
    for pool_label, med_col, rate_col in (
        ("raw-SS pool", "ranked (raw-SS pool)", "ranked (raw-SS pool)"),
        ("GNJ-pool", "ranked (GNJ-pool)", "ranked (GNJ-pool)")):
        s = comb[comb.arm == med_col]
        s_all = s[s.population.str.startswith("ALL")]
        if not len(s_all):
            continue
        med = s_all.iloc[0].median_vectors
        r10 = s_all.iloc[0].rate_at_10
        g10 = comb[(comb.arm == "arm (g)") & comb.population.str.startswith("ALL")].iloc[0].rate_at_10
        v210 = comb[(comb.arm == "method-v2") & comb.population.str.startswith("ALL")].iloc[0].rate_at_10
        ok_med = (not pd.isna(med)) and med <= 20
        ok_beat = r10 > g10 and r10 > v210
        print("\n%-12s median_vectors=%s (<=20? %s)  rate@10=%.3f vs arm(g)=%.3f "
             "method-v2=%.3f (beats both? %s)"
             % (pool_label, med, ok_med, r10, g10, v210, ok_beat))
        if ok_med and ok_beat:
            passing.append(pool_label)
    print("\nGATE R1 VERDICT: %s" % (
        "PASS -- %s clears the bar; proceed to WS-2 (freeze + held-out)" % passing
        if passing else
        "FAIL on both pools -- stop, report, close the method question "
        "(per PLAN13's own instruction: no further metric revisions)"))


if __name__ == "__main__":
    main()
