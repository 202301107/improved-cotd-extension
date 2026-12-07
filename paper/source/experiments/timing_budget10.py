#!/usr/bin/env python3
"""Post-hoc timing experiment for the paper (descriptive; external sets already spent).

(1) End-to-end wall-clock time per design at the deployed budget (10 candidates),
    for two otherwise identical pipelines that differ only in the front end:
      cop  : analytic shortlist, min(p,1-p) < 0.10 from COP        (no simulation)
      gsim : empirical shortlist, 2,048 random patterns, same 0.10 threshold
    Stages timed separately: SCOAP/levels, front end, ranking, SAT search (<= 10 candidates).
(2) Front-end cost versus number of random patterns N on one instance per host
    circuit, against the single COP pass.
No src/ module is modified.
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

import numpy as np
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
from src.rank.frontends import THETA, gsim_nets, gsim_p1
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan

from plan13_ws1_dev import _on_confirmed
from plan13_ws2_heldout import _stratified_trit_combinational
from plan15_ws2_trusthub import _on_confirmed_trusthub
from plan16_ws6_heldout2 import _trit2_population
from plan17_ws2_heldout3 import _trit3_population
from plan19_ws3_eval import _trit4_population

BUDGET = 10
DATA = os.path.join(os.path.dirname(HERE), "data")
OUT = os.path.join(DATA, "timing_budget10.csv")
OUT_N = os.path.join(DATA, "frontend_vs_patterns.csv")
N_SWEEP = [256, 1024, 2048, 8192, 32768]
seen_hosts = {}


def measure(c, on_confirmed):
    t = time.perf_counter()
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f1_of = functools.partial(f1_primary, c, sc, cache={})
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    obs = list(arm_observation(c, "realistic"))
    row = dict(n_gates=len(c.gates), t_prepare=round(time.perf_counter() - t, 4))
    for arm in ("cop", "gsim"):
        t = time.perf_counter()
        if arm == "cop":
            r = rarity(controllability(c))
            nets = {n for n in c.active_nets() if r[n] < THETA}
        else:
            nets = gsim_nets(c)
        t_fe = time.perf_counter() - t
        t = time.perf_counter()
        cands = localize_feature_boundary(c, nets, f1_of, f2_of, variant="f2")
        t_rank = time.perf_counter() - t
        t = time.perf_counter()
        res = first_exposure_aligned(c, cands, sc, sources, obs, k_max=BUDGET, on_confirmed=on_confirmed, budget_s=180.0)
        t_search = time.perf_counter() - t
        row.update({arm + "_list": len(nets), arm + "_exposed_at": res.exposed_at, arm + "_attempts": len(res.attempts),
                    arm + "_t_fe": round(t_fe, 4), arm + "_t_rank": round(t_rank, 4), arm + "_t_search": round(t_search, 4)})
    return row


def sweep(c, host, rows_n):
    if host in seen_hosts:
        return
    seen_hosts[host] = True
    reps = []
    for _ in range(5):
        t = time.perf_counter(); controllability(c); reps.append(time.perf_counter() - t)
    rows_n.append(dict(host=host, n_gates=len(c.gates), method="COP", n_patterns=0, seconds=float(np.median(reps))))
    for n in N_SWEEP:
        reps = []
        for k in range(3 if n <= 2048 else 1):
            t = time.perf_counter(); gsim_p1(c, n=n, seed=k); reps.append(time.perf_counter() - t)
        rows_n.append(dict(host=host, n_gates=len(c.gates), method="simulation", n_patterns=n, seconds=float(np.median(reps))))
    pd.DataFrame(rows_n).to_csv(OUT_N, index=False)


def run(pop, gen, cb, rows, rows_n, trusthub=False):
    for item in gen:
        rec, info = item if trusthub else (item, None)
        c = rec["circuit_obj"]
        if trusthub:
            r = measure(c, cb(c, info))
        else:
            tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
            r = measure(c, cb(c, tj))
        r.update(population=pop, benchmark=rec["benchmark"], circuit=rec["circuit"])
        rows.append(r)
        pd.DataFrame(rows).to_csv(OUT, index=False)
        if not trusthub:
            sweep(c, rec["circuit"], rows_n)
        print(pop, rec["benchmark"], r["cop_exposed_at"], r["gsim_exposed_at"], r["cop_t_fe"], r["gsim_t_fe"], r["cop_t_search"])
        sys.stdout.flush()


def trusthub_gen():
    elig = pd.read_csv(os.path.join(RESULTS, "plan15_eligibility.csv"))
    for name in elig[elig.eligible].benchmark:
        c = load_trusthub(name)
        info = analyze_trojan(c)
        yield dict(benchmark=name, circuit=name, circuit_obj=c, trigger_root=info["trigger_net"]), info


def main():
    rows, rows_n = [], []
    run("trusthub", trusthub_gen(), _on_confirmed_trusthub, rows, rows_n, trusthub=True)
    run("trit_comb", _stratified_trit_combinational(), _on_confirmed, rows, rows_n)
    run("trit3", _trit3_population(), _on_confirmed, rows, rows_n)
    run("trit4", _trit4_population(), _on_confirmed, rows, rows_n)
    run("trit2", _trit2_population(), _on_confirmed, rows, rows_n)
    print("DONE", len(rows))


if __name__ == "__main__":
    main()
