#!/usr/bin/env python3
"""PLAN11 WS-2 -- localization accuracy on DEV, and the GATE L1 verdict.

Cheap, because ground truth already exists: no ATPG runs here, only the screen,
the two localizers, and a comparison against declared labels.

**What is measured, per Trojan**

* the **boundary localizer** -- a ranked list -- at top-1/5/10/20, for the
  trigger root and for the payload merge gate;
* the **COTD-2017 recovery flow** -- sets, never forced into a ranking it does
  not define (ID-75c) -- as recall/precision over trigger signals, run **twice**:
  once on the real suspicious set and once on an **oracle** one. The difference
  between those two is ID-77's result and the reason both are here;
* the candidate-list size against \\|SS\\|, which GATE L1 also gates on.

**The golden false-alarm baseline.** Both localizers also run on Trojan-free
circuits. A localizer that returns 200 confident candidates on a clean netlist
has no operating point, however good its recall. This is its honest noise floor
and it is reported beside the recall, not after it.

Writes ``results/plan11_localization.csv`` (per benchmark),
``results/plan11_golden.csv`` (the noise floor) and
``results/plan11_gate_l1.csv`` (the verdict table).
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import BENCHMARKS, RESULTS, load_benchmark
from src.cotd.cotd import improved_cotd
from src.localize import localize_boundary, recover
from src.parser.verilog import load as load_verilog
from src.scoap.analysis import analyze
from src.sim.scan import make_scan
from src.trojanatpg.targets import ss_targets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: GATE L1, pre-registered in PLAN11: "useful" means both of these.
L1_RECALL_AT = 10
L1_MIN_RECALL = 0.50
L1_MAX_LIST_FRACTION = 0.05

TOPK = (1, 5, 10, 20)


def screen(c):
    """The pipeline's own suspicious set, unchanged."""
    sc = analyze(c, make_scan(c, "FS"))
    keys, X = sc.signal_values()
    ss = {t.net for t in ss_targets(c, sc, improved_cotd(X, seed=0).ss, keys)}
    return ss, sc


def _rank_of(cands, pred):
    for i, cd in enumerate(cands):
        if pred(cd):
            return i + 1
    return None


def inhouse_population(d):
    """Ground truth resolved by **name**, never by the stored net ids.

    The ids in these JSON files were recorded against the numbering of the
    circuit object that built the Trojan; re-parsing the written ``.v`` can
    assign a different numbering, and on `wb_uart` it does -- a constant offset
    of 7.  Matching by id therefore scored 19 perfectly-recovered Trojans as
    total failures.  Names are stable across parses, so everything is resolved
    through ``net_id`` and the structure hung off it.
    """
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        name = os.path.basename(f)[:-5]
        gt = json.load(open(f, encoding="utf-8"))
        c = load_verilog(f[:-5] + ".v", name)
        root = c.net_id.get(gt["trigger_net_name"])
        victim = c.net_id.get(gt["victim_net_name"])
        leaves = {c.net_id[n] for n in gt["trigger_names"] if n in c.net_id}
        oracle = {c.net_id[n] for n in gt["ht_net_names"] if n in c.net_id}
        pg = c.driver.get(victim) if victim is not None else None
        # The attacked signal is the merge gate's other data input: derived from
        # structure so it needs no stored id at all.
        attacked = None
        if pg is not None:
            others = [n for n in dict.fromkeys(c.gates[pg].data_ins) if n != root]
            attacked = others[0] if others else None
        if root is None or not leaves:
            continue
        yield dict(benchmark=name, circuit=gt.get("circuit", ""),
                   kind=gt.get("kind", ""), circuit_obj=c,
                   trigger_root=root, leaves=leaves,
                   attacked=attacked, payload_gate=pg, oracle=oracle)


def trit_population():
    import re
    import src.parser.trit as trit
    d = os.path.join(ROOT, "netlists", "trit")
    for v in sorted(glob.glob(os.path.join(d, "*.v"))):
        name = os.path.basename(v)[:-2]
        if name.startswith("golden_"):
            continue
        logp = os.path.join(d, name + ".log.txt")
        if not os.path.exists(logp):
            continue
        c = trit.parse_trit(v, name)
        log = trit.parse_log_path(logp)
        leaves = {c.net_id[n] for n in log["triggers"] if n in c.net_id}
        attacked = {c.net_id[n] for n in log["victims"] if n in c.net_id}
        # The declared trigger-enable net is the closest analogue of a root.
        roots = [c.net_id[n] for n in c.net_id
                 if re.match(r"^Trigger_en\d*(_\d+)?$", n)]
        if not leaves or not roots:
            continue
        yield dict(benchmark="TRIT/" + name, circuit=name.split("_")[0],
                   kind="ext", circuit_obj=c, trigger_root=sorted(roots)[0],
                   leaves=leaves, attacked=sorted(attacked)[0] if attacked else None,
                   payload_gate=None, oracle=None)


