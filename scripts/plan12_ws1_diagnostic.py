#!/usr/bin/env python3
"""PLAN12 WS-1 -- GATE F0: can F1 or F2 tell trigger from victim at all?

Cheap and decided before anything is built: no localizer variant, no clustering
change, no ATPG. At every identifiable payload merge gate in DEV, compute both
features (and every named alternative from ID-80) for the trigger-side input
and the genuine-side input, and ask which side each feature ranks higher.

**Identifying the payload gate and its two sides, generally.** For in-house
Trojans this is exactly PLAN11's `(trigger_root, attacked_net)` pair. TRIT's
log declares a victim *net*, not which of its driving gate's inputs is which
side, so both are found the same general way: ``pg = driver(victim)``, then each
of ``pg``'s data inputs is classified as *trigger-side* if a bounded backward
search from it reaches a declared trigger leaf (without crossing a sequential
boundary), *genuine-side* otherwise. A gate is usable for the comparison only
when that split is clean -- exactly one input on each side. Gates that are not
(all-trigger, all-genuine, or more than two inputs with an unclean split) are
counted and excluded, because there is nothing to compare there; the exclusion
rate is itself part of GATE F0's answer, not swept aside.

**GATE F0 (pre-registered in PLAN12_Features.md):** if neither F1's nor F2's
*primary* formula (ID-80) ranks the trigger side above the genuine side in at
least 70% of comparable payload gates, stop -- the features cannot fix the
mechanism that broke PLAN11's localizer, and WS-2 is not built.

Writes ``results/plan12_f0_diagnostic.csv`` (one row per comparable payload
gate) and ``results/plan12_gate_f0.csv`` (the verdict table).
"""
import glob
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pandas as pd

from src.benchmarks import RESULTS
from src.circuit import is_seq
from src.features import (expected_cc_by_level, f2_residual, fanin_neighborhood,
                          fanout_neighborhood, hop_distance_to_po,
                          neighborhood_stats, levels)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from plan11_ws2_accuracy import inhouse_population, screen, trit_population

#: GATE F0, pre-registered.
F0_MIN_FRACTION = 0.70
MAX_REACH_DEPTH = 8


def _reaches_trigger(circuit, net, leaves, max_depth=MAX_REACH_DEPTH):
    if net in leaves:
        return True
    seen, frontier = {net}, [net]
    for _ in range(max_depth):
        nxt = []
        for n in frontier:
            gi = circuit.driver.get(n)
            if gi is None:
                continue
            g = circuit.gates[gi]
            if is_seq(g.type):
                continue
            for m in g.data_ins:
                if m in leaves:
                    return True
                if m not in seen:
                    seen.add(m)
                    nxt.append(m)
        frontier = nxt
        if not frontier:
            break
    return False


def classify_payload_gate(circuit, pg, leaves, trigger_root=None):
    """The merge gate and its two sides, or the reason it is not comparable.

    Takes the gate index directly rather than a victim net id, because the two
    population loaders this script reuses from PLAN11 disagree on what
    ``attacked`` means: in-house's is the merge gate's genuine-side *input*
    (pre-attack original driver); TRIT's is the declared *compromised output*
    net. Normalising both to a gate index once, in :func:`_normalized_population`,
    avoids re-deriving that distinction here.

    ``trigger_root``, when known (in-house Trojans), is used directly: the
    payload gate's trigger-side input **is** that exact net, by construction.
    When it is not known (TRIT declares only leaf literals, not a single root
    net), the side is inferred by bounded backward reachability to a declared
    leaf instead -- and that inference genuinely cannot cross a sequential
    boundary, so it under-counts sequential Trojans whose trigger root sits
    downstream of flip-flops from the leaves. This is why ``trigger_root`` is
    used whenever it is available rather than always falling back to the BFS.
    """
    if pg is None:
        return dict(gate=None, comparable=False, reason="no payload gate known")
    g = circuit.gates[pg]
    ins = list(dict.fromkeys(g.data_ins))
    if trigger_root is not None:
        trig = [n for n in ins if n == trigger_root]
    else:
        trig = [n for n in ins if _reaches_trigger(circuit, n, leaves)]
    gen = [n for n in ins if n not in trig]
    if len(ins) == 2 and len(trig) == 1 and len(gen) == 1:
        return dict(gate=pg, gate_type=g.type, n_ins=len(ins), comparable=True,
                   trigger_side=trig[0], genuine_side=gen[0])
    reason = ("all inputs trigger-side" if not gen else
             "all inputs genuine-side" if not trig else
             "more than one input per side")
    return dict(gate=pg, gate_type=g.type, n_ins=len(ins), comparable=False,
               reason=reason, n_trigger_side=len(trig), n_genuine_side=len(gen))


