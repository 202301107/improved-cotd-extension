#!/usr/bin/env python3
"""Post-hoc experiment for the paper (NOT pre-registered; the external sets
below were already spent by PLAN13-21, so this is descriptive only).

Question: every evaluated COP arm so far borrowed its shortlist SIZE from the
simulation front end (`cop_nets_size_matched`). Does a purely analytic variant
-- shortlist = nets whose COP probability satisfies min(p, 1-p) < theta, same
theta = 0.10 the simulation front end uses, no simulation anywhere -- behave
the same, and what does each stage cost?

Per benchmark this records the exposure rank of the fully analytic pipeline
(COP threshold shortlist -> F2-ranked merge-gate candidates -> aligned SAT
query -> simulation check; K_MAX = 100, 180 s, the project's standing
protocol) and wall-clock time per stage, plus the simulation front end's own
time and list on the same circuit for comparison. No src/ module is modified.

Run from anywhere; imports the pipeline from the repository root.
"""
import functools
import os
import sys
import time
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # repo root
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts"))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import pandas as pd

from src.benchmarks import RESULTS
from src.cop.analysis import controllability, rarity
from src.eval.exposure import arm_observation
from src.eval.trusthub_eval import analyze_trojan
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.parser.trusthub import load_trusthub
from src.rank.aligned import first_exposure_aligned
from src.rank.frontends import THETA, gsim_nets
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan

from plan13_ws1_dev import _on_confirmed
from plan13_ws2_heldout import _stratified_trit_combinational
from plan15_ws2_trusthub import _on_confirmed_trusthub
from plan16_ws6_heldout2 import _trit2_population
from plan17_ws2_heldout3 import _trit3_population
from plan19_ws3_eval import _trit4_population

K_MAX, BUDGET_S = 100, 180.0
OUT = os.path.join(os.path.dirname(HERE), "data", "cop_native_external.csv")
os.makedirs(os.path.dirname(OUT), exist_ok=True)


def measure(c, trigger_id, on_confirmed):
    t = time.perf_counter()
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f1_of = functools.partial(f1_primary, c, sc, cache={})
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    t_scoap = time.perf_counter() - t

    t = time.perf_counter()
    r = rarity(controllability(c))
    nets = {n for n in c.active_nets() if r[n] < THETA}
    t_cop = time.perf_counter() - t

    t = time.perf_counter()
    g = gsim_nets(c)                      # timing + overlap only; never used to build candidates
    t_gsim = time.perf_counter() - t

    t = time.perf_counter()
    cands = localize_feature_boundary(c, nets, f1_of, f2_of, variant="f2")
    t_rank = time.perf_counter() - t

    obs = list(arm_observation(c, "realistic"))
    t = time.perf_counter()
    res = first_exposure_aligned(c, cands, sc, sources, obs, k_max=K_MAX,
                                 on_confirmed=on_confirmed, budget_s=BUDGET_S)
    t_search = time.perf_counter() - t
    return dict(n_gates=len(c.gates), n_nets=len(c.active_nets()),
                cop_list=len(nets), gsim_list=len(g), overlap=len(nets & g),
                trigger_in_cop_list=trigger_id in nets, trigger_in_gsim_list=trigger_id in g,
                n_candidates=len(cands), exposed_at=res.exposed_at, n_attempts=len(res.attempts),
                truncated=res.truncated, t_scoap=round(t_scoap, 4), t_cop=round(t_cop, 4),
                t_gsim=round(t_gsim, 4), t_rank=round(t_rank, 4), t_search=round(t_search, 3))


def run(pop, gen, cb, rows, trusthub=False):
    done = {(r["population"], r["benchmark"]) for r in rows}
    for item in gen:
        rec, info = item if trusthub else (item, None)
        if (pop, rec["benchmark"]) in done:
            continue
        c = rec["circuit_obj"]
        t0 = time.time()
        try:
            if trusthub:
                r = measure(c, rec["trigger_root"], cb(c, info))
            else:
                tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
                r = measure(c, rec["trigger_root"], cb(c, tj))
            r["status"] = "ok"
        except Exception as exc:
            r = dict(status="%s: %s" % (type(exc).__name__, str(exc)[:120]))
        r.update(population=pop, benchmark=rec["benchmark"], circuit=rec["circuit"], seconds=round(time.time() - t0, 1))
        rows.append(r)
        print("[%s] %-26s exposed@=%s cop=%s gsim=%s cands=%s  t_cop=%.3f t_gsim=%.3f t_search=%.1f"
              % (pop, r["benchmark"], r.get("exposed_at"), r.get("cop_list"), r.get("gsim_list"),
                 r.get("n_candidates"), r.get("t_cop", 0), r.get("t_gsim", 0), r.get("t_search", 0)))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(OUT, index=False)


def trusthub_gen():
    elig = pd.read_csv(os.path.join(RESULTS, "plan15_eligibility.csv"))
    for name in elig[elig.eligible].benchmark:
        c = load_trusthub(name)
        info = analyze_trojan(c)
        yield dict(benchmark=name, circuit=name, circuit_obj=c, trigger_root=info["trigger_net"]), info


def main():
    rows = pd.read_csv(OUT).to_dict("records") if os.path.exists(OUT) else []   # resume
    rows = [r for r in rows if r.get("status") == "ok"]
    run("trusthub", trusthub_gen(), _on_confirmed_trusthub, rows, trusthub=True)
    run("trit_comb", _stratified_trit_combinational(), _on_confirmed, rows)
    run("trit3", _trit3_population(), _on_confirmed, rows)
    run("trit4", _trit4_population(), _on_confirmed, rows)
    run("trit2", _trit2_population(), _on_confirmed, rows)
    print("DONE", len(rows))


if __name__ == "__main__":
    main()
