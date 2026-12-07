"""Scan-chain modelling.

Full scan makes every flip-flop directly controllable and observable: its Q net
becomes a pseudo primary input and its D net a pseudo primary output.  Partial
scan does that for a subset only; the remaining flops stay sequential and are
handled by the sequential SCOAP rules (see DECISIONS.md V5).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from ..circuit import SEQ_RESET_VALUE, Circuit

FS, PS = "FS", "PS"

# Fraction of flip-flops on the scan chain in a partial-scan design.  The paper
# does not state its partial-scan ratio; 50% chosen and documented (DECISIONS V9).
DEFAULT_PS_RATIO = 0.5


@dataclass(frozen=True)
class ScanConfig:
    kind: str                 # "FS" or "PS"
    scanned: frozenset        # gate indices of scanned flip-flops
    ratio: float = 1.0
    seed: int = 0

    @property
    def label(self):
        return self.kind


def scannable(circuit: Circuit):
    """Flip-flops eligible for the scan chain.

    Flops belonging to an inserted hardware Trojan are excluded: COTD 2017 notes
    that a Trojan is not expected to contain scan flip-flops, since stitching
    them into the chain would alter the scan architecture and would hand the
    attacker's state element pseudo-primary-input controllability -- destroying
    the stealth the Trojan depends on (DECISIONS.md V16).
    """
    return [i for i in circuit.dffs if not circuit.gates[i].ht]


def full_scan(circuit: Circuit) -> ScanConfig:
    return ScanConfig(FS, frozenset(scannable(circuit)), 1.0, 0)


def partial_scan(circuit: Circuit, ratio: float = DEFAULT_PS_RATIO,
                 seed: int = 0) -> ScanConfig:
    """Scan a uniformly random subset of the flip-flops.

    Selection policy: uniform random sample without replacement, drawn from a
    seeded RNG so the choice is reproducible across runs and phases.
    """
    dffs = sorted(scannable(circuit))
    k = int(round(ratio * len(dffs)))
    rng = random.Random(seed)
    return ScanConfig(PS, frozenset(rng.sample(dffs, k)), ratio, seed)


def make_scan(circuit: Circuit, kind: str, ratio: float = DEFAULT_PS_RATIO,
              seed: int = 0) -> ScanConfig:
    return full_scan(circuit) if kind == FS else partial_scan(circuit, ratio, seed)


def scan_view(circuit: Circuit, scan: ScanConfig):
    """Pseudo-PI / pseudo-PO nets implied by a scan configuration.

    Returns ``(pseudo_pi_nets, pseudo_po_nets, unscanned_gate_indices)``.  A flop
    whose Q net is also a real primary output, or whose D net is also a real
    primary input, is still listed; callers union these with the real PI/PO sets.
    """
    ppi, ppo, unscanned = set(), set(), []
    for gi in circuit.dffs:
        g = circuit.gates[gi]
        if gi in scan.scanned:
            ppi.add(g.out)
            ppo.update(g.data_ins)
        else:
            unscanned.append(gi)
    return ppi, ppo, unscanned


def reset_nets(circuit: Circuit):
    """Nets driving an asynchronous reset/set pin of a flip-flop.

    These are held inactive during functional random-pattern simulation, so the
    design is not being reset half the time (DECISIONS.md V10).
    """
    out = {}
    for g in circuit.gates:
        if g.type in SEQ_RESET_VALUE:
            out[g.seq_net("R")] = 0  # active-high reset -> hold at 0
    return out
