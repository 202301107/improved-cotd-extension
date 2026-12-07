#!/usr/bin/env python3
"""Runs the REAL pipeline (COP, SCOAP, improved-COTD+GNJ, F2 ranking, the
aligned SAT query, simulation) on the illustrative Trojan-inserted circuit
and dumps every intermediate value the video needs to video_build/
pipeline_trace.json. No value in the video's rendering step is invented --
everything traces back to a field in this JSON, which traces back to a real
module call.
"""
import json
import os
import pickle
import sys
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # repo root
sys.path.insert(0, REPO_ROOT)
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np

from src.cop.analysis import controllability, rarity
from src.scoap.analysis import analyze
from src.sim.scan import make_scan
from src.sim.justify import justification_sources
from src.bridge.adapter import evaluate_many


def random_rows(circuit, n, rng):
    names = [circuit.nets[p] for p in circuit.pis]
    return [{nm: int(v) for nm, v in zip(names, rng.integers(0, 2, len(names)))}
            for _ in range(n)]
from src.eval.exposure import arm_observation
from src.cotd.cotd import improved_cotd
from src.rank.frontends import front_end_nets
from src.localize.feature_boundary import localize_feature_boundary
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.rank.aligned import first_exposure_aligned
from src.trojan.platform import ht_signal_set
import functools

HERE = os.path.dirname(os.path.abspath(__file__))
VB = os.path.join(HERE, "data")


def main():
    with open(os.path.join(VB, "illustrative_tampered.pkl"), "rb") as f:
        c = pickle.load(f)
    tj = json.load(open(os.path.join(VB, "illustrative_trojan.json")))

    trace = dict(circuit=dict(
        name=c.name, n_gates=len(c.gates), n_nets=len(c.nets),
        n_pis=len(c.pis), n_pos=len(c.pos),
        gates=[dict(type=g.type, name=g.name, ins=[c.nets[n] for n in g.ins],
                    out=c.nets[g.out], ht=g.ht) for g in c.gates],
        pis=[c.nets[n] for n in c.pis], pos=[c.nets[n] for n in c.pos],
    ))
    trace["trojan"] = tj

    # ---- stage 1: SCOAP + COP -------------------------------------------
    sc = analyze(c, make_scan(c, "FS"))
    p1 = controllability(c)
    rar = rarity(p1)
    net_stats = []
    for n in range(len(c.nets)):
        net_stats.append(dict(net=c.nets[n], cc0=float(sc.cc0[n]), cc1=float(sc.cc1[n]),
                              co=float(sc.co_net[n]), cop_p1=float(p1[n]), cop_rarity=float(rar[n])))
    trace["net_stats"] = net_stats

    # ---- stage 2: improved-COTD + GNJ suspicious set ----------------------
    keys, X = sc.signal_values()
    cotd = improved_cotd(X, seed=0)
    pos = {k: i for i, k in enumerate(keys)}
    gt = ht_signal_set(c)
    ht_idx = {pos[k] for k in gt if k in pos}
    ss_net_names = sorted({c.nets[k[1]] for k in (keys[i] for i in cotd.ss) if k[0] == "net"})
    trace["cotd"] = dict(ss_size=len(cotd.ss), n_signals=len(keys),
                         ht_in_ss=len(set(cotd.ss) & ht_idx), ht_total=len(ht_idx),
                         ss_net_names=ss_net_names)

    # ---- stage 3: COP front end + F2 ranking ------------------------------
    nets_cop, cost = front_end_nets(c, "cop")
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    candidates = localize_feature_boundary(c, nets_cop, f1_of, f2_of, variant="f2")
    cand_rows = []
    for rank, cand in enumerate(candidates[:15], start=1):
        cand_rows.append(dict(rank=rank, t=c.nets[cand.t], v=cand.v, gate=c.nets[cand.gate],
                              f2=float(f2_of(cand.t))))
    trace["candidates"] = dict(n_total=len(candidates), top15=cand_rows,
                               cop_list_size=len(nets_cop), cop_cost_seconds=cost.get("front_end_seconds"))

    # ---- stage 4: the aligned fire-and-expose SAT query --------------------
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    trigger_root_name = tj["trigger_net"]  # net id in the trojan's own circuit index? use trigger_names
    t0 = time.time()
    res = first_exposure_aligned(c, candidates, sc, sources, obs, k_max=100,
                                 on_confirmed=None, budget_s=60)
    search_seconds = time.time() - t0
    attempts = []
    for a in res.attempts:
        attempts.append(dict(rank=a.rank, t=c.nets[a.t], v=a.v, gate=c.nets[a.gate],
                             verdict=a.verdict))
    trace["search"] = dict(exposed_at=res.exposed_at, n_attempts=len(res.attempts),
                           seconds=round(search_seconds, 3), attempts=attempts,
                           winning_row=res.row)

    # ---- stage 5: simulate random vectors (the "dormant" montage) ---------
    rng = np.random.default_rng(0)
    rand_rows = random_rows(c, 20, rng)
    sim_out = evaluate_many(c, rand_rows)
    trig_name = tj["trigger_names"]
    trig_net_ids = [c.net_id[n] for n in trig_name]
    rare_vals = tj["rare_values"]
    fired = []
    for i in range(20):
        vals = [int(sim_out[c.nets[n]][i]) for n in trig_net_ids]
        fired.append(vals == rare_vals)
    trace["random_montage"] = dict(n_vectors=20, trigger_names=trig_name,
                                   rare_values=rare_vals, fired=fired,
                                   any_fired=any(fired))

    # ---- stage 6: confirmed exposure, corruption path to an output --------
    if res.row is not None:
        confirm_out = evaluate_many(c, [res.row])
        po_vals = {c.nets[n]: int(confirm_out[c.nets[n]][0]) for n in c.pos}
        trig_vals = {n: int(confirm_out[n][0]) for n in trig_name}
        trace["exposure"] = dict(winning_vector=res.row, po_values=po_vals,
                                 trigger_values=trig_vals)
    else:
        trace["exposure"] = None

    with open(os.path.join(VB, "pipeline_trace.json"), "w") as f:
        json.dump(trace, f, indent=1)
    print("wrote", os.path.join(VB, "pipeline_trace.json"))
    print("SS size:", trace["cotd"]["ss_size"], "/", trace["cotd"]["n_signals"])
    print("exposed_at:", trace["search"]["exposed_at"], "of", trace["search"]["n_attempts"], "attempts")
    print("random montage any fired:", trace["random_montage"]["any_fired"])


if __name__ == "__main__":
    main()
