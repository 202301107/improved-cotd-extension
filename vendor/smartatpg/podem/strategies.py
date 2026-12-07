"""Backtrace strategies — the one decision SmartATPG replaces with learning.

Every strategy plugs into the same :class:`~smartatpg.podem.engine.PodemEngine`,
so a comparison between them isolates the effect of the decision policy and
nothing else.  Three hooks matter:

``choose_fanin``
    At a gate with several unknown fan-ins during backtrace, which one do we
    walk into?  This is the paper's action space (§3.2.2, "Action design") and
    is what the PPO agent takes over in Phase 5.
``select_frontier``
    Which D-frontier gate do we try to propagate the fault effect through?
``select_objective_pin``
    Which unknown input of that gate becomes the next objective?

Strategies shipped here:

``RandomStrategy``
    Uniform choice.  The floor that any heuristic must beat.
``DistanceStrategy``
    Goel's original PODEM heuristic [4]: prefer the shortest remaining path.
``ScoapStrategy``
    SCOAP-guided [16]: prefer the cheapest line to control / observe.
"""

from __future__ import annotations

import random

import numpy as np

from ..circuit.circuit import Circuit
from ..circuit.logic import CONTROLLING
from .scoap import UNOBSERVABLE, scoap_for


class BacktraceStrategy:
    """Base class; the default behaviour is "always take the first option".

    Subclasses override only the hooks they care about.  The lifecycle hooks
    (:meth:`begin_fault`, :meth:`on_pi_reached`, :meth:`on_fault_done`) do
    nothing here but are what the Phase 4 RL environment uses to observe the
    search without the engine needing to know about reinforcement learning.
    """

    name = "first"

    def prepare(self, circuit: Circuit) -> None:
        """Precompute anything circuit-specific.  Called once per circuit."""

    # -- decision hooks -------------------------------------------------
    def choose_fanin(self, engine, node: int, target: int, pins: list[int]) -> int:
        """Pick one of ``pins`` (input pin indices of ``node``) to descend into.

        ``target`` is the value the chosen fan-in must take, already corrected
        for ``node``'s inversion.
        """
        return pins[0]

    def select_frontier(self, engine, frontier: list[int]) -> int:
        return frontier[0]

    def select_objective_pin(self, engine, gate: int, x_pins: list[int],
                             non_controlling: int) -> int:
        return x_pins[0]

    # -- lifecycle hooks ------------------------------------------------
    def begin_fault(self, engine, fault) -> None:
        """Called once at the start of each fault's search."""

    def on_pi_reached(self, engine, pi: int, value: int) -> None:
        """Called each time a backtrace terminates at a primary input."""

    def on_fault_done(self, engine, result) -> None:
        """Called once when a fault's search ends, whatever the outcome."""


class RandomStrategy(BacktraceStrategy):
    """Uniform random choice at every decision point.

    Seeded so that runs are reproducible; the seed is re-derived per fault from
    the fault itself so that results do not depend on fault ordering.
    """

    name = "random"

    def __init__(self, seed: int = 0):
        self.seed = seed
        self._rng = random.Random(seed)

    def begin_fault(self, engine, fault) -> None:
        self._rng = random.Random((self.seed, fault.site, fault.stuck, fault.pin).
                                  __hash__() & 0xFFFFFFFF)

    def choose_fanin(self, engine, node, target, pins):
        return self._rng.choice(pins)

    def select_frontier(self, engine, frontier):
        return self._rng.choice(frontier)

    def select_objective_pin(self, engine, gate, x_pins, non_controlling):
        return self._rng.choice(x_pins)


def _distances(circuit: Circuit) -> tuple[np.ndarray, np.ndarray]:
    """Shortest-path distance of every line to a PI and to a PO.

    Level counts the *longest* path from a PI, which is the wrong quantity for
    a "pick the nearest input" heuristic, so both distances are computed here
    as genuine shortest paths — one forward sweep and one backward sweep in
    level order.
    """
    n = circuit.n_nodes
    to_pi = np.zeros(n, dtype=np.int64)
    for node in circuit.topo_order:
        sources = circuit.fanin[node]
        if sources:
            to_pi[node] = 1 + min(to_pi[s] for s in sources)

    to_po = np.full(n, UNOBSERVABLE, dtype=np.int64)
    to_po[circuit.pos] = 0
    for node in circuit.topo_order[::-1]:
        for succ in circuit.fanout[node]:
            if to_po[succ] + 1 < to_po[node]:
                to_po[node] = to_po[succ] + 1
    return to_pi, to_po


