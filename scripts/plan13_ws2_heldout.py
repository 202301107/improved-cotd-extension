#!/usr/bin/env python3
"""PLAN13 WS-2 -- the one-shot held-out evaluation. GATE R2 is decided here.

Runs after `rank-frozen` exists (ID-95). Reuses `plan13_ws1_dev.measure`
**unmodified** -- the same six arms, the same `first_exposure`/`on_confirmed`
wiring, the same cost accounting -- against two held-out populations, neither
ever touched by any DEV decision:

* **in-house batch-3** (`benchmarks/inhouse_batch3/`, ID-51 policy, seed base
  11000), filtered to combinational Trojans exactly as WS-1 filtered DEV
  (ID-82);
* **the stratified TRIT sample, combinational strata only** -- PLAN13's own
  restriction of `heldout/PLAN11_MANIFEST.md`'s declared rule (10 per
  `(collection, family)` cell, `random.Random(1111)`, sorted cell order) to
  the 6 TRIT-TC cells. Because TC sorts before TS, drawing only the TC cells
  consumes the identical prefix of the same RNG stream the full 10-cell draw
  would have produced -- this is the same draw, narrowed, not a new one.

GATE R2: the frozen ranked-localizer (raw-SS pool) must beat **both** arm (g)
**and** arm (g) + same ranker on exposure rate at budgets 10 and 20 and on
median vectors-to-first-exposure, on combinational held-out data. ID-95 already
found arm (g) + same ranker *beating* the raw-SS pool on DEV; this is measured
here, not assumed either way.

Writes `results/plan13_heldout_batch3.csv`, `results/plan13_heldout_trit.csv`
and `results/plan13_gate_r2.csv`.
"""
import glob
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import pandas as pd

from src.benchmarks import RESULTS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan13_ws1_dev import ARM_COLUMNS, BUDGETS, _exposure_rate_at, _random_rate_at, measure

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: GATE R2's own bar, unchanged from GATE R1's shape (ID-90), applied to the
#: STRONGER win condition the plan itself specifies: beats BOTH arm (g) and
#: arm (g)+same-ranker, not either.
R2_BUDGETS_TO_BEAT = (10, 20)


def _batch3_comb_population():
    """Batch-3, combinational only -- the same filter WS-1 applied to batch-2
    and n99, pointed at the held-out directory instead."""
    d = os.path.join(ROOT, "benchmarks", "inhouse_batch3")
    import json
    from src.parser.verilog import load as load_verilog
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        name = os.path.basename(f)[:-5]
        gt = json.load(open(f, encoding="utf-8"))
        if gt.get("kind") != "Comb":
            continue
        c = load_verilog(f[:-5] + ".v", name)
        yield dict(benchmark=name, circuit=gt.get("circuit", name.split("_")[0]),
                   kind=gt["kind"], circuit_obj=c,
                   trigger_root=c.net_id[gt["trigger_net_name"]],
                   payload_gate=c.driver.get(c.net_id[gt["victim_net_name"]]),
                   leaves={c.net_id[n] for n in gt["trigger_names"]
                          if n in c.net_id})


def _stratified_trit_combinational():
    """The stratified draw, combinational (TRIT-TC) strata only.

    Eligible pool and hash: identical to `heldout/PLAN11_INPUT_HASHES.txt`
    (578 benchmarks, the corpus minus the 36 vendored dev and the 300 PLAN10
    evaluated). Restricted here to the 6 TRIT-TC cells, consuming the SAME
    `random.Random(1111)` in the same sorted-cell order the full 10-cell rule
    declares -- TC sorts before TS, so this is a strict prefix of that draw,
    not a different one.
    """
    import src.parser.trit as trit
    dev = {f[:-2] for f in os.listdir(os.path.join(ROOT, "netlists", "trit"))
          if f.endswith(".v") and not f.startswith("golden_")}
    evaluated = set(pd.read_csv(
        os.path.join(RESULTS, "plan10_heldout_trit.csv")).benchmark)
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    corpus = os.path.join(ROOT, "netlists", "trit_full")
    cells = {}
    for coll in ("TRIT-TC", "TRIT-TS"):
        dd = os.path.join(corpus, coll)
        for nm in sorted(os.listdir(dd)):
            if not name_re.match(nm) or any(nm in t for t in dev):
                continue
            if "%s/%s" % (coll, nm) in evaluated:
                continue
            if not os.path.exists(os.path.join(dd, nm, nm + ".v")):
                continue
            fam = name_re.match(nm).group(1)
            cells.setdefault((coll, fam), []).append(nm)

    rng = random.Random(1111)
    drawn = []
    for (coll, fam) in sorted(cells):
        pool = sorted(cells[(coll, fam)])
        k = min(10, len(pool))
        picked = rng.sample(pool, k)
        if coll == "TRIT-TC":     # ID-82/PLAN13's own restriction
            drawn += [(coll, fam, nm) for nm in picked]

    for coll, fam, nm in drawn:
        v = os.path.join(corpus, coll, nm, nm + ".v")
        logp = os.path.join(corpus, coll, nm, "log.txt")
        c = trit.parse_trit(v, nm)
        log = trit.parse_log_path(logp)
        roots = [n for n in c.net_id
                if re.match(r"^Trigger_en\d*(_\d+)?$", n)]
        if not roots:
            continue
        leaves = {c.net_id[n] for n in log["triggers"] if n in c.net_id}
        victims = {c.net_id[n] for n in log["victims"] if n in c.net_id}
        victim = sorted(victims)[0] if victims else None
        yield dict(benchmark="%s/%s" % (coll, nm), circuit=fam, kind="ext",
                  circuit_obj=c, trigger_root=c.net_id[sorted(roots)[0]],
                  payload_gate=c.driver.get(victim) if victim else None,
                  leaves=leaves)


