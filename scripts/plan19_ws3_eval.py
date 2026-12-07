#!/usr/bin/env python3
"""PLAN19 WS-3 -- the one-shot sealed evaluation (GATE DEPLOY).

Five arms, both sealed populations (batch-6, trit4) plus Trust-Hub as a
DEV-status confirmatory arm (never pooled, ID-99), budgets 10/20, cost
columns wherever a rate appears:

* **P1 -- COP-primary**: `src.trojanatpg.pipeline.run_for_evaluation`,
  front end "cop".
* **P2 -- union cross-check**: the same, front end "union".
* **P3 -- the incumbent frozen configuration**: the same, front end
  "gsim" (g-sim + F2 ranking + the aligned objective, ID-109 --
  unchanged; this run does not alter it, only measures it again on fresh
  sealed data for a fair three-way comparison).
* **A -- plain g-sim** (no ranking, two-stage objective): the PLAN13/15/
  16/17 baseline, reused verbatim.
* **random x3 seeds**, matched to arm A's own vector budget.

`src.trojanatpg.pipeline` is the SAME module WS-4's CLI tool calls --
P1/P2/P3 here are not one-off script logic, they are the shipped pipeline
run with ground truth supplied only for scoring (ID-43's own discipline:
solver proposes, simulator disposes; here the label is used only to grade
the already-produced candidate list, never to build it).

No configuration is re-chosen based on what this script finds -- GATE
DEPLOY (`scripts/plan19_gate_deploy.py`) applies ID-122's rule verbatim
to whatever this produces.

Writes `results/plan19_batch6_eval.csv`, `results/plan19_trit4_eval.csv`,
`results/plan19_trusthub_eval.csv`.
"""
import glob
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
from src.eval.trusthub_eval import analyze_trojan
from src.parser.trusthub import load_trusthub
from src.trojanatpg.pipeline import prepare, run_for_evaluation
from src.trojanatpg.targets import to_faults

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from int_phase8_sweep import SEED, podem_patterns, random_rows, rows_from_patterns
from plan9_armg import THETA, rare_net_front_end
from plan13_ws1_dev import _on_confirmed, _per_vector_exposed
from plan15_ws2_trusthub import _on_confirmed_trusthub, _per_vector_exposed_trusthub
from plan19_seal_trit4 import draw as trit4_draw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
K_MAX = 100
RANK_BUDGET_S = 180.0
RANDOM_SEEDS = (1, 2, 3)
FRONT_ENDS = (("p1_cop", "cop"), ("p2_union", "union"), ("p3_gsim", "gsim"))


def _batch6_comb_population():
    d = os.path.join(ROOT, "benchmarks", "inhouse_batch6")
    from src.parser.verilog import load as load_verilog
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        name = os.path.basename(f)[:-5]
        gt = json.load(open(f, encoding="utf-8"))
        if gt.get("kind") != "Comb":
            continue
        c = load_verilog(f[:-5] + ".v", name)
        yield dict(benchmark=name, circuit=gt.get("circuit", name.split("_")[0]),
                   kind=gt["kind"], circuit_obj=c,
                   trigger_root=c.net_id[gt["trigger_net_name"]])


def _trit4_population():
    import src.parser.trit as trit
    corpus = os.path.join(ROOT, "netlists", "trit_full", "TRIT-TC")
    _pools, drawn, _already = trit4_draw()
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    for nm in drawn:
        v = os.path.join(corpus, nm, nm + ".v")
        logp = os.path.join(corpus, nm, "log.txt")
        c = trit.parse_trit(v, nm)
        _log = trit.parse_log_path(logp)
        roots = [n for n in c.net_id
                if re.match(r"^Trigger_en\d*(_\d+)?$", n)]
        if not roots:
            continue
        fam = name_re.match(nm).group(1)
        yield dict(benchmark="TRIT-TC/%s" % nm, circuit=fam, kind="ext",
                  circuit_obj=c, trigger_root=c.net_id[sorted(roots)[0]])


