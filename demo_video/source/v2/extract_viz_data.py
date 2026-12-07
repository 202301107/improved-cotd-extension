#!/usr/bin/env python3
"""Adds the extra REAL quantities the v2 explainer visuals need to
video_build/pipeline_trace.json under the key "viz": per-net logic depth,
SCOAP CC, the per-depth typical CC and F2 residual (src/features/f2.py), the
COP shortlist, the active-net count, and the golden-vs-infected comparison
under the solver's winning vector. Nothing here is hand-typed; every value
comes from a project module call on the committed illustrative circuit.
"""
import functools
import json
import os
import pickle
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
COMMON = os.path.join(os.path.dirname(HERE), "common")
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))  # repo root
sys.path.insert(0, REPO_ROOT)
sys.path.insert(0, COMMON)
os.environ.setdefault("OMP_NUM_THREADS", "4")

import importlib.util
import numpy as np

from src.bridge.adapter import evaluate_many
from src.features import expected_cc_by_level, f2_residual, levels
from src.rank.frontends import front_end_nets
from src.scoap.analysis import analyze
from src.sim.scan import make_scan

VB = os.path.join(COMMON, "data")


def main():
    spec = importlib.util.spec_from_file_location("mk", os.path.join(COMMON, "make_illustrative_circuit.py"))
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)

    trace = json.load(open(os.path.join(VB, "pipeline_trace.json")))
    c = pickle.load(open(os.path.join(VB, "illustrative_tampered.pkl"), "rb"))
    golden = mk.build_circuit()

    sc = analyze(c, make_scan(c, "FS"))
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    active = c.active_nets()
    per_net = {}
    for n in active:
        f2 = f2_residual(sc, n, lv, exp)
        per_net[c.nets[n]] = dict(level=int(lv[n]), cc=float(sc.cc(n)),
                                  f2=None if f2 is None else float(f2))

    nets_cop, _ = front_end_nets(c, "cop")
    row = trace["search"]["winning_row"]
    g_row = {k: v for k, v in row.items() if k in golden.net_id}
    og = evaluate_many(golden, [g_row])
    ot = evaluate_many(c, [row])
    outs = {}
    for n in golden.pos:
        nm = golden.nets[n]
        outs[nm] = dict(golden=int(og[nm][0]), infected=int(ot[nm][0]))
    victim = trace["trojan"]["victim_name"]

    trace["viz"] = dict(
        per_net=per_net,
        expected_by_level=[None if np.isnan(x) else float(x) for x in exp],
        n_active_nets=len(active),
        cop_shortlist=sorted(c.nets[n] for n in nets_cop),
        outputs=outs,
        victim_golden=int(og[victim][0]),
        victim_infected=int(ot[victim][0]),
        winning_row=row,
    )
    json.dump(trace, open(os.path.join(VB, "pipeline_trace.json"), "w"), indent=1)
    diff = [k for k, v in outs.items() if v["golden"] != v["infected"]]
    print("viz data written. active nets:", len(active), " shortlist:", len(nets_cop),
          " outputs that differ golden vs infected:", diff)


if __name__ == "__main__":
    main()


def add_f2_demo():
    """A larger benchmark (with a real inserted Trojan) so the per-depth typical
    CC has enough nets per level to show the rising median F2 relies on."""
    from src.trojan.campaign import load_tampered, suite_names
    from src.trojan.platform import ht_signal_set
    name = suite_names("Seq")[0]
    c = load_tampered(name)
    sc = analyze(c, make_scan(c, "FS"))
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    ht = {k[1] for k in ht_signal_set(c) if k[0] == "net"}
    pts = []
    for n in c.active_nets():
        f2 = f2_residual(sc, n, lv, exp)
        if f2 is None:
            continue
        pts.append([int(lv[n]), float(sc.cc(n)), float(f2), int(n in ht)])
    trace = json.load(open(os.path.join(VB, "pipeline_trace.json")))
    trace["f2_demo"] = dict(benchmark=name, points=pts,
                            expected_by_level=[None if np.isnan(x) else float(x) for x in exp])
    json.dump(trace, open(os.path.join(VB, "pipeline_trace.json"), "w"), indent=1)
    top = sorted(pts, key=lambda p: -p[2])[:5]
    print("f2_demo", name, "n=", len(pts), "max depth", max(p[0] for p in pts), "top F2 pts [level,cc,f2,isHT]:", top)
    print("expected by level (first 25):", [None if np.isnan(x) else round(float(x)) for x in exp[:25]])


if __name__ == "__main__":
    add_f2_demo()


def add_ranked():
    """Top candidates with correct names: each is a merge gate with a trigger-side
    input t and a victim-side input v, ranked by the F2 contrast F2(t) - F2(v)."""
    from src.features.f1 import f1_primary
    from src.localize.feature_boundary import localize_feature_boundary
    from src.rank.activate import _rare_value
    trace = json.load(open(os.path.join(VB, "pipeline_trace.json")))
    c = pickle.load(open(os.path.join(VB, "illustrative_tampered.pkl"), "rb"))
    sc = analyze(c, make_scan(c, "FS"))
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f1_of = functools.partial(f1_primary, c, sc, cache={})
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    nets_cop, _ = front_end_nets(c, "cop")
    cands = localize_feature_boundary(c, nets_cop, f1_of, f2_of, variant="f2")
    rows = []
    for r, k in enumerate(cands[:8], start=1):
        g = c.gates[k.gate]
        rows.append(dict(rank=r, gate=g.name, gate_out=c.nets[g.out], gate_type=g.type, gate_is_ht=bool(g.ht),
                         t=c.nets[k.t], v=c.nets[k.v], f2_t=k.f2_t, f2_v=k.f2_v,
                         contrast=k.f2_t - k.f2_v, forced=int(_rare_value(sc, k.t)),
                         t_is_ht=bool(c.driver.get(k.t) is not None and c.gates[c.driver[k.t]].ht)))
    trace["viz"]["ranked"] = rows
    json.dump(trace, open(os.path.join(VB, "pipeline_trace.json"), "w"), indent=1)
    for x in rows[:6]:
        print(x["rank"], x["gate"], x["gate_type"], "t=", x["t"], round(x["f2_t"], 1), "v=", x["v"], round(x["f2_v"], 1), "contrast", round(x["contrast"], 1), "forced", x["forced"], "ht gate", x["gate_is_ht"])


if __name__ == "__main__":
    add_ranked()
