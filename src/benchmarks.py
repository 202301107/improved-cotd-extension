"""Central registry of the five benchmark circuits used by the paper."""
from __future__ import annotations

import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SYNTH = os.path.join(ROOT, "netlists", "synth")
SMALL = os.path.join(ROOT, "netlists", "small")
RESULTS = os.path.join(ROOT, "results")

# Table 1 of "The Improved COTD Technique ..." (GLSVLSI '22).
PAPER_TABLE1 = {
    "s13207": dict(gates=1962, signals=5810, inputs=60, outputs=152),
    "s15850": dict(gates=2145, signals=5997, inputs=75, outputs=150),
    "wb_uart": dict(gates=4813, signals=17203, inputs=52, outputs=8),
    "s35932": dict(gates=5145, signals=15198, inputs=33, outputs=320),
    "s38417": dict(gates=5794, signals=18402, inputs=26, outputs=106),
}

BENCHMARKS = list(PAPER_TABLE1)


def netlist_path(name: str) -> str:
    return os.path.join(SYNTH, name + ".v")


def load_benchmark(name: str):
    from .parser.verilog import load
    return load(netlist_path(name), name)


def load_small(name: str):
    from .parser.verilog import load
    return load(os.path.join(SMALL, name + ".bench"), name)
