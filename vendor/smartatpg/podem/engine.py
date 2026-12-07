"""PODEM — Path-Oriented DEcision Making test generation.

P. Goel, *"An Implicit Enumeration Algorithm to Generate Tests for
Combinational Logic Circuits"*, IEEE Trans. Computers 30(3), 1981.

PODEM's defining property is that **every decision is a primary-input
assignment**; internal line values are only ever consequences, derived by
forward implication.  That bounds the decision tree by ``2^|PI|`` instead of
``2^|lines|``.

The engine here is written so that the one choice the paper cares about — which
fan-in to walk into during backtrace — is delegated to a pluggable
:class:`~smartatpg.podem.strategies.BacktraceStrategy`.  Distance, SCOAP,
random and (from Phase 5) the PPO agent are all just strategies; the search
itself is identical, so the metrics are directly comparable.

Implementation notes that matter for speed:

* Line values live in a plain Python ``list[int]``, not a NumPy array —
  scalar access is several times faster and this is the hottest data in the
  program.
* Forward implication is event driven over a level-ordered heap, so assigning
  a PI only re-evaluates its output cone.
* Backtracking undoes a recorded trail of ``(node, old_value)`` pairs instead
  of copying the whole value array.
* The D-frontier is derived from a small ordered set of lines currently
  holding ``D``/``D'`` rather than by scanning the circuit.
"""

from __future__ import annotations

import heapq
import time
from dataclasses import dataclass, field
from enum import Enum

from ..circuit.circuit import Circuit
from ..circuit.logic import (
    D, DBAR, GATE_TABLE, GOOD_L, GateType, INVERSION, NON_CONTROLLING, NOT_L,
    ONE, X, ZERO,
)
from .faults import STEM, Fault

#: PLAN.md Phase 2 asks for a backtrack limit shared by every strategy so the
#: comparison stays fair.  100 is the classic PODEM default and is what all
#: four strategies use unless overridden.
DEFAULT_BACKTRACK_LIMIT = 100

_XOR = int(GateType.XOR)
_XNOR = int(GateType.XNOR)


class Status(Enum):
    """Outcome of a test generation attempt for one fault."""

    DETECTED = "detected"
    #: Search space exhausted with no test — the fault is provably untestable.
    REDUNDANT = "redundant"
    #: Backtrack limit hit before the search space was exhausted; undetermined.
    ABORTED = "aborted"


@dataclass
class Metrics:
    """Effort counters, the four things the paper's Fig. 4 compares."""

    backtracks: int = 0
    backtraces: int = 0
    #: Primary-input assignments made.  This is *provably* equal to
    #: ``backtraces``: a backtrace only fails to produce a decision if it
    #: dead-ends at a gate with no unknown fan-in, and that cannot happen —
    #: forward implication is complete, so a gate whose output is still ``X``
    #: must have at least one ``X`` fan-in (if every fan-in were determined the
    #: gate's own value would have been computed).  The counter is kept as a
    #: cross-check: if it ever diverges from ``backtraces``, implication has a
    #: hole.  ``tests/test_phase2_podem.py`` asserts the invariant
    #: (DECISIONS.md **VD-20**).
    decisions: int = 0
    implications: int = 0
    runtime_s: float = 0.0

    def __iadd__(self, other: "Metrics") -> "Metrics":
        self.backtracks += other.backtracks
        self.backtraces += other.backtraces
        self.decisions += other.decisions
        self.implications += other.implications
        self.runtime_s += other.runtime_s
        return self


@dataclass
class PodemResult:
    """What one PODEM run produced."""

    fault: Fault
    status: Status
    #: Line values at the end of the run, or ``None`` if no test was found.
    state: list[int] | None
    metrics: Metrics = field(default_factory=Metrics)

    @property
    def detected(self) -> bool:
        return self.status is Status.DETECTED

    def pattern(self, circuit: Circuit) -> str | None:
        """The test vector over ``{0, 1, X}`` in PI order, or ``None``.

        A primary input carrying the target fault holds ``D``/``D'`` rather than
        a plain 0/1, because the engine stores each line's *post-fault* value.
        The vector is what gets applied to the good machine, so those are
        projected back through :data:`GOOD_L`.
        """
        if self.state is None:
            return None
        return "".join({ZERO: "0", ONE: "1"}.get(GOOD_L[self.state[p]], "X")
                       for p in circuit.pis)


@dataclass
class _Decision:
    """One PI assignment on the decision stack."""

    node: int
    value: int          # the *intended* good-machine value, 0 or 1
    trail: list[tuple[int, int]]
    flipped: bool = False


