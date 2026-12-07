#!/usr/bin/env python3
"""PLAN13 WS-0.2/0.3 -- the GNJ survival diagnostic, run BEFORE the GNJ-pool arm.

The plan's own words: "GNJ-pool's achievable recall cannot exceed the
both-inputs survival rate. State the cap explicitly in DECISIONS before running
the arm, so it is carried into interpretation rather than discovered
afterwards." This script exists to make that number known first.

For every combinational DEV Trojan, GNJ (N=G=R=4, the paper's own fixed
parameters) is run once over the improved-COTD suspicious set, and its
**post-filter set** -- the union of the final round's five clusters
(Top..Low), exactly what `plan10_ws3_symmetric.py` and the phase11/12a scripts
already call "the last round" -- is compared against two pieces of ground
truth:

(a) is the true trigger root inside the GNJ post-filter set?
(b) for the true payload merge gate, are **both** its trigger-side and
    genuine-side inputs inside the GNJ post-filter set?

(b) is the number that matters: the GNJ-pool arm can only ever enumerate a
candidate at a gate where both inputs survived, so (b)'s rate is a hard upper
bound on GNJ-pool's own recall, independent of any scoring or ranking choice
made afterwards.

Writes `results/plan13_gnj_survival.csv` and `results/plan13_gnj_cap.csv`.
"""
import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import RESULTS
from src.gnj.gnj import gnj
from src.scoap.analysis import analyze
from src.sim.scan import make_scan
from src.trojanatpg.targets import ss_targets

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan11_ws2_accuracy import inhouse_population, screen, trit_population
from plan12_ws1_diagnostic import classify_payload_gate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _normalized_comb_population(pop):
    """`trigger_root` + `payload_gate` (a gate index) for every population,
    combinational-only (ID-82).  PLAN12's own `_normalized_population` drops
    `trigger_root` for TRIT (it never needed it), so this is a thin variant
    that keeps both fields this diagnostic actually needs."""
    if pop in ("n99", "batch2"):
        d = os.path.join(ROOT, "benchmarks",
                         "inhouse_n100" if pop == "n99" else "inhouse_batch2")
        for rec in inhouse_population(d):
            if rec["kind"] != "Comb":
                continue
            yield dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                       kind=rec["kind"], circuit_obj=rec["circuit_obj"],
                       leaves=rec["leaves"], payload_gate=rec["payload_gate"],
                       trigger_root=rec["trigger_root"])
    elif pop == "trit36":
        for rec in trit_population():
            name = rec["benchmark"].split("/", 1)[-1]
            if not name.startswith("tc_"):
                continue
            c = rec["circuit_obj"]
            victim_net = rec["attacked"]
            pg = c.driver.get(victim_net) if victim_net is not None else None
            yield dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                       kind=rec["kind"], circuit_obj=c, leaves=rec["leaves"],
                       payload_gate=pg, trigger_root=rec["trigger_root"])
    else:
        raise ValueError(pop)


def measure(rec):
    c = rec["circuit_obj"]
    root = rec["trigger_root"]
    sc = analyze(c, make_scan(c, "FS"))
    keys, X = sc.signal_values()
    from src.cotd.cotd import improved_cotd
    cotd = improved_cotd(X, seed=0)
    ss_nets = {t.net for t in ss_targets(c, sc, cotd.ss, keys)}

    t0 = time.time()
    g = gnj(c, cotd.ss, keys, seed=0)
    gidx = (np.concatenate([cl for cl in g.clusters])
           if g.clusters else np.array([], dtype=int))
    gnj_nets = {t.net for t in ss_targets(c, sc, gidx, keys)}
    gnj_seconds = time.time() - t0

    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
               kind=rec["kind"], n_ss=len(ss_nets), n_gnj=len(gnj_nets),
               shrink=round(len(ss_nets) / max(len(gnj_nets), 1), 2),
               root_in_ss=root in ss_nets, root_in_gnj=root in gnj_nets,
               gnj_seconds=round(gnj_seconds, 1))

    cls = classify_payload_gate(c, rec["payload_gate"], rec["leaves"],
                                trigger_root=root)
    row["payload_gate_known"] = bool(cls["comparable"])
    if cls["comparable"]:
        t_net, v_net = cls["trigger_side"], cls["genuine_side"]
        row["trigger_side_in_ss"] = t_net in ss_nets
        row["genuine_side_in_ss"] = v_net in ss_nets
        row["both_in_ss"] = (t_net in ss_nets) and (v_net in ss_nets)
        row["trigger_side_in_gnj"] = t_net in gnj_nets
        row["genuine_side_in_gnj"] = v_net in gnj_nets
        row["both_in_gnj"] = (t_net in gnj_nets) and (v_net in gnj_nets)
    else:
        for k in ("trigger_side_in_ss", "genuine_side_in_ss", "both_in_ss",
                  "trigger_side_in_gnj", "genuine_side_in_gnj", "both_in_gnj"):
            row[k] = None
    return row