def measure(rec):
    c = rec["circuit_obj"]
    t0 = time.time()
    ss, sc = screen(c)
    cands = localize_boundary(c, ss, sc)
    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
               kind=rec["kind"], n_ss=len(ss), n_cands=len(cands),
               list_fraction=round(len(cands) / max(len(ss), 1), 4),
               trigger_root_in_ss=rec["trigger_root"] in ss,
               attacked_in_ss=(rec["attacked"] in ss
                               if rec["attacked"] is not None else None))

    # --- the premise, measured directly ----------------------------------
    # PLAN11's hypothesis needs the trigger to merge into a *normal* wire.  If
    # the screen has already swallowed the attacked wire, the merge gate has no
    # genuine-side input and no enumeration over that definition can ever
    # return it.  Measuring this separates "the localizer ranks badly" from
    # "the premise does not hold", which are different failures with different
    # fixes -- and it is the failure analysis GATE L1 asks for.
    root = rec["trigger_root"]
    merge_gates = [gi for gi, _pin in c.fanout(root)]
    row["n_merge_gates"] = len(merge_gates)
    premise = None
    for gi in merge_gates:
        ins = list(dict.fromkeys(c.gates[gi].data_ins))
        if root in ins and any(n not in ss for n in ins):
            premise = True
            break
        premise = False
    row["premise_holds"] = premise
    row["root_fanout"] = len(c.fanout(root))

    # --- boundary: ranks -------------------------------------------------
    r_root = _rank_of(cands, lambda cd: cd.t == root)
    r_leaf = _rank_of(cands, lambda cd: cd.t in rec["leaves"])
    r_gate = (_rank_of(cands, lambda cd: cd.gate == rec["payload_gate"])
              if rec["payload_gate"] is not None else None)
    row["rank_trigger_root"] = r_root
    row["rank_any_leaf"] = r_leaf
    row["rank_payload_gate"] = r_gate
    for k in TOPK:
        row["root_top%d" % k] = bool(r_root is not None and r_root <= k)
        row["gate_top%d" % k] = bool(r_gate is not None and r_gate <= k)

    # --- recovery flow, on the real SS and on an oracle SS (ID-77) -------
    rr = recover(c, ss)
    leaves = rec["leaves"]
    row["rec_leaves_found"] = len(leaves & rr.trigger_signals)
    row["rec_leaves_total"] = len(leaves)
    row["rec_trigger_signals"] = len(rr.trigger_signals)
    row["rec_precision"] = (round(len(leaves & rr.trigger_signals)
                                  / len(rr.trigger_signals), 4)
                            if rr.trigger_signals else 0.0)
    row["rec_payload_gate_found"] = (rec["payload_gate"] in rr.payload_gates
                                     if rec["payload_gate"] is not None else None)
    row["rec_collided"] = len(rr.collided)
    if rec["oracle"]:
        ro = recover(c, rec["oracle"])
        extras = ro.trigger_signals - leaves
        clocks = set(c.clocks)
        row["oracle_leaves_found"] = len(leaves & ro.trigger_signals)
        row["oracle_trigger_signals"] = len(ro.trigger_signals)
        row["oracle_exact"] = bool(ro.trigger_signals == leaves)
        row["oracle_missing"] = len(leaves - ro.trigger_signals)
        row["oracle_extras"] = len(extras)
        # The paper's rule 1 has no notion of a control pin, so a sequential
        # Trojan's clock drives Trojan gates, is driven by none, and is reported
        # as a "Trojan triggering signal".  Recorded rather than filtered.
        row["oracle_extras_all_clock"] = bool(extras and extras <= clocks)
        row["oracle_exact_modulo_clock"] = bool(
            (ro.trigger_signals - clocks) == leaves)
        row["oracle_payload_gate_found"] = (rec["payload_gate"] in ro.payload_gates
                                            if rec["payload_gate"] is not None
                                            else None)
    row["seconds"] = round(time.time() - t0, 1)
    return row


