"""Insert, validate and persist the HT-inserted benchmark suite.

One sequential HT per circuit, with the trigger widths the paper's Table 2 uses
(s13207 C7, s15850 C6, s35932 C7, s38417 C6, wb_uart C7).  Each tampered
circuit is stored twice: as a pickle (exact object, so ``ht`` flags and net /
gate indices are preserved for ground truth) and as structural Verilog (human
readable, re-parsable, with HT cells keeping their ``HT..`` name prefix).
"""
from __future__ import annotations

import os
import pickle

from ..benchmarks import ROOT, RESULTS, load_benchmark
from ..parser.writer import write_verilog
from .platform import Trojan, analyze_pools, count_justification_patterns, insert_trojan, save

TAMPERED_DIR = os.path.join(RESULTS, "trojans")
TAMPERED_V = os.path.join(ROOT, "netlists", "trojan")

# Two sequential HTs per circuit, as the paper studies ("Two HTs are studied in
# each circuit").  The first of each pair uses the trigger width Table 2 gives
# for that circuit; the second uses the other width so both C6 and C7 cones are
# exercised everywhere.
SUITE = {
    "s13207": [dict(kind="Seq", n_trigger=7, seed=13207),
               dict(kind="Seq", n_trigger=6, seed=13208)],
    "s15850": [dict(kind="Seq", n_trigger=6, seed=15850),
               dict(kind="Seq", n_trigger=7, seed=15851)],
    "s35932": [dict(kind="Seq", n_trigger=7, seed=35932),
               dict(kind="Seq", n_trigger=6, seed=35933)],
    "s38417": [dict(kind="Seq", n_trigger=6, seed=38417),
               dict(kind="Seq", n_trigger=7, seed=38418)],
    "wb_uart": [dict(kind="Seq", n_trigger=7, seed=99),
                dict(kind="Seq", n_trigger=6, seed=100)],
}

# Combinational HTs, for the independent comparison against Table II of the GNJ
# paper (which evaluates combinational HTs only, at an average FPR of 3.89% in
# full scan).  Three cone widths per circuit -- 6, 7 and 10 -- exercising the
# widths the improved-COTD paper says its platform supports.  Same insertion
# procedure, same validity check, no selection on detectability.
COMB_SUITE = {
    name: [dict(kind="Comb", n_trigger=k, seed=1000 * k + i)
           for k in (6, 7, 10)]
    for i, name in enumerate(("s13207", "s15850", "s35932", "s38417", "wb_uart"))
}

JUSTIFY_PATTERNS = 1000     # Table 2 reports #N0/#N1 over 1000 test patterns


def build(name: str, cfg: dict, patterns: int = JUSTIFY_PATTERNS,
          verbose: bool = True):
    cfg = dict(cfg)
    c = load_benchmark(name)
    pools = analyze_pools(c, seed=cfg["seed"])
    tampered, tj = insert_trojan(c, pools=pools, tj_id=cfg["seed"], **cfg)
    tj.n0, tj.n1 = count_justification_patterns(tampered, tj.cone_net, patterns,
                                                seed=cfg["seed"])
    if verbose:
        print("%-26s cells+%d  cone_p=%.2e  activation=%.2e  #N0=%d #N1=%d"
              % (tj.name, len(tj.gates), tj.cone_prob, tj.activation_prob,
                 tj.n0, tj.n1))
    return tampered, tj


def build_all(name: str, patterns: int = JUSTIFY_PATTERNS, verbose: bool = True):
    return [build(name, cfg, patterns, verbose) for cfg in SUITE[name]]


def persist(tampered, tj: Trojan):
    os.makedirs(TAMPERED_DIR, exist_ok=True)
    os.makedirs(TAMPERED_V, exist_ok=True)
    with open(os.path.join(TAMPERED_DIR, tj.name + ".pkl"), "wb") as f:
        pickle.dump(tampered, f)
    write_verilog(tampered, os.path.join(TAMPERED_V, tj.name + ".v"),
                  module=tj.circuit)
    save(tj)
    return tj.name


def load_tampered(name: str):
    with open(os.path.join(TAMPERED_DIR, name + ".pkl"), "rb") as f:
        c = pickle.load(f)
    c.index()
    return c


def suite_names(kind: str = "Seq"):
    """Names of the persisted tampered circuits.

    ``kind`` filters on the HT family encoded in the name suffix -- ``"Seq"``
    (the default, and the suite every earlier phase evaluates), ``"Comb"``, or
    ``None`` for both.  Defaulting to ``Seq`` keeps the Phase 3-6 results and
    the conftest guard unaffected when a combinational suite is also present.
    """
    from .platform import TROJAN_DIR
    if not os.path.isdir(TROJAN_DIR):
        return []
    names = sorted(f[:-4] for f in os.listdir(TROJAN_DIR) if f.endswith(".pkl"))
    return [n for n in names if kind is None or n.endswith(kind)]
