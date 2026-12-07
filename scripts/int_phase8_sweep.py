#!/usr/bin/env python3
"""Integration Phase 8 -- the full sweep (Gate 8, the load-bearing phase).

All 25 persisted HTs (10 sequential + 15 combinational) x 5 circuits, full
scan.  Four vector sets per configuration:

* ``cotd_guided``   -- PODEM over the SS-derived fault list (the method);
* ``random``        -- matched budget, uniform over the same input space;
* ``unguided_podem``-- matched budget of PODEM effort on a random fault list;
* ``gnj_set``       -- PODEM over targets from GNJ's post-filter set instead of
                       raw SS.  NOT budget-matched (it is a different question:
                       does the 15x smaller filtered set retain the trigger?).

Reported per HT and set (ID-11 metrics, arms labelled, never mixed): TAR,
mean/max k, single-vector activation and EXP per arm.  Sequential *rates* are
Phase 9's job; nothing here claims one.

Gate 8: correlate the per-configuration guided-minus-random TAR margin against
the justification hardness of the trigger (leaf single-cube share and cone
rare-side cube count, the V28 quantities, measured in-script for all 25).  A
positive hardness-margin correlation is the complementarity thesis in one
figure; a dissolved contrast is reported exactly as plainly.

Writes ``results/int8_sweep.csv`` and ``results/int8_gate.csv``.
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
from src.eval.exposure import ARMS, single_vector_metrics
from src.gnj.gnj import gnj
from src.scoap.analysis import analyze
from src.sim.justify import CubeCounter, Justifier, justification_sources
from src.sim.scan import make_scan
from src.trojan.campaign import load_tampered, suite_names
from src.trojan.platform import load as load_tj          # evaluation only
from src.trojanatpg.targets import ss_targets, to_faults

SEED = 7
LIMIT = 100
HARD_CAP = 64


def podem_patterns(vc, pairs):
    from smartatpg import PodemEngine, Status, make_strategy
    eng = PodemEngine(vc, make_strategy("scoap"), backtrack_limit=LIMIT)
    pats = []
    for _t, f in pairs:
        r = eng.run(f)
        if r.status is Status.DETECTED:
            pats.append(r.pattern(vc))
    return pats


def rows_from_patterns(vc, pats, rng):
    rows = []
    for pat in pats:
        rows.append({vc.node_names[p]: (int(rng.integers(0, 2)) if ch == "X"
                                        else int(ch))
                     for p, ch in zip(vc.pis, pat)})
    return rows


def random_rows(vc, n, rng):
    names = [vc.node_names[p] for p in vc.pis]
    return [{nm: int(v) for nm, v in zip(names, rng.integers(0, 2, len(names)))}
            for _ in range(n)]


def unguided_patterns(vc, n_targets, rng):
    from smartatpg import PodemEngine, Status, collapsed_faults, make_strategy
    faults = collapsed_faults(vc)
    idx = rng.choice(len(faults), size=min(n_targets, len(faults)), replace=False)
    eng = PodemEngine(vc, make_strategy("scoap"), backtrack_limit=LIMIT)
    return [r.pattern(vc) for i in idx
            for r in [eng.run(faults[int(i)])] if r.status is Status.DETECTED]


def k_profile(circuit, tj, rows):
    if not rows:
        return dict(mean_k=0.0, max_k=0)
    val = evaluate_many(circuit, rows)
    leaves = np.stack([(val[circuit.nets[n]] == rv).astype(np.uint8)
                       for n, rv in zip(tj.trigger_nets, tj.rare_values)])
    k = leaves.sum(axis=0)
    return dict(mean_k=float(k.mean()), max_k=int(k.max()))


def hardness(circuit, tj):
    """The V28 quantities for this trigger, measured fresh (limit 64)."""
    cache = CubeCounter(Justifier(circuit, justification_sources(circuit),
                                  seed=0))
    leaf = [cache.counts(int(n), int(v), HARD_CAP)
            for n, v in zip(tj.trigger_nets, tj.rare_values)]
    c1 = cache.counts(int(tj.cone_net), 1, HARD_CAP)
    c0 = cache.counts(int(tj.cone_net), 0, HARD_CAP)
    return dict(leaf_single_share=round(float(np.mean(np.array(leaf) == 1)), 3),
                leaf_cube_median=float(np.median(leaf)),
                cone_nmin=int(min(c0, c1)), cone_nmax=int(max(c0, c1)))


def main():
    rows_out = []
    for name in suite_names(None):
        t0 = time.time()
        c = load_tampered(name)
        sc = analyze(c, make_scan(c, "FS"))
        keys, X = sc.signal_values()
        cotd = improved_cotd(X, seed=0)
        vc = load_vendored(c)
        tj = load_tj(name)
        family = tj.kind

        targets = ss_targets(c, sc, cotd.ss, keys)
        pairs, _ = to_faults(targets, vc)
        guided_pats = podem_patterns(vc, pairs)
        n = len(guided_pats)

        gnj_res = gnj(c, cotd.ss, keys, seed=0)
        gnj_idx = np.concatenate([cl for cl in gnj_res.clusters]) \
            if gnj_res.clusters else np.array([], dtype=int)
        gnj_targets = ss_targets(c, sc, gnj_idx, keys)
        gnj_pairs, _ = to_faults(gnj_targets, vc)
        gnj_pats = podem_patterns(vc, gnj_pairs)

        sets = {
            "cotd_guided": rows_from_patterns(vc, guided_pats,
                                              np.random.default_rng(SEED)),
            "random": random_rows(vc, n, np.random.default_rng(SEED + 1)),
            "unguided_podem": rows_from_patterns(
                vc, unguided_patterns(vc, len(pairs),
                                      np.random.default_rng(SEED + 2)),
                np.random.default_rng(SEED + 3)),
            "gnj_set": rows_from_patterns(vc, gnj_pats,
                                          np.random.default_rng(SEED + 4)),
        }

        leaf_nets = {c.nets[nn] for nn in tj.trigger_nets}
        in_ss = sum(1 for t in targets if t.name in leaf_nets)
        in_gnj = sum(1 for t in gnj_targets if t.name in leaf_nets)
        cone_in_gnj = any(t.net == tj.cone_net for t in gnj_targets)
        hard = hardness(c, tj)

        for label, rows in sets.items():
            prof = k_profile(c, tj, rows)
            rec = dict(benchmark=name, circuit=tj.circuit, family=family,
                       vector_set=label,
                       n_targets=len(gnj_pairs) if label == "gnj_set"
                       else len(pairs),
                       n_vectors=len(rows),
                       leaves_in_targets=in_gnj if label == "gnj_set" else in_ss,
                       cone_in_targets=cone_in_gnj if label == "gnj_set"
                       else any(t.net == tj.cone_net for t in targets),
                       **prof, **hard)
            for arm in ARMS:
                m = single_vector_metrics(c, tj, rows, arm)
                rec["tar_hits"] = m["tar_hits"]          # arm-independent
                rec["tar"] = round(m["tar_hits"] / max(len(rows), 1), 5)
                rec["act_%s" % arm] = m["activated"]
                rec["exp_%s" % arm] = m["exposed"]
            rows_out.append(rec)
        g = {r["vector_set"]: r for r in rows_out[-4:]}
        print("%-24s %-4s TAR g/r/u/gnj = %d/%d/%d/%d  (n=%d, gnj n=%d, "
              "leaf1=%icone%% %.0f)  [%.0fs]"
              % (name, family, g["cotd_guided"]["tar_hits"],
                 g["random"]["tar_hits"], g["unguided_podem"]["tar_hits"],
                 g["gnj_set"]["tar_hits"], n, len(g["gnj_set"]and sets["gnj_set"]),
                 g["gnj_set"]["cone_in_targets"],
                 100 * hard["leaf_single_share"], time.time() - t0))

    df = pd.DataFrame(rows_out)
    df.to_csv(os.path.join(RESULTS, "int8_sweep.csv"), index=False)

    # ---- Gate 8: the complementarity correlation --------------------------
    from scipy.stats import spearmanr
    piv = df.pivot_table(index=["benchmark", "circuit", "family"],
                         columns="vector_set", values="tar").reset_index()
    hardcols = df[df.vector_set == "cotd_guided"][
        ["benchmark", "leaf_single_share", "leaf_cube_median",
         "cone_nmin", "cone_nmax"]]
    gate = piv.merge(hardcols, on="benchmark")
    gate["margin"] = gate.cotd_guided - gate.random
    gate.to_csv(os.path.join(RESULTS, "int8_gate.csv"), index=False)

    print("\n=== GATE 8 ===")
    print("by family:")
    print(df.groupby(["family", "vector_set"])[["tar", "mean_k"]]
          .mean().round(4).to_string())
    for hcol in ("leaf_single_share", "cone_nmin", "leaf_cube_median"):
        rho = spearmanr(gate[hcol], gate.margin).statistic
        print("Spearman(%-18s, guided-random TAR margin) = %+.3f"
              % (hcol, rho))
    print("\nguided vs random TAR, per configuration:")
    print(gate[["benchmark", "family", "cotd_guided", "random",
                "unguided_podem", "gnj_set", "margin",
                "leaf_single_share", "cone_nmin"]].to_string(index=False))


if __name__ == "__main__":
    main()