def measure_generic(rec, on_confirmed):
    """batch-6 / trit4: this project's own generic exposure definition
    (single_vector_metrics's own arithmetic, proven == strict for these
    XOR-payload Trojans, ID-105)."""
    c = rec["circuit_obj"]
    prepared = prepare(c)
    vc = load_vendored(c)

    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"], kind=rec["kind"])

    for label, front_end in FRONT_ENDS:
        t0 = time.time()
        res, cands, cost = run_for_evaluation(c, front_end, on_confirmed, prepared,
                                              k_max=K_MAX, budget_s=RANK_BUDGET_S)
        row["%s_exposed_at" % label] = res.exposed_at
        row["%s_n_attempts" % label] = len(res.attempts)   # SAT-call proxy
        row["%s_truncated" % label] = res.truncated
        for k, v in cost.items():
            row["%s_%s" % (label, k)] = v

    # ---- A: plain g-sim (two-stage, native order) --------------------------
    rare, fe_sec = rare_net_front_end(c)
    rare_targets = rare[THETA]
    gp, _ = to_faults(rare_targets, vc)
    gpat = podem_patterns(vc, gp)
    g_rows = rows_from_patterns(vc, gpat, np.random.default_rng(SEED))
    g_exp = _per_vector_exposed(c, SimpleNamespace(
        trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"]), g_rows)
    row["a_n_vectors"] = len(g_rows)
    row["a_exposed_at"] = int(np.argmax(g_exp)) + 1 if g_exp.any() else None
    row["a_front_end_seconds"] = round(fe_sec, 4)

    # ---- random, 3 seeds, matched to arm A's vector budget -------------------
    B = max(len(g_rows), 1)
    rand_at = []
    for s in RANDOM_SEEDS:
        rr = random_rows(vc, B, np.random.default_rng(SEED + s))
        rexp = _per_vector_exposed(c, SimpleNamespace(
            trigger_net=rec["trigger_root"], cone_net=rec["trigger_root"]), rr)
        rand_at.append(int(np.argmax(rexp)) + 1 if rexp.any() else None)
    row["random_exposed_at"] = rand_at

    return row


def measure_trusthub(name):
    """Trust-Hub: the strict, polarity-aware exposure definition (ID-100),
    NOT the generic one above -- confirmed wrong for at least one eligible
    benchmark."""
    c = load_trusthub(name)
    info = analyze_trojan(c)
    prepared = prepare(c)
    vc = load_vendored(c)
    on_confirmed = _on_confirmed_trusthub(c, info)

    row = dict(benchmark=name, circuit=name, kind="trusthub")

    for label, front_end in FRONT_ENDS:
        res, cands, cost = run_for_evaluation(c, front_end, on_confirmed, prepared,
                                              k_max=K_MAX, budget_s=RANK_BUDGET_S)
        row["%s_exposed_at" % label] = res.exposed_at
        row["%s_n_attempts" % label] = len(res.attempts)
        row["%s_truncated" % label] = res.truncated
        for k, v in cost.items():
            row["%s_%s" % (label, k)] = v

    rare, fe_sec = rare_net_front_end(c)
    rare_targets = rare[THETA]
    gp, _ = to_faults(rare_targets, vc)
    gpat = podem_patterns(vc, gp)
    g_rows = rows_from_patterns(vc, gpat, np.random.default_rng(SEED))
    g_exp = _per_vector_exposed_trusthub(c, info, g_rows)
    row["a_n_vectors"] = len(g_rows)
    row["a_exposed_at"] = int(np.argmax(g_exp)) + 1 if g_exp.any() else None
    row["a_front_end_seconds"] = round(fe_sec, 4)

    B = max(len(g_rows), 1)
    rand_at = []
    for s in RANDOM_SEEDS:
        rr = random_rows(vc, B, np.random.default_rng(SEED + s))
        rexp = _per_vector_exposed_trusthub(c, info, rr)
        rand_at.append(int(np.argmax(rexp)) + 1 if rexp.any() else None)
    row["random_exposed_at"] = rand_at

    return row


def _run(pop, gen, out_csv, fn, on_confirmed_fn=None):
    rows = []
    for rec in gen:
        t0 = time.time()
        try:
            if on_confirmed_fn is not None:
                c = rec["circuit_obj"]
                tj = SimpleNamespace(trigger_net=rec["trigger_root"],
                                     cone_net=rec["trigger_root"])
                r = fn(rec, on_confirmed_fn(c, tj))
            else:
                r = fn(rec)
            r["status"] = "ok"
        except Exception as exc:
            r = dict(benchmark=rec if isinstance(rec, str) else rec["benchmark"],
                     status="%s: %s" % (type(exc).__name__, str(exc)[:120]))
        r["population"] = pop
        r["seconds"] = round(time.time() - t0, 1)
        rows.append(r)
        print("  [%s] %-30s P1@%-5s P2@%-5s P3@%-5s A@%-5s [%.0fs]"
             % (pop, r["benchmark"], r.get("p1_cop_exposed_at"),
                r.get("p2_union_exposed_at"), r.get("p3_gsim_exposed_at"),
                r.get("a_exposed_at"), r["seconds"]))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, out_csv), index=False)
    return rows


def main():
    print("=== PLAN19 WS-3 -- the one-shot sealed evaluation (GATE DEPLOY) ===\n")

    print("-- batch-6 (in-house, combinational) --")
    _run("batch6", _batch6_comb_population(), "plan19_batch6_eval.csv",
        measure_generic, on_confirmed_fn=_on_confirmed)

    print("\n-- trit4 (TRIT-TC, 104 instances across 8 families) --")
    _run("trit4", _trit4_population(), "plan19_trit4_eval.csv",
        measure_generic, on_confirmed_fn=_on_confirmed)

    print("\n-- trusthub (DEV-status confirmatory, never pooled) --")
    elig = pd.read_csv(os.path.join(RESULTS, "plan15_eligibility.csv"))
    rows = []
    for name in elig[elig.eligible].benchmark:
        t0 = time.time()
        try:
            r = measure_trusthub(name)
            r["status"] = "ok"
        except Exception as exc:
            r = dict(benchmark=name, status="%s: %s" % (type(exc).__name__, str(exc)[:120]))
        r["population"] = "trusthub"
        r["seconds"] = round(time.time() - t0, 1)
        rows.append(r)
        print("  [trusthub] %-30s P1@%-5s P2@%-5s P3@%-5s A@%-5s [%.0fs]"
             % (r["benchmark"], r.get("p1_cop_exposed_at"),
                r.get("p2_union_exposed_at"), r.get("p3_gsim_exposed_at"),
                r.get("a_exposed_at"), r["seconds"]))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, "plan19_trusthub_eval.csv"),
                                  index=False)

    print("\n=== WS-3 done ===")


if __name__ == "__main__":
    main()
