#!/usr/bin/env python3
"""PLAN20 WS-1 -- the SS-pool + aligned objective arm, external only.

Every prior campaign's "ranked (raw-SS pool)" arm (`ss_exposed_at` in
`results/plan13_heldout_batch3.csv`, `plan13_heldout_trit.csv`, `plan15_
ws2_trusthub.csv`, `plan15_ws3_ablation.csv`) used `src.rank.first_exposure`
-- the ORIGINAL combined objective, never the aligned one (ID-108). This
means improved-COTD's own SS front end has never been measured against
the SAME objective this project's frozen configuration and COP-primary
both use, on ANY population -- not just the four PLAN20's own "missing
on" table names. Computing it fresh on ALL FIVE external populations,
including `trit_comb`/`trusthub`, is the only way to make this an
apples-to-apples front-end comparison (a deliberate, disclosed departure
from PLAN20's own table, recorded in DECISIONS ID-124: reusing the OLD
non-aligned `trit_comb` numbers next to NEW aligned numbers for the other
four would silently compare two different objectives).

Budget: K_MAX=100, RANK_BUDGET_S=180.0 -- this project's own standing
default (used unchanged since PLAN9), so this first pass is directly
comparable to every existing COP/g-sim k_max=100 number. `plan20_ws1_
extend.py` extends whichever cells (SS included) do not expose within
this budget.

Writes `results/plan20_ss_pool_trit_comb.csv`, `..._trit2.csv`,
`..._trit3.csv`, `..._trit4.csv`, `..._trusthub.csv`.
"""
import functools
import os
import re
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
from src.trojanatpg.targets import ss_targets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan13_ws1_dev import _on_confirmed
from plan13_ws2_heldout import _stratified_trit_combinational
from plan15_ws2_trusthub import _on_confirmed_trusthub
from plan16_ws6_heldout2 import _trit2_population
from plan17_ws2_heldout3 import _trit3_population
from plan19_ws3_eval import _trit4_population

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def ss_nets(c, sc):
    keys, X = sc.signal_values()
    cotd = improved_cotd(X, seed=0)
    return {t.net for t in ss_targets(c, sc, cotd.ss, keys)}, len(cotd.ss)


def measure(c, trigger_id, on_confirmed, k_max=K_MAX, budget_s=RANK_BUDGET_S):
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    f1_of, f2_of = _feature_fns(c, sc)

    t0 = time.time()
    nets, n_ss = ss_nets(c, sc)
    front_end_seconds = round(time.time() - t0, 4)

    cand = localize_feature_boundary(c, nets, f1_of, f2_of, variant="f2")
    t0 = time.time()
    res = first_exposure_aligned(c, cand, sc, sources, obs, k_max=k_max,
                                 on_confirmed=on_confirmed, budget_s=budget_s)
    seconds = round(time.time() - t0, 1)

    return dict(ss_list_size=len(nets), n_ss_raw=n_ss, n_cands=len(cand),
               trigger_in_list=trigger_id in nets,
               ss_aligned_exposed_at=res.exposed_at,
               ss_aligned_n_attempts=len(res.attempts),
               ss_aligned_seconds=seconds,
               ss_aligned_truncated=res.truncated,
               front_end_seconds=front_end_seconds)


def _run(pop, gen, out_csv, on_confirmed_fn, status_label):
    rows = []
    for rec in gen:
        c = rec["circuit_obj"]
        tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
        t0 = time.time()
        try:
            r = measure(c, rec["trigger_root"], on_confirmed_fn(c, tj))
            r["status"] = "ok"
        except Exception as exc:
            r = dict(status="%s: %s" % (type(exc).__name__, str(exc)[:120]))
        r.update(population=pop, benchmark=rec["benchmark"], circuit=rec["circuit"],
                 heldout_status=status_label, seconds=round(time.time() - t0, 1))
        rows.append(r)
        print("  [%s] %-28s ss_aligned@=%s (%dcands) [%.1fs]"
             % (pop, r["benchmark"], r.get("ss_aligned_exposed_at"),
                r.get("n_cands", 0), r["seconds"]))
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
    print("=== PLAN20 WS-1 -- SS-pool + aligned objective, external only ===\n")

    print("-- trit_comb (DEV) --")
    _run("trit_comb", _stratified_trit_combinational(),
        "plan20_ss_pool_trit_comb.csv", _on_confirmed, "DEV")

    print("\n-- trit2 (sealed held-out, ID-110) --")
    _run("trit2", _trit2_population(), "plan20_ss_pool_trit2.csv",
        _on_confirmed, "SEALED_HELDOUT")

    print("\n-- trit3 (sealed held-out, ID-114) --")
    _run("trit3", _trit3_population(), "plan20_ss_pool_trit3.csv",
        _on_confirmed, "SEALED_HELDOUT")

    print("\n-- trit4 (sealed held-out, ID-121) --")
    _run("trit4", _trit4_population(), "plan20_ss_pool_trit4.csv",
        _on_confirmed, "SEALED_HELDOUT")

    print("\n-- trusthub (DEV, confirmatory) --")
    rows = []
    for rec, info in _trusthub_gen():
        c = rec["circuit_obj"]
        t0 = time.time()
        try:
            r = measure(c, rec["trigger_root"], _on_confirmed_trusthub(c, info))
            r["status"] = "ok"
        except Exception as exc:
            r = dict(status="%s: %s" % (type(exc).__name__, str(exc)[:120]))
        r.update(population="trusthub", benchmark=rec["benchmark"], circuit=rec["circuit"],
                 heldout_status="DEV", seconds=round(time.time() - t0, 1))
        rows.append(r)
        print("  [trusthub] %-28s ss_aligned@=%s (%dcands) [%.1fs]"
             % (r["benchmark"], r.get("ss_aligned_exposed_at"), r.get("n_cands", 0),
                r["seconds"]))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, "plan20_ss_pool_trusthub.csv"),
                                  index=False)

    print("\n=== WS-1 SS-pool done ===")


if __name__ == "__main__":
    main()
