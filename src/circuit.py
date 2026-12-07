"""Gate-level circuit model shared by every phase.

Terminology follows the papers (Salmani 2017/2022).  A *net* is a wire driven by
exactly one source (a primary input, a constant, or a cell output).  A *pin* is
one input connection of one cell.  A *signal*, the unit that COTD clusters, is
either a net (the "stem") or a cell input pin (a "fanout branch"); this matches
the per-pin CC0/CC1/CO report that TetraMAX produces and reproduces the
``# Signals`` column of Table 1 of the paper (see DECISIONS.md).
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

# --- combinational cell library -------------------------------------------
# Port order is canonical; the truth function takes the inputs in that order.
# Semantics are taken verbatim from Yosys' simcells.v so that a netlist written
# by our synthesis script means exactly what Yosys says it means.
COMB_CELLS = {
    "BUF":    (("A",),                lambda a: a),
    "NOT":    (("A",),                lambda a: 1 - a),
    "AND":    (("A", "B"),            lambda a, b: a & b),
    "NAND":   (("A", "B"),            lambda a, b: 1 - (a & b)),
    "OR":     (("A", "B"),            lambda a, b: a | b),
    "NOR":    (("A", "B"),            lambda a, b: 1 - (a | b)),
    "XOR":    (("A", "B"),            lambda a, b: a ^ b),
    "XNOR":   (("A", "B"),            lambda a, b: 1 - (a ^ b)),
    "ANDNOT": (("A", "B"),            lambda a, b: a & (1 - b)),
    "ORNOT":  (("A", "B"),            lambda a, b: a | (1 - b)),
    "MUX":    (("A", "B", "S"),       lambda a, b, s: b if s else a),
    "NMUX":   (("A", "B", "S"),       lambda a, b, s: 1 - (b if s else a)),
    "AOI3":   (("A", "B", "C"),       lambda a, b, c: 1 - ((a & b) | c)),
    "OAI3":   (("A", "B", "C"),       lambda a, b, c: 1 - ((a | b) & c)),
    "AOI4":   (("A", "B", "C", "D"),  lambda a, b, c, d: 1 - ((a & b) | (c & d))),
    "OAI4":   (("A", "B", "C", "D"),  lambda a, b, c, d: 1 - ((a | b) & (c | d))),
}

# Sequential cells, given as their port order; Q is always the output.
#   C = rising-edge clock
#   R = active-high *asynchronous* reset (DFFR0/DFFER0) or set (DFFR1/DFFER1)
#   E = active-high enable; the flop holds its value when E is low
#   D = data
# The enable variants only appear when synthesis is run with --dffe; without it
# an enabled register is expressed as an explicit recirculation mux instead
# (see DECISIONS.md V20).
SEQ_CELLS = {
    "DFF":    ("C", "D"),
    "DFFR0":  ("C", "R", "D"),
    "DFFR1":  ("C", "R", "D"),
    "DFFE":   ("C", "E", "D"),
    "DFFER0": ("C", "R", "E", "D"),
    "DFFER1": ("C", "R", "E", "D"),
}

# Which sequential cells carry an asynchronous reset/set, and to what value.
SEQ_RESET_VALUE = {"DFFR0": 0, "DFFR1": 1, "DFFER0": 0, "DFFER1": 1}

# Yosys internal cell name -> our type name.
YOSYS_MAP = {
    "$_BUF_": "BUF", "$_NOT_": "NOT", "$_AND_": "AND", "$_NAND_": "NAND",
    "$_OR_": "OR", "$_NOR_": "NOR", "$_XOR_": "XOR", "$_XNOR_": "XNOR",
    "$_ANDNOT_": "ANDNOT", "$_ORNOT_": "ORNOT", "$_MUX_": "MUX",
    "$_NMUX_": "NMUX", "$_AOI3_": "AOI3", "$_OAI3_": "OAI3",
    "$_AOI4_": "AOI4", "$_OAI4_": "OAI4",
    "$_DFF_P_": "DFF", "$_DFF_PP0_": "DFFR0", "$_DFF_PP1_": "DFFR1",
    "$_DFFE_PP_": "DFFE",
    "$_DFFE_PP0P_": "DFFER0", "$_DFFE_PP1P_": "DFFER1",
}

CONST0, CONST1 = "1'b0", "1'b1"


def seq_port(gtype: str, name: str):
    """Index of a sequential cell's port, or None if it has no such port."""
    ports = SEQ_CELLS[gtype]
    return ports.index(name) if name in ports else None


def is_seq(gtype: str) -> bool:
    return gtype in SEQ_CELLS


def truth_table(gtype: str):
    """All (input-tuple, output) pairs of a combinational cell."""
    ports, fn = COMB_CELLS[gtype]
    return [(c, int(fn(*c))) for c in itertools.product((0, 1), repeat=len(ports))]


