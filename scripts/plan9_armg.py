#!/usr/bin/env python3
"""PLAN9 WS-B1 -- arm (g): the rare-net-paradigm baseline.

The baseline reviewers will demand.  MERO (Chakraborty et al., CHES 2009) and
TARMAC (Lyu & Mishra, ASP-DAC'20) both begin from the same front end: simulate
random patterns, estimate each net's signal probability, call a net *rare* when
its less-likely value has probability below a threshold, and target the rare
nets at their rare values.  Arm (g) reproduces **that front end** and then hands
the rare-net list to the SAME stuck-at reduction, the SAME unmodified PODEM and
the SAME budget protocol as our method.

**What this is and is not** (ID-57).  It is a *rare-net-paradigm proxy*: it
isolates the one thing that differs between the paradigms -- how targets are
chosen (simulation-based rareness vs static SCOAP clustering).  It is NOT a MERO
reimplementation (no N-detect perturbation) and NOT a TARMAC reimplementation
(no clique cover over the co-satisfiability graph); the machinery cost of the
latter is bounded separately in B1s.

Front end, label-free:  N random patterns (recorded), per-net p(1), rareness
threshold theta = 0.10 with a sensitivity point at 0.05, rare polarity = the
less-likely value.  Cost recorded in seconds, against SCOAP's milliseconds.

**GATE B1 is pre-registered** (PLAN9 B1.4) and is written whichever way it
lands.  Writes one CSV per population:
``results/plan9_armg_inhouse25.csv``, ``results/plan9_armg_n99.csv``,
``results/plan9_armg_trusthub.csv``, ``results/plan9_armg_trit.csv``.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import RESULTS
from src.bridge.adapter import evaluate_many, load_vendored
from src.cotd.cotd import improved_cotd
from src.scoap.analysis import analyze
from src.sim.scan import make_scan
from src.trojanatpg.targets import ss_targets, to_faults

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import SEED, podem_patterns, random_rows, rows_from_patterns
from plan9_populations import load

#: Front-end parameters, fixed before any result (ID-57).
N_PATTERNS = 2048
THETA = 0.10
THETA_SENS = 0.05
RANDOM_SEEDS = (1, 2, 3)


class RareTarget:
    """Duck-types the fields ``to_faults`` reads from an SS target."""
    __slots__ = ("net", "name", "rare", "stuck")

    def __init__(self, net, name, rare):
        self.net, self.name, self.rare, self.stuck = net, name, rare, 1 - rare


def rare_net_front_end(c, n=N_PATTERNS, seed=17):
    """The MERO/TARMAC front end.  Label-free: sees the circuit only."""
    t0 = time.time()
    rng = np.random.default_rng(seed)
    names = [c.nets[m] for m in c.pis] + [c.nets[c.gates[gi].out] for gi in c.dffs]
    rows = [{nm: int(v) for nm, v in zip(names, rng.integers(0, 2, len(names)))}
            for _ in range(n)]
    val = evaluate_many(c, rows)
    p1 = {}
    for nid in c.active_nets():
        nm = c.nets[nid]
        if nm in val:
            p1[nid] = float(val[nm].mean())
    out = {}
    for th in (THETA, THETA_SENS):
        rare = []
        for nid, p in p1.items():
            pr = min(p, 1.0 - p)
            if pr < th:
                rare.append(RareTarget(nid, c.nets[nid], 1 if p < 0.5 else 0))
        out[th] = rare
    return out, time.time() - t0


def main(population):
    csv = os.path.join(RESULTS, "plan9_armg_%s.csv" % population)
    done = set(pd.read_csv(csv).benchmark) if os.path.exists(csv) else set()
    header = not os.path.exists(csv)
    print("=== PLAN9 B1: arm (g) on %s  [N=%d, theta=%.2f / %.2f] ==="
          % (population, N_PATTERNS, THETA, THETA_SENS))
    sys.stdout.flush()
    for name, c, cone, meta in load(population):
        if name in done:
            continue
        t0 = time.time()
        row = dict(benchmark=name, population=population, kind=meta["kind"],
                   circuit=meta["circuit"], status="ok",
                   frontend_seconds=0.0, scoap_seconds=0.0,
                   n_rare_10=0, n_rare_05=0, n_ss=0,
                   g_vectors=0, g_tar_hits=0, g_tar=0.0,
                   g05_vectors=0, g05_tar_hits=0,
                   method_vectors=0, method_tar_hits=0, method_tar=0.0,
                   random_at_g_budget_mean=0.0, random_at_g_budget_max=0,
                   cone_in_rare_10=False, cone_in_ss=False, seconds=0.0)
        try:
            vc = load_vendored(c)
            # ---- arm (g) front end --------------------------------------
            rare, fe_sec = rare_net_front_end(c)
            row["frontend_seconds"] = round(fe_sec, 3)
            row["n_rare_10"], row["n_rare_05"] = len(rare[THETA]), len(rare[THETA_SENS])
            cone_id = c.net_id[cone]
            row["cone_in_rare_10"] = any(t.net == cone_id for t in rare[THETA])
            for th, key in ((THETA, "g"), (THETA_SENS, "g05")):
                pairs, _ = to_faults(rare[th], vc)
                pats = podem_patterns(vc, pairs)
                vrows = rows_from_patterns(vc, pats, np.random.default_rng(SEED))
                hits = int((evaluate_many(c, vrows)[cone] == 1).sum()) if vrows else 0
                row[key + "_vectors"], row[key + "_tar_hits"] = len(vrows), hits
                if key == "g":
                    row["g_tar"] = round(hits / max(len(vrows), 1), 6)
                    rh = []
                    for s in RANDOM_SEEDS:
                        rr = random_rows(vc, max(len(vrows), 1),
                                         np.random.default_rng(SEED + s))
                        rh.append(int((evaluate_many(c, rr)[cone] == 1).sum()))
                    row["random_at_g_budget_mean"] = round(float(np.mean(rh)), 3)
                    row["random_at_g_budget_max"] = int(max(rh))
            # ---- our method, same protocol, for the matched comparison --
            t1 = time.time()
            sc = analyze(c, make_scan(c, "FS"))
            keys, X = sc.signal_values()
            cotd = improved_cotd(X, seed=0)
            targets = ss_targets(c, sc, cotd.ss, keys)
            row["scoap_seconds"] = round(time.time() - t1, 3)
            row["n_ss"] = len(targets)
            row["cone_in_ss"] = any(t.net == cone_id for t in targets)
            pairs, _ = to_faults(targets, vc)
            pats = podem_patterns(vc, pairs)
            vrows = rows_from_patterns(vc, pats, np.random.default_rng(SEED))
            hits = int((evaluate_many(c, vrows)[cone] == 1).sum()) if vrows else 0
            row["method_vectors"], row["method_tar_hits"] = len(vrows), hits
            row["method_tar"] = round(hits / max(len(vrows), 1), 6)
        except Exception as exc:
            row["status"] = "%s: %s" % (type(exc).__name__, str(exc)[:100])
        row["seconds"] = round(time.time() - t0, 1)
        pd.DataFrame([row]).to_csv(csv, mode="a", index=False, header=header)
        header = False
        print("%-28s rare %4d/%-4d  g: %3d/%-5d  method: %3d/%-5d  rand@g %5.1f  "
              "fe %.1fs vs scoap %.2fs %s"
              % (name, row["n_rare_10"], row["n_ss"], row["g_tar_hits"],
                 row["g_vectors"], row["method_tar_hits"], row["method_vectors"],
                 row["random_at_g_budget_mean"], row["frontend_seconds"],
                 row["scoap_seconds"],
                 "" if row["status"] == "ok" else row["status"][:30]))
        sys.stdout.flush()
    print("\n=== arm (g) on %s: done ===" % population)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "inhouse25")
