"""smartatpg — classical PODEM ATPG, exported as a standalone library.

This is a **minimal slice** of a larger reproduction project, cut for external
integration.  It contains the classical half only: netlist parsing, the circuit
representation, five-valued simulation, PODEM, the pluggable backtrace
strategies, stuck-at fault generation and collapsing, fault simulation, and the
effort metrics.

Deliberately **not** included: the graph convolutional network, the PPO/RND
reinforcement-learning agent, training, checkpoints, and every result artifact.
Nothing here imports torch; the only third-party dependency is numpy.

Start with ``INTEGRATION_NOTES.md`` in this directory.

Quick start::

    from smartatpg import parse_file, collapsed_faults, make_strategy, run_atpg

    circuit = parse_file("netlists/c432.v")
    report = run_atpg(circuit, make_strategy("scoap"))
    print(report.detected, "/", report.n_faults,
          f"{100 * report.fault_coverage:.3f}%")
"""

from __future__ import annotations

__version__ = "0.1.0"

# -- circuit -----------------------------------------------------------------
from .circuit.circuit import Circuit, CircuitError
from .circuit.logic import (CONTROLLING, DBAR, NON_CONTROLLING, ONE,
                            SYMBOL_VALUE, VALUE_SYMBOL, VALUES, X, ZERO, D,
                            GateType, eval_gate, gate_type_from_name,
                            good_value, is_faulty, symbol)

# -- parsing -----------------------------------------------------------------
from .parser.netlist import parse_bench, parse_file, parse_verilog

# -- faults ------------------------------------------------------------------
from .podem.faults import (STEM, Fault, all_faults, checkpoint_faults,
                           collapsed_faults)

# -- engine ------------------------------------------------------------------
from .podem.engine import (DEFAULT_BACKTRACK_LIMIT, Metrics, PodemEngine,
                           PodemResult, Status)

# -- strategies --------------------------------------------------------------
from .podem.strategies import (STRATEGY_REGISTRY, BacktraceStrategy,
                               DistanceStrategy, RandomStrategy, ScoapStrategy,
                               make_strategy)

# -- testability -------------------------------------------------------------
from .podem.scoap import UNOBSERVABLE, Scoap, compute_scoap, scoap_for

# -- fault simulation and the full flow --------------------------------------
from .podem.faultsim import FaultSimulator, fill_unknowns
from .podem.atpg import AtpgReport, run_atpg

__all__ = [
    "Circuit", "CircuitError", "GateType", "gate_type_from_name",
    "ZERO", "ONE", "X", "D", "DBAR", "VALUES", "VALUE_SYMBOL", "SYMBOL_VALUE",
    "symbol", "is_faulty", "good_value", "eval_gate",
    "CONTROLLING", "NON_CONTROLLING",
    "parse_file", "parse_verilog", "parse_bench",
    "Fault", "STEM", "all_faults", "checkpoint_faults", "collapsed_faults",
    "PodemEngine", "PodemResult", "Metrics", "Status",
    "DEFAULT_BACKTRACK_LIMIT",
    "BacktraceStrategy", "RandomStrategy", "DistanceStrategy", "ScoapStrategy",
    "make_strategy", "STRATEGY_REGISTRY",
    "Scoap", "compute_scoap", "scoap_for", "UNOBSERVABLE",
    "FaultSimulator", "fill_unknowns",
    "run_atpg", "AtpgReport",
]