@dataclass
class Gate:
    type: str
    name: str
    ins: list          # net ids, in canonical port order
    out: int           # net id
    ht: bool = False   # True for cells belonging to an inserted hardware Trojan

    @property
    def data_ins(self):
        """Input net ids excluding control pins (the D input, for flops)."""
        if self.type in SEQ_CELLS:
            return [self.ins[seq_port(self.type, "D")]]
        return self.ins

    def seq_net(self, port: str):
        """Net on a named sequential port (``C``/``R``/``E``/``D``), or None."""
        i = seq_port(self.type, port)
        return None if i is None else self.ins[i]


@dataclass
class Circuit:
    name: str = ""
    nets: list = field(default_factory=list)          # net id -> name
    net_id: dict = field(default_factory=dict)        # name -> net id
    gates: list = field(default_factory=list)         # list[Gate]
    pis: list = field(default_factory=list)           # net ids (real inputs)
    pos: list = field(default_factory=list)           # net ids (real outputs)
    clocks: list = field(default_factory=list)        # net ids treated as clocks
    driver: dict = field(default_factory=dict)        # net id -> gate index
    _fanout: dict = field(default_factory=dict)       # net id -> [(gidx, pin)]

    # -- construction ------------------------------------------------------
    def add_net(self, name: str) -> int:
        i = self.net_id.get(name)
        if i is None:
            i = len(self.nets)
            self.net_id[name] = i
            self.nets.append(name)
        return i

    def add_gate(self, gtype: str, name: str, ins: list, out: int, ht: bool = False) -> int:
        g = Gate(gtype, name, list(ins), out, ht)
        idx = len(self.gates)
        self.gates.append(g)
        self.driver[out] = idx
        return idx

    def index(self):
        """(Re)build the fanout index.  Call after any structural change."""
        self._fanout = {}
        self.driver = {}
        for gi, g in enumerate(self.gates):
            self.driver[g.out] = gi
            for pin, n in enumerate(g.ins):
                self._fanout.setdefault(n, []).append((gi, pin))
        return self

    def fanout(self, net: int):
        return self._fanout.get(net, ())

    # -- queries -----------------------------------------------------------
    @property
    def const0(self):
        return self.net_id.get(CONST0)

    @property
    def const1(self):
        return self.net_id.get(CONST1)

    @property
    def dffs(self):
        return [i for i, g in enumerate(self.gates) if is_seq(g.type)]

    @property
    def comb_gates(self):
        return [i for i, g in enumerate(self.gates) if not is_seq(g.type)]

    def active_nets(self):
        """Nets that actually exist in the mapped netlist.

        Declared-but-dangling wires and the two constant nets (when nothing uses
        them) are excluded so that signal counts are comparable with the paper.
        """
        act = set(self.pis) | set(self.clocks)
        act.update(g.out for g in self.gates)
        act.update(self._fanout)
        return sorted(act)

    def signals(self):
        """Canonical signal list: every net stem, then every cell input pin.

        Returned as a list of keys -- ``("net", net_id)`` or ``("pin", gate,
        pin)`` -- in a stable order.  This is the population COTD clusters.
        """
        sigs = [("net", n) for n in self.active_nets()]
        sigs += [("pin", gi, p) for gi, g in enumerate(self.gates)
                 for p in range(len(g.ins))]
        return sigs

    def n_signals(self) -> int:
        """Signal count as the paper reports it: every net plus every cell pin."""
        return len(self.active_nets()) + sum(len(g.ins) for g in self.gates)

    def stats(self) -> dict:
        return dict(name=self.name, gates=len(self.gates), nets=len(self.nets),
                    signals=self.n_signals(), inputs=len(self.pis),
                    outputs=len(self.pos), dffs=len(self.dffs),
                    comb=len(self.comb_gates))

    def comb_order(self, stop_at_dff=True):
        """Topological order of combinational cells.

        Flip-flop outputs are treated as sources, so the order always exists for
        the combinational view of a synchronous circuit.
        """
        ready, order = [], []
        indeg = {}
        known = set(self.pis) | set(self.clocks)
        for n in (self.const0, self.const1):
            if n is not None:
                known.add(n)
        for gi, g in enumerate(self.gates):
            if is_seq(g.type):
                known.add(g.out)
        for gi, g in enumerate(self.gates):
            if is_seq(g.type):
                continue
            d = sum(1 for n in g.ins if n not in known and self.driver.get(n) is not None
                    and not is_seq(self.gates[self.driver[n]].type))
            indeg[gi] = d
            if d == 0:
                ready.append(gi)
        while ready:
            gi = ready.pop()
            order.append(gi)
            for si, _ in self.fanout(self.gates[gi].out):
                if si in indeg:
                    indeg[si] -= 1
                    if indeg[si] == 0:
                        ready.append(si)
        if len(order) != len(indeg):
            raise ValueError("combinational cycle in %s (%d of %d ordered)"
                             % (self.name, len(order), len(indeg)))
        return order