class PodemEngine:
    """Runs PODEM for one fault at a time on one circuit.

    A single engine is reused across faults (``run(fault)`` resets it), which
    keeps the per-node scratch arrays allocated.
    """

    def __init__(self, circuit: Circuit, strategy,
                 backtrack_limit: int = DEFAULT_BACKTRACK_LIMIT):
        self.circuit = circuit
        self.strategy = strategy
        self.backtrack_limit = backtrack_limit
        strategy.prepare(circuit)

        n = circuit.n_nodes
        # Hot-path copies: plain Python containers, no NumPy scalar boxing.
        self._gtype = circuit.gate_type.tolist()
        self._fanin = circuit.fanin
        self._fanout = circuit.fanout
        self._level = circuit.level.tolist()
        self._is_po = circuit.is_po.tolist()
        self._n = n

        self.value: list[int] = [X] * n
        self._in_queue = [False] * n
        self._seen = [0] * n           # generation-stamped visited marks
        self._stamp = 0

        # Per-fault state
        self.fault: Fault | None = None
        self.metrics = Metrics()
        self.pi_visits: dict[int, int] = {}
        self._d_lines: dict[int, None] = {}
        self._decisions: list[_Decision] = []
        self._fault_gate = -1
        self._fault_pin = STEM
        self._fault_stem = -1
        self._stuck = 0

    # ------------------------------------------------------------------
    # Per-fault setup
    # ------------------------------------------------------------------
    def reset(self, fault: Fault) -> None:
        """Clear all line values and install ``fault`` as the target."""
        self.value = [X] * self._n
        self.fault = fault
        self._stuck = fault.stuck
        self._fault_pin = fault.pin
        if fault.pin == STEM:
            self._fault_gate = -1
            self._fault_stem = fault.site
        else:
            self._fault_gate = fault.site
            self._fault_stem = self._fanin[fault.site][fault.pin]
        self.metrics = Metrics()
        self.pi_visits = {}
        self._d_lines = {}
        self._decisions = []

    # ------------------------------------------------------------------
    # Fault injection
    # ------------------------------------------------------------------
    def _faultify(self, good: int) -> int:
        """Apply the stuck-at fault to a fault-free value on the faulty line."""
        if good == X:
            return X
        if good == self._stuck:
            return good                      # fault not activated: line is fine
        return D if self._stuck == ZERO else DBAR

    def _pin_value(self, gate: int, pin: int) -> int:
        """Value gate ``gate`` actually sees on input ``pin``.

        Identical to the driver's line value except on the one fanout branch
        carrying a branch fault.
        """
        v = self.value[self._fanin[gate][pin]]
        if gate == self._fault_gate and pin == self._fault_pin:
            return self._faultify(v)
        return v

    def _evaluate(self, node: int) -> int:
        """Recompute one gate's output under five-valued logic, fault included."""
        gt = self._gtype[node]
        table, invert = GATE_TABLE[gt]
        sources = self._fanin[node]

        if table is None:                    # NOT / BUF
            acc = self._pin_value(node, 0)
            out = NOT_L[acc] if invert else acc
        else:
            acc = self._pin_value(node, 0)
            for pin in range(1, len(sources)):
                acc = table[acc][self._pin_value(node, pin)]
            out = NOT_L[acc] if invert else acc

        if node == self.fault.site and self._fault_pin == STEM:
            out = self._faultify(out)
        return out

    # ------------------------------------------------------------------
    # Value updates with D-line bookkeeping
    # ------------------------------------------------------------------
    def _set(self, node: int, new: int, trail: list[tuple[int, int]]) -> None:
        old = self.value[node]
        if old == new:
            return
        trail.append((node, old))
        self.value[node] = new
        if old == D or old == DBAR:
            self._d_lines.pop(node, None)
        if new == D or new == DBAR:
            self._d_lines[node] = None

    def _undo(self, trail: list[tuple[int, int]]) -> None:
        for node, old in reversed(trail):
            cur = self.value[node]
            self.value[node] = old
            if cur == D or cur == DBAR:
                self._d_lines.pop(node, None)
            if old == D or old == DBAR:
                self._d_lines[node] = None

    # ------------------------------------------------------------------
    # Forward implication
    # ------------------------------------------------------------------
    def _imply(self, pi: int, raw_value: int) -> list[tuple[int, int]]:
        """Assign a PI and propagate the consequences through its output cone."""
        trail: list[tuple[int, int]] = []
        start = raw_value
        if pi == self.fault.site and self._fault_pin == STEM:
            start = self._faultify(raw_value)
        self._set(pi, start, trail)

        queue: list[tuple[int, int]] = []
        in_queue = self._in_queue
        level = self._level
        for succ in self._fanout[pi]:
            if not in_queue[succ]:
                in_queue[succ] = True
                heapq.heappush(queue, (level[succ], succ))

        implications = 0
        while queue:
            _, node = heapq.heappop(queue)
            in_queue[node] = False
            implications += 1
            new = self._evaluate(node)
            if new == self.value[node]:
                continue
            self._set(node, new, trail)
            for succ in self._fanout[node]:
                if not in_queue[succ]:
                    in_queue[succ] = True
                    heapq.heappush(queue, (level[succ], succ))

        self.metrics.implications += implications
        return trail

    # ------------------------------------------------------------------
    # Search-state queries
    # ------------------------------------------------------------------
    def fault_activated(self) -> bool:
        """True once a ``D``/``D'`` exists on the faulty line."""
        if self._fault_pin == STEM:
            v = self.value[self.fault.site]
        else:
            v = self._pin_value(self._fault_gate, self._fault_pin)
        return v == D or v == DBAR

    def _fault_killed(self) -> bool:
        """True when the faulty line is stuck at a value that hides the fault."""
        if self._fault_pin == STEM:
            v = self.value[self.fault.site]
        else:
            v = self._pin_value(self._fault_gate, self._fault_pin)
        return v == ZERO or v == ONE

    def fault_at_output(self) -> bool:
        value, is_po = self.value, self._is_po
        for node in self._d_lines:
            if is_po[node]:
                v = value[node]
                if v == D or v == DBAR:
                    return True
        return False

    def d_frontier(self) -> list[int]:
        """Gates with at least one ``D``/``D'`` input and a still-unknown output."""
        value, fanout = self.value, self._fanout
        front: list[int] = []
        seen: set[int] = set()
        for line in self._d_lines:
            for succ in fanout[line]:
                if value[succ] == X and succ not in seen:
                    seen.add(succ)
                    front.append(succ)
        # A branch fault puts its D on one gate's input pin, not on any line,
        # so that gate never shows up through _d_lines.
        gate = self._fault_gate
        if gate >= 0 and value[gate] == X and gate not in seen:
            if self.fault_activated():
                front.append(gate)
        return front

    def x_path_exists(self, frontier: list[int]) -> bool:
        """Can any D-frontier gate still reach a PO through unknown lines?"""
        if not frontier:
            return False
        self._stamp += 1
        stamp = self._stamp
        seen, value, fanout, is_po = self._seen, self.value, self._fanout, self._is_po

        stack = list(frontier)
        while stack:
            node = stack.pop()
            if seen[node] == stamp:
                continue
            seen[node] = stamp
            if is_po[node]:
                return True
            for succ in fanout[node]:
                if value[succ] == X and seen[succ] != stamp:
                    stack.append(succ)
        return False

    # ------------------------------------------------------------------
    # Objective and backtrace
    # ------------------------------------------------------------------
    def objective(self, frontier: list[int] | None) -> tuple[int, int] | None:
        """The next ``(line, required good-machine value)`` goal.

        Two cases, exactly as in Goel's formulation: activate the fault if it
        is not yet activated, otherwise advance the D-frontier by driving one
        unknown input of a frontier gate to that gate's non-controlling value
        (the propagation D-cube rule).

        ``frontier`` is the D-frontier already computed by the main loop, or
        ``None`` when the fault is not activated yet.
        """
        if frontier is None:
            return self._fault_stem, ONE - self._stuck
        if not frontier:
            return None
        gate = self.strategy.select_frontier(self, frontier)

        non_controlling = NON_CONTROLLING[GateType(self._gtype[gate])]
        if non_controlling is None:
            # NOT/BUF cannot sit on the D-frontier (a D input gives a D output),
            # so this only fires on a malformed circuit.
            return None
        x_pins = [pin for pin in range(len(self._fanin[gate]))
                  if self._pin_value(gate, pin) == X]
        if not x_pins:
            return None
        pin = self.strategy.select_objective_pin(self, gate, x_pins, non_controlling)
        return self._fanin[gate][pin], non_controlling

    def backtrace(self, node: int, target: int) -> tuple[int, int]:
        """Walk from an objective back to a primary input.

        Returns ``(pi, value)``, or ``(-1, -1)`` when the walk dead-ends because
        every fan-in of some gate already carries a determinate value.

        The fan-in choice at each step is the strategy's — this is the decision
        the paper replaces with a learned policy.
        """
        self.metrics.backtraces += 1
        value, fanin, gtype = self.value, self._fanin, self._gtype

        while gtype[node] != int(GateType.INPUT):
            gate_type = gtype[node]
            target ^= INVERSION[gate_type]
            sources = fanin[node]
            pins = [pin for pin in range(len(sources)) if value[sources[pin]] == X]
            if not pins:
                return -1, -1

            if gate_type == _XOR or gate_type == _XNOR:
                # XOR has no controlling value, so the value required on the
                # chosen input depends on the parity already fixed by the
                # inputs that are no longer X.  Every candidate pin is X and
                # so contributes nothing, which is why one parity serves them
                # all.  Ignoring this doubles the search at every XOR gate.
                for src in sources:
                    if GOOD_L[value[src]] == ONE:
                        target ^= 1

            pin = pins[0] if len(pins) == 1 else \
                self.strategy.choose_fanin(self, node, target, pins)
            node = sources[pin]

        self.pi_visits[node] = self.pi_visits.get(node, 0) + 1
        self.strategy.on_pi_reached(self, node, target)
        return node, target

    def mask_vector(self, node: int) -> list[int]:
        """The paper's mask vector ``m`` for one line (paper §3.2.2).

        Length is the circuit's maximum fan-in.  A bit is 1 for a real fan-in
        that is still a legal backtrace target and 0 for padding beyond this
        node's fan-in or for a fan-in whose value is already determined
        (DECISIONS.md **VD-8**).
        """
        sources = self._fanin[node]
        value = self.value
        mask = [0] * self.circuit.max_fanin
        for pin, src in enumerate(sources):
            if value[src] == X:
                mask[pin] = 1
        return mask

    # ------------------------------------------------------------------
    # Decision stack
    # ------------------------------------------------------------------
    # Public since the integration into this project: INTEGRATION_NOTES.md §5 names
    # decide/backtrack as the intended extension point for external drivers of
    # the search (line justification, multi-target accumulation), and says
    # promoting them "is the right cleanup" once the export is owned.  The
    # underscore names are kept as aliases so the engine's own loop and any
    # parent-project code keep working unchanged.
    def decide(self, pi: int, value: int) -> None:
        """Assign a primary input and run forward implication."""
        trail = self._imply(pi, value)
        self._decisions.append(_Decision(pi, value, trail))
        self.metrics.decisions += 1

    def backtrack(self) -> bool:
        """Reverse the most recent reversible decision.

        Returns False when the decision stack is exhausted, i.e. the whole
        search space has been enumerated and the fault is redundant.
        """
        while self._decisions:
            decision = self._decisions[-1]
            self._undo(decision.trail)
            if not decision.flipped:
                decision.flipped = True
                decision.value = ONE - decision.value
                decision.trail = self._imply(decision.node, decision.value)
                self.metrics.backtracks += 1
                return True
            self._decisions.pop()
        return False

    _decide = decide
    _backtrack = backtrack

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------
    def run(self, fault: Fault) -> PodemResult:
        """Generate a test for one fault."""
        started = time.perf_counter()
        self.reset(fault)
        self.strategy.begin_fault(self, fault)

        status = Status.REDUNDANT
        while True:
            if self.fault_at_output():
                status = Status.DETECTED
                break

            frontier: list[int] | None = None
            dead_end = self._fault_killed()
            if not dead_end:
                if self.fault_activated():
                    frontier = self.d_frontier()
                    dead_end = not frontier or not self.x_path_exists(frontier)
                else:
                    # Not activated yet, but the fault site must still keep an
                    # unknown path to some primary output, or nothing it could
                    # ever produce would be observable.
                    dead_end = not self.x_path_exists([self._fault_stem])

            if dead_end:
                if self.metrics.backtracks >= self.backtrack_limit:
                    status = Status.ABORTED
                    break
                if not self._backtrack():
                    status = Status.REDUNDANT
                    break
                continue

            goal = self.objective(frontier)
            pi, pi_value = (-1, -1) if goal is None else self.backtrace(*goal)
            if pi < 0:
                if self.metrics.backtracks >= self.backtrack_limit:
                    status = Status.ABORTED
                    break
                if not self._backtrack():
                    status = Status.REDUNDANT
                    break
                continue

            self._decide(pi, pi_value)

        self.metrics.runtime_s = time.perf_counter() - started
        state = list(self.value) if status is Status.DETECTED else None
        result = PodemResult(fault=fault, status=status, state=state,
                             metrics=self.metrics)
        self.strategy.on_fault_done(self, result)
        return result


def generate_test(circuit: Circuit, fault: Fault, strategy,
                  backtrack_limit: int = DEFAULT_BACKTRACK_LIMIT) -> PodemResult:
    """One-shot convenience wrapper around :class:`PodemEngine`."""
    return PodemEngine(circuit, strategy, backtrack_limit).run(fault)