def _metrics(circuit, sc, ss, lv, exp, net, cache):
    """Every named alternative (ID-80), for one net."""
    out = {}
    for direction in ("in", "out"):
        for radius in (1, 2):
            s = neighborhood_stats(circuit, sc, ss, net, radius,
                                   direction=direction, cache=cache)
            pfx = "f1_%s_r%d_" % (direction, radius)
            out[pfx + "mean"] = s["mean"]
            out[pfx + "max"] = s["max"]
            out[pfx + "frac_ss"] = s["frac_in_ss"]
    out["f2_residual"] = f2_residual(sc, net, lv, exp)
    out["f2_level"] = int(lv[net])
    return out


def measure(rec):
    c = rec["circuit_obj"]
    leaves = rec["leaves"]
    if not leaves:
        return None
    cls = classify_payload_gate(c, rec["payload_gate"], leaves,
                                trigger_root=rec.get("trigger_root"))
    row = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
               kind=rec["kind"], comparable=cls["comparable"])
    row.update({k: v for k, v in cls.items() if k not in ("trigger_side", "genuine_side")})
    if not cls["comparable"]:
        return row

    ss, sc = screen(c)
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    cache = {}
    t = _metrics(c, sc, ss, lv, exp, cls["trigger_side"], cache)
    v = _metrics(c, sc, ss, lv, exp, cls["genuine_side"], cache)
    for k in t:
        row["t_" + k] = t[k]
        row["v_" + k] = v[k]
    row["hop_po_t"] = int(hop_distance_to_po(c)[cls["trigger_side"]])
    row["hop_po_v"] = int(hop_distance_to_po(c)[cls["genuine_side"]])
    return row


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _normalized_population(pop):
    """Both loaders, reduced to one schema: ``circuit_obj``, ``leaves``,
    ``payload_gate`` (a gate index, always -- never a net id)."""
    if pop in ("n99", "batch2"):
        d = os.path.join(ROOT, "benchmarks",
                         "inhouse_n100" if pop == "n99" else "inhouse_batch2")
        for rec in inhouse_population(d):
            yield dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                       kind=rec["kind"], circuit_obj=rec["circuit_obj"],
                       leaves=rec["leaves"], payload_gate=rec["payload_gate"],
                       trigger_root=rec["trigger_root"])
    elif pop == "trit36":
        for rec in trit_population():
            c = rec["circuit_obj"]
            victim_net = rec["attacked"]      # TRIT's naming: compromised output
            pg = c.driver.get(victim_net) if victim_net is not None else None
            yield dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                       kind=rec["kind"], circuit_obj=c, leaves=rec["leaves"],
                       payload_gate=pg)
    else:
        raise ValueError(pop)


POPULATIONS = {"n99": lambda: _normalized_population("n99"),
              "batch2": lambda: _normalized_population("batch2"),
              "trit36": lambda: _normalized_population("trit36")}