POPULATIONS = ("n99", "batch2", "trit36")


def main():
    which = sys.argv[1:] or list(POPULATIONS)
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
                         status="%s: %s" % (type(exc).__name__, str(exc)[:90]))
            r["population"] = pop
            r["seconds"] = round(time.time() - t0, 1)
            rows.append(r)
            print("  %-34s |SS|=%-6s |GNJ|=%-6s root_gnj=%-6s both_gnj=%-6s [%.0fs]"
                 % (r["benchmark"], r.get("n_ss"), r.get("n_gnj"),
                    r.get("root_in_gnj"), r.get("both_in_gnj"), r["seconds"]))
            sys.stdout.flush()

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(RESULTS, "plan13_gnj_survival.csv"), index=False)

    ok = df[df.status == "ok"]
    known = ok[ok.payload_gate_known == True]  # noqa: E712

    cap_rows = []
    for label, s in [("ALL combinational DEV", ok), ("with known payload gate", known)]:
        if not len(s):
            continue
        row = dict(population=label, n=len(s),
                   mean_ss=round(float(s.n_ss.mean()), 1),
                   mean_gnj=round(float(s.n_gnj.mean()), 1),
                   mean_shrink=round(float(s.shrink.mean()), 2),
                   root_survives_ss=round(float(s.root_in_ss.mean()), 4),
                   root_survives_gnj=round(float(s.root_in_gnj.mean()), 4))
        if label == "with known payload gate":
            row["both_survive_ss"] = round(float(s.both_in_ss.mean()), 4)
            row["both_survive_gnj"] = round(float(s.both_in_gnj.mean()), 4)
        cap_rows.append(row)
    for pop, s in ok.groupby("population"):
        k = s[s.payload_gate_known == True]  # noqa: E712
        row = dict(population="  " + pop, n=len(s),
                   mean_ss=round(float(s.n_ss.mean()), 1),
                   mean_gnj=round(float(s.n_gnj.mean()), 1),
                   mean_shrink=round(float(s.shrink.mean()), 2),
                   root_survives_ss=round(float(s.root_in_ss.mean()), 4),
                   root_survives_gnj=round(float(s.root_in_gnj.mean()), 4))
        if len(k):
            row["both_survive_ss"] = round(float(k.both_in_ss.mean()), 4)
            row["both_survive_gnj"] = round(float(k.both_in_gnj.mean()), 4)
        cap_rows.append(row)
    cap = pd.DataFrame(cap_rows)
    cap.to_csv(os.path.join(RESULTS, "plan13_gnj_cap.csv"), index=False)

    print("\n=== GNJ survival -- the implied recall cap for the GNJ-pool arm ===")
    print(cap.to_string(index=False))
    all_row = cap[cap.population == "with known payload gate"]
    if len(all_row):
        cap_val = float(all_row.iloc[0].both_survive_gnj)
        print("\nIMPLIED CAP: GNJ-pool's top-k recall (any k) cannot exceed "
             "%.1f%% -- record this in DECISIONS before building the arm."
             % (100 * cap_val))


if __name__ == "__main__":
    main()
