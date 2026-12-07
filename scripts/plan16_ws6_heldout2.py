#!/usr/bin/env python3
"""PLAN16 WS-6 -- GATE M3, one shot on held-out-2.

Runs exactly the arms `heldout/PLAN16_MANIFEST.md` pre-registered: the
frozen configuration (g-sim + F2 ranking + the aligned objective, ID-109),
the runner-up (g-sim + F2 ranking + the two-stage objective, "B"), plain
g-sim ("A"), method-v2, and random x3 seeds -- strict metric (ID-105: the
generic and strict definitions are the same computation for this project's
own XOR-payload Trojans and TRIT's, which both components of held-out-2
are), budgets 10/20, cost lines.

No configuration is re-chosen here based on what this script finds --
GATE M3 is computed and reported once, whichever way it lands.

Writes `results/plan16_heldout2_batch4.csv`,
`results/plan16_heldout2_trit.csv` and `results/plan16_gate_m3.csv`.
"""
import functools
import json
import os
import re
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import RESULTS
from src.bridge.adapter import load_vendored
from src.eval.exposure import arm_observation
from src.features import expected_cc_by_level, f2_residual, levels
from src.features.f1 import f1_primary
from src.localize.feature_boundary import localize_feature_boundary
from src.rank.aligned import first_exposure_aligned
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import SEED, podem_patterns, random_rows, rows_from_patterns
from plan9_armg import THETA, rare_net_front_end
from plan10_methodv2 import prioritize, sat_fallback
from plan13_ws1_dev import _on_confirmed, _per_vector_exposed
from plan15_ws3_ablation import _two_stage_arm
from plan16_seal_heldout2 import draw as trit_draw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
RANDOM_SEEDS = (1, 2, 3)
RANK_BUDGET_S = 180.0


def _feature_fns(c, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, c, sc, cache=cache1)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def _batch4_comb_population():
    d = os.path.join(ROOT, "benchmarks", "inhouse_batch4")
    from src.parser.verilog import load as load_verilog
    import glob
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        name = os.path.basename(f)[:-5]
        gt = json.load(open(f, encoding="utf-8"))
        if gt.get("kind") != "Comb":
            continue
        c = load_verilog(f[:-5] + ".v", name)
        yield dict(benchmark=name, circuit=gt.get("circuit", name.split("_")[0]),
                   kind=gt["kind"], circuit_obj=c,
                   trigger_root=c.net_id[gt["trigger_net_name"]])


def _trit2_population():
    import src.parser.trit as trit
    corpus = os.path.join(ROOT, "netlists", "trit_full", "TRIT-TC")
    _pools, drawn = trit_draw()
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    for nm in drawn:
        v = os.path.join(corpus, nm, nm + ".v")
        logp = os.path.join(corpus, nm, "log.txt")
        c = trit.parse_trit(v, nm)
        log = trit.parse_log_path(logp)
        roots = [n for n in c.net_id
                if re.match(r"^Trigger_en\d*(_\d+)?$", n)]
        if not roots:
            continue
        victims = {c.net_id[n] for n in log["victims"] if n in c.net_id}
        fam = name_re.match(nm).group(1)
        yield dict(benchmark="TRIT-TC/%s" % nm, circuit=fam, kind="ext",
                  circuit_obj=c, trigger_root=c.net_id[sorted(roots)[0]])


