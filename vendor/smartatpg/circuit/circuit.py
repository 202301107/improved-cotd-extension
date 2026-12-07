"""The unified in-memory circuit model shared by every phase.

One :class:`Circuit` node is one *line* of the netlist: either a primary input
or the output of a gate.  Fanout branches are deliberately **not** separate
nodes — they are addressed as ``(gate, input_pin)`` pairs instead, which keeps
simulation cheap while still letting the fault model reach every branch.  See
DECISIONS.md **VD-3**.

Everything is stored in flat NumPy arrays plus CSR-style adjacency, because
PODEM walks this structure millions of times.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .logic import GOOD_L, GateType, ZERO, ONE, X, eval_gate


class CircuitError(ValueError):
    """Raised for a structurally invalid netlist (undriven line, cycle, ...)."""


@dataclass
class Circuit:
    """A levelised, combinational, gate-level circuit.

    Attributes
    ----------
    name
        Circuit name, e.g. ``"c432"``.
    node_names
        ``node_names[i]`` is the netlist name of node ``i``.
    gate_type
        ``int8`` array of :class:`~smartatpg.circuit.logic.GateType` values.
    fanin, fanout
        Per-node tuples of node ids.  ``fanin[i]`` is ordered by input pin, so
        ``fanin[i][k]`` drives pin ``k`` of node ``i``.
    pis, pos
        Node ids of primary inputs and primary outputs, in declaration order.
        For a full-scan ISCAS'89 circuit these include the pseudo-PIs/POs.
    level
        Logical level: 0 for a PI, ``1 + max(level of fanin)`` otherwise.
    topo_order
        Node ids sorted by level — a valid topological order for evaluation.
    """

    name: str
    node_names: list[str]
    gate_type: np.ndarray
    fanin: list[tuple[int, ...]]
    fanout: list[tuple[int, ...]]
    pis: list[int]
    pos: list[int]
    name_to_id: dict[str, int] = field(default_factory=dict)
    #: Lines that became pseudo-PIs / pseudo-POs through the full-scan
    #: transform.  Empty for ISCAS'85 and for the pre-flattened ISCAS'89
    #: .bench files this repo ships (DECISIONS.md VD-1).
    scan_pis: list[int] = field(default_factory=list)
    scan_pos: list[int] = field(default_factory=list)

    # Derived, filled in by finalize()
    level: np.ndarray = field(default=None, repr=False)
    topo_order: np.ndarray = field(default=None, repr=False)
    is_pi: np.ndarray = field(default=None, repr=False)
    is_po: np.ndarray = field(default=None, repr=False)
    fanout_count: np.ndarray = field(default=None, repr=False)
    fanin_count: np.ndarray = field(default=None, repr=False)
    #: Input pin index of node ``v`` on each of its fanout successors, so that
    #: ``pin_of_fanout[v][k]`` is the pin of ``fanout[v][k]`` that ``v`` drives.
    pin_of_fanout: list[tuple[int, ...]] = field(default=None, repr=False)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    @property
    def n_nodes(self) -> int:
        return len(self.node_names)

    @property
    def max_fanin(self) -> int:
        """Largest fan-in over the whole circuit under test.

        This sets the length of the RL action space and of the mask vector in
        the paper's state representation (paper §3.2.2, "State design").
        """
        return int(self.fanin_count.max()) if self.n_nodes else 0

    def finalize(self) -> "Circuit":
        """Validate the netlist and compute all derived structure."""
        n = self.n_nodes
        if not self.name_to_id:
            self.name_to_id = {nm: i for i, nm in enumerate(self.node_names)}

        self.is_pi = np.zeros(n, dtype=bool)
        self.is_pi[self.pis] = True
        self.is_po = np.zeros(n, dtype=bool)
        self.is_po[self.pos] = True

        self.fanin_count = np.array([len(f) for f in self.fanin], dtype=np.int32)
        # Also (re)builds fanout and fanout_count, so it has to run before
        # levelization consumes them.
        self._build_pin_index()

        for i in range(n):
            gt = GateType(self.gate_type[i])
            if gt is GateType.INPUT:
                if self.fanin[i]:
                    raise CircuitError(f"primary input {self.node_names[i]!r} has fan-in")
            elif not self.fanin[i]:
                raise CircuitError(f"gate {self.node_names[i]!r} has no fan-in")
            elif gt in (GateType.NOT, GateType.BUF) and len(self.fanin[i]) != 1:
                raise CircuitError(
                    f"{gt.name} {self.node_names[i]!r} has {len(self.fanin[i])} inputs")

        self._levelize()
        return self

    def _levelize(self) -> None:
        """Assign logical levels by Kahn's algorithm; also detects cycles."""
        n = self.n_nodes
        level = np.full(n, -1, dtype=np.int32)
        remaining = self.fanin_count.copy()
        ready = [i for i in range(n) if remaining[i] == 0]
        for i in ready:
            level[i] = 0

        order: list[int] = []
        head = 0
        while head < len(ready):
            v = ready[head]
            head += 1
            order.append(v)
            for w in self.fanout[v]:
                if level[v] + 1 > level[w]:
                    level[w] = level[v] + 1
                remaining[w] -= 1
                if remaining[w] == 0:
                    ready.append(w)

        if len(order) != n:
            stuck = [self.node_names[i] for i in range(n) if level[i] < 0][:5]
            raise CircuitError(
                f"{self.name}: combinational cycle or undriven line near {stuck}")

        self.level = level
        # Sort by level (stable) so evaluation in this order always sees
        # already-evaluated fan-ins.
        self.topo_order = np.array(sorted(range(n), key=lambda i: level[i]),
                                   dtype=np.int32)

    def _build_pin_index(self) -> None:
        """Rebuild fanout and the matching pin index directly from fan-in.

        Deriving both from the same pass is what keeps them consistent when one
        line drives *two different pins of the same gate* — e.g. ``AND(a, a)``,
        which c1908 really contains. Looking the pin up with ``fanin[w].index(v)``
        would return 0 for both entries and silently lose one branch.
        """
        fanout: list[list[int]] = [[] for _ in range(self.n_nodes)]
        pins: list[list[int]] = [[] for _ in range(self.n_nodes)]
        for node in range(self.n_nodes):
            for pin, src in enumerate(self.fanin[node]):
                fanout[src].append(node)
                pins[src].append(pin)
        self.fanout = [tuple(f) for f in fanout]
        self.pin_of_fanout = [tuple(p) for p in pins]
        self.fanout_count = np.array([len(f) for f in self.fanout], dtype=np.int32)

    # ------------------------------------------------------------------
    # Derived-value cache
    # ------------------------------------------------------------------
    def cached(self, key: str, factory):
        """Memoise a derived value *on this circuit*, computing it once.

        SCOAP, node features, the netlist graph and the distance tables are all
        pure functions of the circuit, so they are computed once and reused by
        every fault, strategy and RL rollout.

        The cache lives on the circuit rather than in a module-level dict keyed
        by ``id(circuit)``.  That earlier design was silently wrong: CPython
        reuses the address of a freed object, so a short-lived circuit could
        collide with a dead one's entry and receive **another circuit's** SCOAP.
        Measured before the fix: 384 of 400 short-lived circuits took a stale
        hit.  Keying on the object itself makes the lifetime correct by
        construction and removes the leak (DECISIONS.md **TD-28**).
        """
        store = self.__dict__.setdefault("_derived", {})
        if key not in store:
            store[key] = factory()
        return store[key]

    def invalidate_cache(self) -> None:
        """Drop every derived value.  Only needed if structure is mutated."""
        self.__dict__.pop("_derived", None)

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def id(self, name: str) -> int:
        try:
            return self.name_to_id[name]
        except KeyError:
            raise KeyError(f"{self.name}: no line named {name!r}") from None

    def type_of(self, node: int) -> GateType:
        return GateType(self.gate_type[node])

    def is_fanout_stem(self, node: int) -> bool:
        """A line that drives two or more gates; its branches are checkpoints."""
        return bool(self.fanout_count[node] > 1)

    def gate_counts(self) -> dict[str, int]:
        """Histogram of gate types, keyed by name, excluding primary inputs."""
        counts: dict[str, int] = {}
        for gt in GateType:
            if gt is GateType.INPUT:
                continue
            k = int((self.gate_type == int(gt)).sum())
            if k:
                counts[gt.name] = k
        return counts

    @property
    def n_gates(self) -> int:
        return int((self.gate_type != int(GateType.INPUT)).sum())

    def summary(self) -> str:
        types = ", ".join(f"{k}={v}" for k, v in sorted(self.gate_counts().items()))
        return (f"{self.name}: {self.n_nodes} lines, {self.n_gates} gates, "
                f"{len(self.pis)} PI, {len(self.pos)} PO, "
                f"depth {int(self.level.max())}, max fan-in {self.max_fanin} "
                f"[{types}]")

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------
    def new_state(self) -> np.ndarray:
        """A fresh all-X value array, one entry per line."""
        return np.full(self.n_nodes, X, dtype=np.int8)

    def simulate(self, pi_values, state: np.ndarray | None = None) -> np.ndarray:
        """Evaluate the whole circuit from a primary-input assignment.

        ``pi_values`` may be a mapping ``{pi name or id: value}`` or a sequence
        parallel to :attr:`pis`.  Unspecified inputs stay ``X``.
        """
        state = self.new_state() if state is None else state
        if isinstance(pi_values, dict):
            for key, value in pi_values.items():
                state[self.id(key) if isinstance(key, str) else key] = value
        else:
            if len(pi_values) != len(self.pis):
                raise ValueError(
                    f"expected {len(self.pis)} PI values, got {len(pi_values)}")
            for pi, value in zip(self.pis, pi_values):
                state[pi] = value

        for node in self.topo_order:
            if self.gate_type[node] == int(GateType.INPUT):
                continue
            state[node] = eval_gate(self.gate_type[node],
                                    [state[i] for i in self.fanin[node]])
        return state

    def output_values(self, state: np.ndarray) -> dict[str, int]:
        return {self.node_names[o]: int(state[o]) for o in self.pos}

    def pi_pattern(self, state: np.ndarray, unknown: str = "X") -> str:
        """The test vector as a string over ``{0, 1, X}``, in PI order.

        ``D``/``D'`` on a primary input are projected to their good-machine
        value, which is what a tester would actually apply.
        """
        symbols = {ZERO: "0", ONE: "1"}
        return "".join(symbols.get(GOOD_L[int(state[p])], unknown) for p in self.pis)