def golden():
    """The noise floor: both localizers on Trojan-free circuits."""
    rows = []
    for name in BENCHMARKS:
        c = load_benchmark(name)
        t0 = time.time()
        ss, sc = screen(c)
        cands = localize_boundary(c, ss, sc)
        rr = recover(c, ss)
        rows.append(dict(source="in-house clean", circuit=name, n_ss=len(ss),
                         n_cands=len(cands),
                         list_fraction=round(len(cands) / max(len(ss), 1), 4),
                         top_score=round(cands[0].score, 4) if cands else float("nan"),
                         rec_trigger_signals=len(rr.trigger_signals),
                         rec_payload_gates=len(rr.payload_gates),
                         seconds=round(time.time() - t0, 1)))
        print("  golden %-10s |SS|=%-6d cands=%-6d rec_trig=%-5d [%.0fs]"
              % (name, len(ss), len(cands), len(rr.trigger_signals),
                 rows[-1]["seconds"]))
        sys.stdout.flush()

    import src.parser.trit as trit
    for v in sorted(glob.glob(os.path.join(ROOT, "netlists", "trit", "golden_*.v"))):
        name = os.path.basename(v)[:-2]
        c = trit.parse_trit(v, name)
        t0 = time.time()
        ss, sc = screen(c)
        cands = localize_boundary(c, ss, sc)
        rr = recover(c, ss)
        rows.append(dict(source="TRIT golden", circuit=name, n_ss=len(ss),
                         n_cands=len(cands),
                         list_fraction=round(len(cands) / max(len(ss), 1), 4),
                         top_score=round(cands[0].score, 4) if cands else float("nan"),
                         rec_trigger_signals=len(rr.trigger_signals),
                         rec_payload_gates=len(rr.payload_gates),
                         seconds=round(time.time() - t0, 1)))
        print("  golden %-16s |SS|=%-6d cands=%-6d [%.0fs]"
              % (name, len(ss), len(cands), rows[-1]["seconds"]))
        sys.stdout.flush()
    return rows


POPULATIONS = {
    "n99": lambda: inhouse_population(os.path.join(ROOT, "benchmarks", "inhouse_n100")),
    "batch2": lambda: inhouse_population(os.path.join(ROOT, "benchmarks", "inhouse_batch2")),
    "trit36": trit_population,
}


def main():
    which = sys.argv[1:] or list(POPULATIONS)
    rows = []
    for pop in which:
        print("=== %s ===" % pop)
        sys.stdout.flush()
        for rec in POPULATIONS[pop]():
            try:
                r = measure(rec)
            except Exception as exc:
                r = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                         status="%s: %s" % (type(exc).__name__, str(exc)[:90]))
            r["population"] = pop
            r.setdefault("status", "ok")
            rows.append(r)
            print("  %-34s |SS|=%-6d cands=%-5s root_rank=%-6s gate_rank=%-6s "
                  "rec %s/%s oracle_exact=%s %s"
                  % (r["benchmark"], r.get("n_ss", -1), r.get("n_cands", "-"),
                     r.get("rank_trigger_root"), r.get("rank_payload_gate"),
                     r.get("rec_leaves_found", "-"), r.get("rec_leaves_total", "-"),
                     r.get("oracle_exact", "-"),
                     "" if r["status"] == "ok" else r["status"][:40]))
            sys.stdout.flush()
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(RESULTS, "plan11_localization.csv"), index=False)

    print("\n=== the golden false-alarm baseline ===")
    g = pd.DataFrame(golden())
    g.to_csv(os.path.join(RESULTS, "plan11_golden.csv"), index=False)

    # ---- GATE L1 --------------------------------------------------------
    ok = df[df.status == "ok"]
    gate = []
    for pop, s in list(ok.groupby("population")) + [("ALL DEV", ok)]:
        rec10 = float(s["root_top%d" % L1_RECALL_AT].mean())
        frac = float(s.list_fraction.median())
        prem = s.premise_holds.dropna()
        gate.append(dict(population=pop, n=len(s),
                         premise_holds=round(float(prem.astype(bool).mean()), 4)
                         if len(prem) else float("nan"),
                         root_top1=round(float(s.root_top1.mean()), 4),
                         root_top5=round(float(s.root_top5.mean()), 4),
                         root_top10=round(rec10, 4),
                         root_top20=round(float(s.root_top20.mean()), 4),
                         gate_top10=round(float(s.gate_top10.mean()), 4),
                         median_list_fraction=round(frac, 4),
                         recall_ok=bool(rec10 >= L1_MIN_RECALL),
                         list_ok=bool(frac <= L1_MAX_LIST_FRACTION),
                         passes_L1=bool(rec10 >= L1_MIN_RECALL
                                        and frac <= L1_MAX_LIST_FRACTION)))
    gt = pd.DataFrame(gate)
    gt.to_csv(os.path.join(RESULTS, "plan11_gate_l1.csv"), index=False)
    print("\n=== GATE L1 (pre-registered: top-%d root recall >= %.0f%% AND "
          "candidate list <= %.0f%% of |SS|) ==="
          % (L1_RECALL_AT, L1_MIN_RECALL * 100, L1_MAX_LIST_FRACTION * 100))
    print(gt.to_string(index=False))
    verdict = gt[gt.population == "ALL DEV"].iloc[0]
    print("\nGATE L1 VERDICT: %s" % ("PASS -- proceed to WS-3"
                                     if verdict.passes_L1 else
                                     "FAIL -- write the failure analysis, skip "
                                     "WS-3's comparison (PLAN11 WS-2.3)"))


if __name__ == "__main__":
    main()
