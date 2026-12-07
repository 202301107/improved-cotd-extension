"""Single-fault-propagation fault simulator, used for fault dropping.

After PODEM generates a test for one target fault, that same vector usually
detects many other faults for free.  Simulating them and dropping the detected
ones is what keeps real ATPG from calling the test generator once per fault, and
PLAN.md Phase 2 requires it both for fault dropping and for measuring coverage.

The algorithm is *single fault propagation* (SFP): simulate the good machine
once per vector, then, for each candidate fault, push the one differing line
into a level-ordered queue and propagate only the lines whose value actually
changes.  The difference front collapses almost immediately for most faults, so
the average cost per fault is a handful of gate evaluations rather than a full
circuit pass.

Values here are two-valued (0/1) — a fully specified vector leaves no unknowns,
and the D-algebra is only needed while PODEM still has X's on lines.
"""

from __future__ import annotations

import heapq
import random

from ..circuit.circuit import Circuit
from ..circuit.logic import GATE_TABLE, GOOD_L, GateType, NOT_L, ONE, X, ZERO
from .faults import STEM, Fault


class FaultSimulator:
    """Simulates one vector at a time against many faults."""

    def __init__(self, circuit: Circuit):
        self.circuit = circuit
        self._gtype = circuit.gate_type.tolist()
        self._fanin = circuit.fanin
        self._fanout = circuit.fanout
        self._level = circuit.level.tolist()
        self._is_po = circuit.is_po.tolist()
        self._input_type = int(GateType.INPUT)
        self.good: list[int] = [X] * circuit.n_nodes

    # ------------------------------------------------------------------
    def set_vector(self, pi_values: list[int]) -> list[int]:
        """Simulate the good machine for a fully specified input vector."""
        if len(pi_values) != len(self.circuit.pis):
            raise ValueError(f"expected {len(self.circuit.pis)} PI values, "
                             f"got {len(pi_values)}")
        good = [X] * self.circuit.n_nodes
        for pi, bit in zip(self.circuit.pis, pi_values):
            good[pi] = bit
        gtype, fanin, input_type = self._gtype, self._fanin, self._input_type
        for node in self.circuit.topo_order:
            gt = gtype[node]
            if gt == input_type:
                continue
            table, invert = GATE_TABLE[gt]
            sources = fanin[node]
            acc = good[sources[0]]
            if table is not None:
                for k in range(1, len(sources)):
                    acc = table[acc][good[sources[k]]]
            good[node] = NOT_L[acc] if invert else acc
        self.good = good
        return good

    # ------------------------------------------------------------------
    def detects(self, fault: Fault) -> bool:
        """Does the current vector expose ``fault`` at a primary output?"""
        good = self.good
        fanin, fanout, gtype, level = self._fanin, self._fanout, self._gtype, self._level
        is_po = self._is_po

        stem = fault.site if fault.pin == STEM else fanin[fault.site][fault.pin]
        if good[stem] == fault.stuck:
            return False                      # fault not activated by this vector

        diff: dict[int, int] = {}
        queue: list[tuple[int, int]] = []
        queued: set[int] = set()

        def push(node: int) -> None:
            if node not in queued:
                queued.add(node)
                heapq.heappush(queue, (level[node], node))

        if fault.pin == STEM:
            diff[stem] = fault.stuck
            if is_po[stem]:
                return True
            for succ in fanout[stem]:
                push(succ)
        else:
            # The branch carries the faulty value into exactly one gate pin;
            # every other consumer of the stem still sees the good value.
            push(fault.site)

        faulty_pin = fault.pin
        faulty_gate = fault.site if fault.pin != STEM else -1

        while queue:
            _, node = heapq.heappop(queue)
            queued.discard(node)
            table, invert = GATE_TABLE[gtype[node]]
            sources = fanin[node]

            def pin_value(k: int) -> int:
                if node == faulty_gate and k == faulty_pin:
                    return fault.stuck
                src = sources[k]
                return diff.get(src, good[src])

            acc = pin_value(0)
            if table is not None:
                for k in range(1, len(sources)):
                    acc = table[acc][pin_value(k)]
            out = NOT_L[acc] if invert else acc

            if out == good[node]:
                continue                      # difference died here
            diff[node] = out
            if is_po[node]:
                return True
            for succ in fanout[node]:
                push(succ)

        return False

    # ------------------------------------------------------------------
    def detected_among(self, faults) -> list[Fault]:
        """Every fault in ``faults`` that the current vector detects."""
        return [f for f in faults if self.detects(f)]


def fill_unknowns(pattern_state: list[int], circuit: Circuit,
                  rng: random.Random | None = None) -> list[int]:
    """Turn a PODEM result (which leaves lines at ``X``) into a real vector.

    Unassigned primary inputs are filled randomly.  This is safe: five-valued
    PODEM is pessimistic, so a ``D`` reaching a primary output holds for *every*
    completion of the unknown inputs — the target fault stays detected — while a
    random fill maximises how many *other* faults the vector happens to catch,
    which is what makes fault dropping effective (DECISIONS.md **VD-10**).
    """
    rng = rng or random.Random(0)
    bits = []
    for pi in circuit.pis:
        # A primary input carrying the target fault holds D/D', not 0/1, since
        # the engine stores post-fault line values.  The vector is applied to
        # the good machine, so project it back first.
        value = GOOD_L[pattern_state[pi]]
        bits.append(value if value in (ZERO, ONE) else rng.randint(0, 1))
    return bits