def distances_for(circuit: Circuit) -> tuple[np.ndarray, np.ndarray]:
    """Memoised :func:`_distances`, cached on the circuit itself.

    See :meth:`Circuit.cached` for why this is not a module-level dict keyed by
    ``id(circuit)``.
    """
    return circuit.cached("distances", lambda: _distances(circuit))


def clear_cache(circuit: Circuit | None = None) -> None:
    """Drop one circuit's cached distances; a no-op when given nothing."""
    if circuit is not None:
        circuit.__dict__.get("_derived", {}).pop("distances", None)


class DistanceStrategy(BacktraceStrategy):
    """Goel's distance heuristic: always take the shortest remaining path.

    During backtrace, descend into the fan-in that is closest to a primary
    input, so a PI is reached in as few steps as possible.  On the D-frontier,
    propagate through the gate closest to a primary output.
    """

    name = "distance"

    def __init__(self):
        self._to_pi: list[int] = []
        self._to_po: list[int] = []

    def prepare(self, circuit: Circuit) -> None:
        to_pi, to_po = distances_for(circuit)
        self._to_pi = to_pi.tolist()
        self._to_po = to_po.tolist()

    def choose_fanin(self, engine, node, target, pins):
        if not self._to_pi:
            self.prepare(engine.circuit)
        sources = engine.circuit.fanin[node]
        to_pi = self._to_pi
        return min(pins, key=lambda pin: (to_pi[sources[pin]], pin))

    def select_frontier(self, engine, frontier):
        if not self._to_po:
            self.prepare(engine.circuit)
        to_po = self._to_po
        return min(frontier, key=lambda gate: (to_po[gate], gate))

    def select_objective_pin(self, engine, gate, x_pins, non_controlling):
        if not self._to_pi:
            self.prepare(engine.circuit)
        sources = engine.circuit.fanin[gate]
        to_pi = self._to_pi
        return min(x_pins, key=lambda pin: (to_pi[sources[pin]], pin))


class ScoapStrategy(BacktraceStrategy):
    """SCOAP-guided PODEM: always take the cheapest line.

    During backtrace, descend into the fan-in whose controllability cost for
    the required value is lowest.  On the D-frontier, propagate through the
    gate with the lowest observability cost, and target its cheapest unknown
    input.
    """

    name = "scoap"

    def __init__(self):
        self._cc = ([], [])
        self._co: list[int] = []

    def prepare(self, circuit: Circuit) -> None:
        scoap = scoap_for(circuit)
        self._cc = (scoap.cc0.tolist(), scoap.cc1.tolist())
        self._co = scoap.co.tolist()

    def _cost(self, node: int, value: int) -> int:
        return self._cc[value][node]

    def choose_fanin(self, engine, node, target, pins):
        """Easiest input when one input suffices, hardest when all are needed.

        If ``target`` is the gate's controlling value then a single input at
        that value already forces the output, so the cheapest one wins.  If it
        is the non-controlling value then *every* input has to reach it, and
        the standard SCOAP-guided rule is to attack the most expensive input
        first: it is the bottleneck, so an impossible objective fails fast
        instead of after justifying all the easy inputs (DECISIONS.md
        **VD-9**).
        """
        if not self._co:
            self.prepare(engine.circuit)
        sources = engine.circuit.fanin[node]
        cc = self._cc[target]
        if CONTROLLING[engine.circuit.type_of(node)] == target:
            return min(pins, key=lambda pin: (cc[sources[pin]], pin))
        return max(pins, key=lambda pin: (cc[sources[pin]], -pin))

    def select_frontier(self, engine, frontier):
        if not self._co:
            self.prepare(engine.circuit)
        co = self._co
        return min(frontier, key=lambda gate: (co[gate], gate))

    def select_objective_pin(self, engine, gate, x_pins, non_controlling):
        if not self._co:
            self.prepare(engine.circuit)
        sources = engine.circuit.fanin[gate]
        cc = self._cc[non_controlling]
        return min(x_pins, key=lambda pin: (cc[sources[pin]], pin))


#: Strategies available by name on the command line and in the Phase 7 sweep.
STRATEGY_REGISTRY = {
    "random": RandomStrategy,
    "distance": DistanceStrategy,
    "scoap": ScoapStrategy,
}


def make_strategy(name: str, **kwargs) -> BacktraceStrategy:
    """Instantiate a registered strategy by name."""
    if name not in STRATEGY_REGISTRY:
        raise KeyError(f"unknown strategy {name!r}; known: {sorted(STRATEGY_REGISTRY)}")
    return STRATEGY_REGISTRY[name](**kwargs)
