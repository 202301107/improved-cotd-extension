"""Straightforward single-pattern simulator.

Deliberately simple and slow; it exists so the fast bit-parallel simulator can
be checked against something obviously correct, and so the justification engine
can validate cubes with three-valued evaluation.
"""
from __future__ import annotations

from ..circuit import COMB_CELLS, SEQ_RESET_VALUE, Circuit

X = None  # unknown, for three-valued evaluation


def eval_gate(gtype: str, vals):
    """Two-valued evaluation of one combinational cell."""
    return int(COMB_CELLS[gtype][1](*vals))


def eval_gate3(gtype: str, vals):
    """Three-valued evaluation: returns 0, 1, or X.

    Computed by cofactoring on the unknown inputs -- exact, and cheap because no
    cell in the library has more than four inputs.
    """
    unk = [i for i, v in enumerate(vals) if v is X]
    if not unk:
        return eval_gate(gtype, vals)
    seen = set()
    for mask in range(1 << len(unk)):
        v = list(vals)
        for k, i in enumerate(unk):
            v[i] = (mask >> k) & 1
        seen.add(eval_gate(gtype, v))
        if len(seen) > 1:
            return X
    return seen.pop()


class RefSim:
    """Reference simulator over a Circuit, one pattern at a time."""

    def __init__(self, circuit: Circuit, hold=None):
        self.c = circuit
        self.order = circuit.comb_order()
        self.hold = dict(hold or {})
        self.state = {}     # flop gate index -> current Q value
        self.reset_state()

    def reset_state(self):
        self.state = {gi: 0 for gi in self.c.dffs}

    def _seed(self, pi_values):
        c = self.c
        v = {}
        if c.const0 is not None:
            v[c.const0] = 0
        if c.const1 is not None:
            v[c.const1] = 1
        for n in c.clocks:
            v[n] = 0
        for n, x in pi_values.items():
            v[n] = x
        for n, x in self.hold.items():
            v[n] = x
        for gi in c.dffs:
            v[c.gates[gi].out] = self.state[gi]
        return v

    def eval_comb(self, pi_values):
        """Evaluate the combinational logic for one input pattern."""
        c, v = self.c, self._seed(pi_values)
        for gi in self.order:
            g = c.gates[gi]
            v[g.out] = eval_gate(g.type, [v[n] for n in g.ins])
        return v

    def step(self, pi_values):
        """One clock cycle: evaluate, then latch the flop inputs."""
        v = self.eval_comb(pi_values)
        nxt = {}
        for gi in self.c.dffs:
            g = self.c.gates[gi]
            d = v[g.data_ins[0]]
            en = g.seq_net("E")
            if en is not None and not v[en]:
                d = self.state[gi]              # disabled: hold
            rn = g.seq_net("R")
            if rn is not None and v[rn]:
                d = SEQ_RESET_VALUE[g.type]     # async reset/set wins
            nxt[gi] = d
        self.state = nxt
        return v

    def eval_comb3(self, values):
        """Three-valued evaluation from a partial assignment (a cube).

        ``values`` maps net id -> 0/1; every other net starts as X except the
        constants.  Flop outputs are treated as free (X) unless assigned, which
        is the right model for a scan design.
        """
        c = self.c
        v = dict.fromkeys(range(len(c.nets)), X)
        if c.const0 is not None:
            v[c.const0] = 0
        if c.const1 is not None:
            v[c.const1] = 1
        for n in c.clocks:
            v[n] = 0
        v.update(self.hold)
        v.update(values)
        for gi in self.order:
            g = c.gates[gi]
            if v[g.out] is not X and g.out in values:
                continue
            v[g.out] = eval_gate3(g.type, [v[n] for n in g.ins])
        return v