def measure(rec):
    c = rec["circuit_obj"]
    tj = SimpleNamespace(trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"])
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    obs = list(arm_observation(c, "realistic"))
    f1_of, f2_of = _feature_fns(c, sc)
    on_confirmed = _on_confirmed(c, tj)
    exposed_fn = lambda rows_, c=c, tj=tj: _per_vector_exposed(c, tj, rows_)  # noqa: E731

    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"], kind=rec["kind"])

    # ---- A: plain g-sim (two-stage, native order) --------------------------
    vc = load_vendored(c)
    rare, _ = rare_net_front_end(c)
    rare_targets = rare[THETA]
    rare_nets = {t.net for t in rare_targets}
    from src.trojanatpg.targets import to_faults
    gp, _ = to_faults(rare_targets, vc)
    gpat = podem_patterns(vc, gp)
    g_rows = rows_from_patterns(vc, gpat, np.random.default_rng(SEED))
    g_exp = _per_vector_exposed(c, tj, g_rows)
    row["a_n_vectors"] = len(g_rows)
    row["a_exposed_at"] = int(np.argmax(g_exp)) + 1 if g_exp.any() else None

    cand_fair = localize_feature_boundary(c, rare_nets, f1_of, f2_of, variant="f2")

    # ---- B: runner-up (ranked, two-stage) -----------------------------------
    b = _two_stage_arm(c, cand_fair, sc, vc, exposed_fn)
    row["b_exposed_at"] = b["exposed_at"]
    row["b_n_tried"] = b["n_tried"]
    row["b_n_vectors"] = b["n_vectors"]
    row["b_seconds"] = b["seconds"]

    # ---- FROZEN: ranked, aligned objective -----------------------------------
    t0 = time.time()
    res_dp = first_exposure_aligned(c, cand_fair, sc, sources, obs, k_max=K_MAX,
                                    on_confirmed=on_confirmed, budget_s=RANK_BUDGET_S)
    row["frozen_exposed_at"] = res_dp.exposed_at
    row["frozen_n_attempts"] = len(res_dp.attempts)
    row["frozen_seconds"] = round(time.time() - t0, 1)
    row["frozen_truncated"] = res_dp.truncated
    row["n_cands"] = len(cand_fair)

    # ---- method-v2 -----------------------------------------------------------
    from src.cotd.cotd import improved_cotd
    from src.trojanatpg.targets import ss_targets
    keys, X = sc.signal_values()
    cotd = improved_cotd(X, seed=0)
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

    # ---- random, 3 seeds, matched to arm A's vector budget -------------------
    B = max(len(g_rows), 1)
    rand_at = []
    for s in RANDOM_SEEDS:
        rr = random_rows(vc, B, np.random.default_rng(SEED + s))
        rexp = _per_vector_exposed(c, tj, rr)
        rand_at.append(int(np.argmax(rexp)) + 1 if rexp.any() else None)
    row["random_exposed_at"] = rand_at

    return row


def _run(pop, gen, out_csv):
    rows = []
    for rec in gen:
        t0 = time.time()
        try:
            r = measure(rec)
            r["status"] = "ok"
        except Exception as exc:
            r = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                     kind=rec["kind"], status="%s: %s" % (type(exc).__name__,
                                                          str(exc)[:100]))
        r["population"] = pop
        r["seconds"] = round(time.time() - t0, 1)
        rows.append(r)
        print("  %-30s A@%-5s B@%-5s frozen@%-5s v2@%-5s [%.0fs]"
             % (r["benchmark"], r.get("a_exposed_at"), r.get("b_exposed_at"),
                r.get("frozen_exposed_at"), r.get("v2_exposed_at"), r["seconds"]))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, out_csv), index=False)
    return rows


def gate_m3(df):
    def rate_at(col, s, k):
        return float(((s[col].notna()) & (s[col] <= k)).mean())

    rows = []
    for pop, s in list(df.groupby("population")) + [("pooled", df)]:
        for k in (10, 20):
            rows.append(dict(population=pop, budget=k, n=len(s),
                             rate_a=round(rate_at("a_exposed_at", s, k), 4),
                             rate_b=round(rate_at("b_exposed_at", s, k), 4),
                             rate_frozen=round(rate_at("frozen_exposed_at", s, k), 4)))
    out = pd.DataFrame(rows)
    at10 = out[out.budget == 10]
    beats_a = bool((at10.rate_frozen > at10.rate_a).all())
    matches_or_beats_b = bool((at10.rate_frozen >= at10.rate_b).all())
    if beats_a and matches_or_beats_b:
        verdict = "(i) headline confirmed on held-out-2"
    elif beats_a:
        verdict = "(ii) beats plain g-sim; objective alignment not decisive on fresh data"
    else:
        verdict = "(iii) fails to beat plain g-sim -- did not generalize"
    out["gate_m3_verdict"] = verdict
    return out, verdict


def main():
    print("=== PLAN16 WS-6 -- held-out-2, one shot ===\n")
    b4 = _run("batch4", _batch4_comb_population(), "plan16_heldout2_batch4.csv")
    trit2 = _run("trit2", _trit2_population(), "plan16_heldout2_trit.csv")
    df = pd.DataFrame(b4 + trit2)
    df = df[df.status == "ok"]

    gate_df, verdict = gate_m3(df)
    gout = os.path.join(RESULTS, "plan16_gate_m3.csv")
    gate_df.to_csv(gout, index=False)
    print("\nGATE M3:", verdict)
    print(gate_df.to_string(index=False))
    print("\nwrote", gout)
    return df, gate_df


if __name__ == "__main__":
    main()
