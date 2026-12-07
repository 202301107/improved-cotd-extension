"""SCOAP combinational testability measures.

Goldstein & Thigpen, *"SCOAP: Sandia Controllability/Observability Analysis
Program"*, DAC 1980.  Three numbers per line:

``CC0`` / ``CC1``
    Combinational 0- / 1-controllability: how many line assignments it takes to
    force this line to 0 / 1.  A primary input costs 1.
``CO``
    Combinational observability: how much extra work it takes to make this
    line's value visible at a primary output.  A primary output costs 0.

SCOAP is used twice in this project: as the classical ``scoap`` backtrace
heuristic in Phase 2, and as three of the node features fed to the GCN in
Phase 3 (paper §3.2.1, "SCOAP measurements (C0, C1, O)").

Both passes are single-sweep in level order rather than the fixed-point
iteration in the reference notebook: controllability only ever depends on
fan-in (strictly lower level), and observability only on fan-out (strictly
higher level), so one sweep in the right direction is exact.  That turns an
O(n * iterations) computation into O(n + edges).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..circuit.circuit import Circuit
from ..circuit.logic import GateType

#: Stand-in for "unreachable"; kept finite so the values stay usable as ML
#: features and as sort keys.  No real ISCAS line comes close to this.
UNOBSERVABLE = 1 << 30


@dataclass(frozen=True)
class Scoap:
    """Per-line SCOAP measures, indexed by node id."""

    cc0: np.ndarray
    cc1: np.ndarray
    co: np.ndarray

    def controllability(self, node: int, value: int) -> int:
        """Cost of driving ``node`` to ``value`` (0 or 1)."""
        return int(self.cc0[node] if value == 0 else self.cc1[node])

    def as_dict(self, circuit: Circuit) -> dict[str, tuple[int, int, int]]:
        return {circuit.node_names[i]: (int(self.cc0[i]), int(self.cc1[i]),
                                        int(self.co[i]))
                for i in range(circuit.n_nodes)}


def _controllability(circuit: Circuit) -> tuple[np.ndarray, np.ndarray]:
    n = circuit.n_nodes
    cc0 = np.zeros(n, dtype=np.int64)
    cc1 = np.zeros(n, dtype=np.int64)

    for node in circuit.topo_order:
        gtype = circuit.type_of(node)
        if gtype is GateType.INPUT:
            cc0[node] = cc1[node] = 1
            continue

        sources = circuit.fanin[node]
        in0 = [cc0[s] for s in sources]
        in1 = [cc1[s] for s in sources]

        if gtype is GateType.AND:
            # 0 needs the cheapest single 0; 1 needs every input at 1.
            zero, one = min(in0), sum(in1)
        elif gtype is GateType.NAND:
            zero, one = sum(in1), min(in0)
        elif gtype is GateType.OR:
            zero, one = sum(in0), min(in1)
        elif gtype is GateType.NOR:
            zero, one = min(in1), sum(in0)
        elif gtype is GateType.NOT:
            zero, one = in1[0], in0[0]
        elif gtype is GateType.BUF:
            zero, one = in0[0], in1[0]
        else:  # XOR / XNOR
            zero, one = _xor_controllability(in0, in1, invert=gtype is GateType.XNOR)

        cc0[node] = zero + 1
        cc1[node] = one + 1

    return cc0, cc1


def _xor_controllability(in0, in1, invert: bool) -> tuple[int, int]:
    """Cheapest even / odd parity assignment across an XOR's inputs.

    Tracked as a two-state DP over parity, which generalises the usual
    two-input formula ``min(cc0+cc0, cc1+cc1)`` / ``min(cc0+cc1, cc1+cc0)`` to
    the arbitrary fan-in an XNOR tree can have.
    """
    even, odd = 0, UNOBSERVABLE
    for c0, c1 in zip(in0, in1):
        even, odd = min(even + c0, odd + c1), min(odd + c0, even + c1)
    return (odd, even) if invert else (even, odd)


def _observability(circuit: Circuit, cc0: np.ndarray, cc1: np.ndarray) -> np.ndarray:
    n = circuit.n_nodes
    co = np.full(n, UNOBSERVABLE, dtype=np.int64)
    co[circuit.pos] = 0

    # Reverse level order: a node's observability depends only on its fanout,
    # which sits at strictly higher levels.
    for node in circuit.topo_order[::-1]:
        for succ, pin in zip(circuit.fanout[node], circuit.pin_of_fanout[node]):
            gtype = circuit.type_of(succ)
            others = [s for k, s in enumerate(circuit.fanin[succ]) if k != pin]

            if gtype in (GateType.AND, GateType.NAND):
                # Every other input must be non-controlling, i.e. 1.
                extra = sum(int(cc1[s]) for s in others)
            elif gtype in (GateType.OR, GateType.NOR):
                extra = sum(int(cc0[s]) for s in others)
            elif gtype in (GateType.NOT, GateType.BUF):
                extra = 0
            else:  # XOR / XNOR: any fixed value on the other inputs works.
                extra = sum(min(int(cc0[s]), int(cc1[s])) for s in others)

            candidate = int(co[succ]) + extra + 1
            if candidate < co[node]:
                co[node] = candidate

    return co


def compute_scoap(circuit: Circuit) -> Scoap:
    """Compute CC0, CC1 and CO for every line of ``circuit``."""
    cc0, cc1 = _controllability(circuit)
    co = _observability(circuit, cc0, cc1)
    return Scoap(cc0=cc0, cc1=cc1, co=co)


def scoap_for(circuit: Circuit) -> Scoap:
    """Memoised :func:`compute_scoap`, cached on the circuit itself.

    SCOAP is structural, so it is computed once per circuit and reused by every
    fault, every strategy and every RL rollout.  See :meth:`Circuit.cached` for
    why the cache is not a module-level dict keyed by ``id(circuit)``.
    """
    return circuit.cached("scoap", lambda: compute_scoap(circuit))


def clear_cache(circuit: Circuit | None = None) -> None:
    """Drop one circuit's cached SCOAP; a no-op when given nothing."""
    if circuit is not None:
        circuit.__dict__.get("_derived", {}).pop("scoap", None)