def _run(pop, gen, out_csv):
    rows = []
    print("=== %s ===" % pop)
    sys.stdout.flush()
    for rec in gen:
        t0 = time.time()
        try:
            r = measure(rec)
            r["status"] = "ok"
        except Exception as exc:
            r = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                     kind=rec["kind"], status="%s: %s" % (
                         type(exc).__name__, str(exc)[:100]))
        r["population"] = pop
        r["seconds"] = round(time.time() - t0, 1)
        rows.append(r)
        print("  %-34s ss@%-5s gnj@%-5s g@%-5s fair@%-5s v2@%-5s [%.0fs]"
             % (r["benchmark"], r.get("ss_exposed_at"), r.get("gnj_exposed_at"),
                r.get("g_exposed_at"), r.get("fair_exposed_at"),
                r.get("v2_exposed_at"), r["seconds"]))
        sys.stdout.flush()
        pd.DataFrame(rows).to_csv(os.path.join(RESULTS, out_csv), index=False)
    return rows


def gate_r2(df):
    ok = df[df.status == "ok"] if "status" in df.columns else df
    if not len(ok):
        print("\nno rows to gate")
        return
    curve_rows = []
    for pop_label, subset in (list(ok.groupby("population"))
                              + [("ALL held-out combinational (pooled)", ok)]):
        for label, at_col, n_col in ARM_COLUMNS:
            exposed = subset[at_col].dropna()
            row = dict(population=pop_label, arm=label, n=len(subset),
                      reach=round(len(exposed) / max(len(subset), 1), 4),
                      median_vectors=round(float(exposed.median()), 1)
                      if len(exposed) else float("nan"),
                      mean_cost=round(float(subset[n_col].mean()), 1))
            for k in BUDGETS:
                row["rate_at_%d" % k] = round(_exposure_rate_at(at_col, k, subset), 4)
            curve_rows.append(row)
        row = dict(population=pop_label, arm="random (3 seeds)", n=len(subset),
                  reach=float("nan"), median_vectors=float("nan"),
                  mean_cost=float("nan"))
        for k in BUDGETS:
            row["rate_at_%d" % k] = round(_random_rate_at(k, subset), 4)
        curve_rows.append(row)
    curves = pd.DataFrame(curve_rows)
    curves.to_csv(os.path.join(RESULTS, "plan13_gate_r2.csv"), index=False)
    print("\n=== GATE R2 -- held-out budget curves ===")
    print(curves.to_string(index=False))

    head = curves[curves.population.str.startswith("ALL")]

    def get(arm, k):
        r = head[head.arm == arm]
        return None if not len(r) else r.iloc[0]["rate_at_%d" % k]

    def med(arm):
        r = head[head.arm == arm]
        return None if not len(r) else r.iloc[0].median_vectors

    ranked_label = "ranked (raw-SS pool)"
    g_label, fair_label = "arm (g)", "arm (g) + same ranker (fairness)"
    beats_both_10 = (get(ranked_label, 10) is not None and get(g_label, 10) is not None
                     and get(ranked_label, 10) > get(g_label, 10)
                     and get(ranked_label, 10) > get(fair_label, 10))
    beats_both_20 = (get(ranked_label, 20) is not None
                     and get(ranked_label, 20) > get(g_label, 20)
                     and get(ranked_label, 20) > get(fair_label, 20))
    med_ranked, med_g, med_fair = med(ranked_label), med(g_label), med(fair_label)
    beats_median = (med_ranked is not None and med_g is not None
                    and med_ranked < med_g and med_ranked < med_fair)

    print("\nranked (raw-SS pool) rate@10=%s rate@20=%s median_vectors=%s"
         % (get(ranked_label, 10), get(ranked_label, 20), med_ranked))
    print("arm (g)              rate@10=%s rate@20=%s median_vectors=%s"
         % (get(g_label, 10), get(g_label, 20), med_g))
    print("arm (g)+ranker        rate@10=%s rate@20=%s median_vectors=%s"
         % (get(fair_label, 10), get(fair_label, 20), med_fair))

    if beats_both_10 and beats_both_20 and beats_median:
        verdict = "(i) BEATS BOTH -- the efficiency result the project has been missing"
    elif (fair_label and get(fair_label, 10) is not None
          and get(ranked_label, 10) is not None
          and abs(get(fair_label, 10) - get(ranked_label, 10)) <= 0.10):
        verdict = ("(ii) helps both front ends about equally -- "
                  "front-end-agnostic improvement; static-vs-rare parity stands")
    else:
        verdict = "(iii) collapses vs DEV or an unclear split -- overfitting, reported as such"
    print("\nGATE R2 VERDICT: %s" % verdict)


def main():
    b3 = _run("batch3", _batch3_comb_population(), "plan13_heldout_batch3.csv")
    trit = _run("trit_comb", _stratified_trit_combinational(),
               "plan13_heldout_trit.csv")
    gate_r2(pd.DataFrame(b3 + trit))


if __name__ == "__main__":
    main()