def main():
    which = sys.argv[1:] or list(POPULATIONS)
    rows = []
    for pop in which:
        print("=== %s ===" % pop)
        sys.stdout.flush()
        for rec in POPULATIONS[pop]():
            rec["population"] = pop
            try:
                r = measure(rec)
            except Exception as exc:
                r = dict(benchmark=rec["benchmark"], circuit=rec["circuit"],
                         status="%s: %s" % (type(exc).__name__, str(exc)[:90]))
            if r is None:
                continue
            r["population"] = pop
            r.setdefault("status", "ok")
            rows.append(r)
            print("  %-34s comparable=%-5s %s"
                  % (r["benchmark"], r.get("comparable"),
                     "" if r["status"] == "ok" else r["status"][:50]))
            sys.stdout.flush()

    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(RESULTS, "plan12_f0_diagnostic.csv"), index=False)

    ok = df[df.status == "ok"]
    cmp_rate = float(ok.comparable.astype(bool).mean()) if len(ok) else float("nan")
    comp = ok[ok.comparable.astype(bool)].copy()

    def sep(col_t, col_v):
        s = comp[[col_t, col_v]].dropna()
        if not len(s):
            return float("nan"), 0
        return float((s[col_t] > s[col_v]).mean()), len(s)

    verdict_rows = []
    for label, ct, cv in [
        ("F1 primary (fanin r2 mean)", "t_f1_in_r2_mean", "v_f1_in_r2_mean"),
        ("F1 fanin r1 mean", "t_f1_in_r1_mean", "v_f1_in_r1_mean"),
        ("F1 fanout r1 mean", "t_f1_out_r1_mean", "v_f1_out_r1_mean"),
        ("F1 fanout r2 mean", "t_f1_out_r2_mean", "v_f1_out_r2_mean"),
        ("F1 fanin r2 max", "t_f1_in_r2_max", "v_f1_in_r2_max"),
        ("F1 fanin r2 frac_ss", "t_f1_in_r2_frac_ss", "v_f1_in_r2_frac_ss"),
        ("F2 primary (residual)", "t_f2_residual", "v_f2_residual"),
    ]:
        frac, n = sep(ct, cv)
        verdict_rows.append(dict(feature=label, n=n, separation=round(frac, 4)))
    vt = pd.DataFrame(verdict_rows)
    vt["n_total"] = len(ok)
    vt["comparable_fraction"] = round(cmp_rate, 4)
    vt.to_csv(os.path.join(RESULTS, "plan12_gate_f0.csv"), index=False)

    print("\n=== GATE F0: comparable payload gates = %d/%d (%.1f%%) ===" %
         (len(comp), len(ok), 100 * cmp_rate))
    print(vt.to_string(index=False))

    f1_primary = vt[vt.feature.str.startswith("F1 primary")].separation.iloc[0]
    f2_primary = vt[vt.feature.str.startswith("F2 primary")].separation.iloc[0]
    passes = (f1_primary >= F0_MIN_FRACTION) or (f2_primary >= F0_MIN_FRACTION)
    print("\nGATE F0 (>= %.0f%% on EITHER primary formula): F1=%.1f%% F2=%.1f%% "
         "-> %s" % (F0_MIN_FRACTION * 100, 100 * f1_primary, 100 * f2_primary,
                    "PASS -- proceed to WS-2/WS-3" if passes else
                    "FAIL -- write the failure analysis, do not build variants"))

    print("\n=== by circuit (F1 primary) ===")
    if len(comp):
        s = comp.dropna(subset=["t_f1_in_r2_mean", "v_f1_in_r2_mean"])
        print(s.groupby("circuit").apply(
            lambda g: pd.Series({"n": len(g),
                                 "f1_sep": (g.t_f1_in_r2_mean > g.v_f1_in_r2_mean).mean(),
                                 "f2_sep": (g.t_f2_residual > g.v_f2_residual).mean()}),
            include_groups=False).round(3).to_string())
    print("\n=== by payload gate type (F1 primary) ===")
    if len(comp):
        print(comp.dropna(subset=["t_f1_in_r2_mean", "v_f1_in_r2_mean"]).groupby("gate_type").apply(
            lambda g: pd.Series({"n": len(g),
                                 "f1_sep": (g.t_f1_in_r2_mean > g.v_f1_in_r2_mean).mean(),
                                 "f2_sep": (g.t_f2_residual > g.v_f2_residual).mean()}),
            include_groups=False).round(3).to_string())


if __name__ == "__main__":
    main()
