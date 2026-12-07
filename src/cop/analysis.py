"""COP -- Controllability/Observability Program (Brglez, Fujiwara, Mercer,
Kinney 1984): analytic signal probability by one forward topological pass
over the circuit, under an independence assumption at every gate (no
simulation, no reconvergent-fanout correlation tracked).

This is a genuinely different *measure* from both SCOAP (this project's own
screen, which counts minimum test-generation effort, not probability) and
g-sim's empirical rare-net front end (`scripts/plan9_armg.py`, which
estimates the same quantity COP computes exactly here -- signal probability
-- but by simulating N=2048 random patterns). PLAN16 WS-3's bake-off exists
to separate "static analysis is the wrong tool" from "SCOAP is the wrong
static measure" (ID-107): COP is the second static point of comparison.

Boundary conditions, chosen to match this project's own SCOAP convention
(`src/scoap/analysis.py`) rather than invent a new one: every primary input
at p1=0.5, constants at their fixed value, and -- because every benchmark in
this project is evaluated full-scan -- every flip-flop's Q net is a
pseudo-primary-input at p1=0.5 too, exactly as `Circuit.comb_order()`
already treats it as a source for the combinational topological walk this
module reuses unmodified.

Each combinational cell's output probability is computed exactly from its
own truth table (`Circuit.COMB_CELLS`, already used by the simulator) under
the assumption that its inputs are probabilistically independent -- the
textbook COP approximation, and the specific property ("COP ignores
reconvergent fanout") the correlation diagnostic (WS-3 point 5) exists to
locate the cost of.
"""
from __future__ import annotations

import itertools

import numpy as np

from ..circuit import COMB_CELLS, Circuit, is_seq


def controllability(circuit: Circuit) -> np.ndarray:
    """Per-net `p1` (probability the net is 1), analytic, one pass.

    Returns a float array indexed by net id. Every net reachable from a
    primary input, a constant, or a flip-flop Q (this project's benchmarks
    are always evaluated full-scan) gets a value; anything else keeps the
    array's default (0.5), matching SCOAP's own "uninitialized reads as the
    boundary condition" convention rather than leaving it undefined.
    """
    n_nets = len(circuit.nets)
    p1 = np.full(n_nets, 0.5, dtype=float)

    if circuit.const0 is not None:
        p1[circuit.const0] = 0.0
    if circuit.const1 is not None:
        p1[circuit.const1] = 1.0
    # PIs and clocks are already 0.5 by the array's default; set explicitly
    # so the boundary condition is visible in the code, not just implied.
    for n in circuit.pis:
        p1[n] = 0.5
    for n in circuit.clocks:
        p1[n] = 0.5
    for g in circuit.gates:
        if is_seq(g.type):
            p1[g.out] = 0.5   # pseudo-PI: this project's own full-scan view

    for gi in circuit.comb_order():
        g = circuit.gates[gi]
        ports, fn = COMB_CELLS[g.type]
        probs = [p1[n] for n in g.ins]
        total = 0.0
        for combo in itertools.product((0, 1), repeat=len(ports)):
            if fn(*combo):
                term = 1.0
                for bit, p in zip(combo, probs):
                    term *= p if bit else (1.0 - p)
                total += term
        p1[g.out] = total

    return p1


def rarity(p1: np.ndarray) -> np.ndarray:
    """`min(p0, p1)` per net -- how close to deterministic the rarer value
    is; lower is rarer, matching the sense `rare_net_front_end`'s own
    `min(p, 1-p)` uses, so the two are directly comparable."""
    return np.minimum(p1, 1.0 - p1)
