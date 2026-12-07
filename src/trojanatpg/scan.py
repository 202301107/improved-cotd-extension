"""PLAN19 WS-4 -- the deployable CLI: a single entry point that takes a
gate-level netlist and returns ranked suspect sites plus any confirmed
exposing vectors, using the same `src.trojanatpg.pipeline` module PLAN19
WS-3 evaluated on freshly sealed data (see `REPORT_O_DEPLOY.md` for the
result and which front end, if any, is the recommended default).

Usage::

    python -m src.trojanatpg.scan NETLIST.v [--front-end {gsim,cop,union}]
                                            [--budget N] [--top K] [--json]

No Trojan label, ground-truth JSON, or golden reference circuit is read or
required anywhere in this module -- it is inside the same label firewall
as `src.trojanatpg.pipeline`/`src.rank`/`src.localize`/`src.features`
(ID-5/18/52), checked by `tests/test_plan7_freeze.py`.

**What this tool does NOT do**, stated plainly rather than implied:

* **Combinational Trojans only.** The candidate-gate formation and the
  aligned objective both assume a reversible, structurally-local payload
  (ID-105's single-fanout property); this project's own sequential-HT
  detection gap (REPORT_F onward: 15/20 configurations, not 20/20) is
  UNCHANGED by this tool and this tool does not attempt to close it.
* **No golden model is required or used.** Every front end and the
  ranking are computed from the netlist alone.
* **Not a proof of absence.** A clean report (no confirmed exposing
  vectors within budget) means none were found at this budget with this
  front end -- it is not a certificate that no Trojan exists. Raise
  `--budget` or try a different `--front-end` before concluding a design
  is clean; this project's own held-out numbers (`REPORT_O_DEPLOY.md`)
  are the honest base rate to calibrate expectations against.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from ..parser.verilog import load as load_verilog
from .pipeline import prepare, scan


def _report(circuit, name, result, front_end, budget, elapsed):
    lines = []
    w = lines.append
    w("=== PLAN19 scan report: %s ===" % name)
    w("front end: %s   budget: %d   candidates ranked: %d   tried: %d%s"
     % (front_end, budget, len(result.candidates), result.n_tried,
        " (TRUNCATED by wall-clock budget)" if result.truncated else ""))
    w("cost: front_end=%.3fs rank=%.3fs scan=%.3fs total=%.3fs"
     % (result.cost.get("front_end_seconds", 0.0), result.cost.get("rank_seconds", 0.0),
        result.cost.get("scan_seconds", 0.0), elapsed))
    w("")
    if result.exposed:
        w("CONFIRMED exposing vector(s): %d" % len(result.exposed))
        for e in result.exposed:
            w("  rank %-3d  gate=%-6d  trigger_net=%-20s suspected_victim_net=%-20s score=%.4f"
             % (e.rank, e.gate, e.trigger_net, e.suspected_victim_net, e.score))
            w("            %s" % e.detail)
    else:
        w("No confirmed exposing vector within budget=%d. This is NOT a proof "
         "of absence -- see the tool's own docstring." % budget)
    w("")
    w("Ranked suspect sites (top %d of %d):" % (min(10, len(result.candidates)),
                                                len(result.candidates)))
    for i, c in enumerate(result.candidates[:10], start=1):
        w("  %-3d gate=%-6d trigger_net=%-20s suspected_victim_net=%-20s score=%.4f"
         % (i, c.gate, circuit.nets[c.t], circuit.nets[c.v], c.score))
    return "\n".join(lines)


def _report_json(circuit, name, result, front_end, budget, elapsed):
    return json.dumps(dict(
        name=name, front_end=front_end, budget=budget,
        n_candidates=len(result.candidates), n_tried=result.n_tried,
        truncated=result.truncated, cost=result.cost, elapsed_seconds=round(elapsed, 3),
        exposed=[dict(rank=e.rank, gate=e.gate, trigger_net=e.trigger_net,
                      suspected_victim_net=e.suspected_victim_net, score=e.score,
                      detail=e.detail, vector=e.row) for e in result.exposed],
        suspect_sites=[dict(rank=i, gate=c.gate, trigger_net=circuit.nets[c.t],
                            suspected_victim_net=circuit.nets[c.v], score=c.score)
                      for i, c in enumerate(result.candidates, start=1)],
    ), indent=2)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="python -m src.trojanatpg.scan",
        description="Rank suspect Trojan sites in a gate-level netlist and "
                    "report any confirmed exposing vectors. No golden model "
                    "or Trojan label required or used.")
    ap.add_argument("netlist", help="path to a structural Verilog netlist")
    ap.add_argument("--front-end", choices=("gsim", "cop", "union"), default="gsim",
                    help="candidate-net front end (default: gsim, the "
                         "incumbent configuration -- see REPORT_O_DEPLOY.md "
                         "for which front end this project recommends)")
    ap.add_argument("--budget", type=int, default=10,
                    help="how many top-ranked candidates to try (default: 10)")
    ap.add_argument("--name", default=None, help="circuit name (default: filename stem)")
    ap.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    args = ap.parse_args(argv)

    name = args.name or args.netlist.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].rsplit(".", 1)[0]
    circuit = load_verilog(args.netlist, name)
    prepared = prepare(circuit)

    t0 = time.time()
    result = scan(circuit, front_end=args.front_end, budget=args.budget, prepared=prepared)
    elapsed = time.time() - t0

    if args.json:
        print(_report_json(circuit, name, result, args.front_end, args.budget, elapsed))
    else:
        print(_report(circuit, name, result, args.front_end, args.budget, elapsed))
    return 0 if result.exposed else 1


if __name__ == "__main__":
    sys.exit(main())
