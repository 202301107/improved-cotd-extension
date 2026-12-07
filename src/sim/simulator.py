"""Bit-parallel random-pattern logic simulator.

This is our replacement for Synopsys VCS (DECISIONS.md T5).  Values are packed
64 patterns per ``uint64`` word and stored in an ``(n_nets, words)`` array, so a
single NumPy call evaluates one gate for ``64 * words`` independent pattern
streams at once.  Gates are further grouped by (topological level, cell type) so
that one NumPy call evaluates *every* gate of a type in a level.

Sequential circuits are stepped cycle by cycle with ``words * 64`` independent
random streams running side by side; a signal's transition probability is
measured as the fraction of consecutive-cycle observations in which it toggles.
"""
from __future__ import annotations

import numpy as np

from ..circuit import SEQ_RESET_VALUE, Circuit

ONES = np.uint64(0xFFFFFFFFFFFFFFFF)


def _not(a):
    return a ^ ONES


# Bit-parallel op per cell type.  Semantics mirror src/circuit.COMB_CELLS.
OPS = {
    "BUF":    lambda a: a,
    "NOT":    lambda a: _not(a),
    "AND":    lambda a, b: a & b,
    "NAND":   lambda a, b: _not(a & b),
    "OR":     lambda a, b: a | b,
    "NOR":    lambda a, b: _not(a | b),
    "XOR":    lambda a, b: a ^ b,
    "XNOR":   lambda a, b: _not(a ^ b),
    "ANDNOT": lambda a, b: a & _not(b),
    "ORNOT":  lambda a, b: a | _not(b),
    "MUX":    lambda a, b, s: (a & _not(s)) | (b & s),
    "NMUX":   lambda a, b, s: _not((a & _not(s)) | (b & s)),
    "AOI3":   lambda a, b, c: _not((a & b) | c),
    "OAI3":   lambda a, b, c: _not((a | b) & c),
    "AOI4":   lambda a, b, c, d: _not((a & b) | (c & d)),
    "OAI4":   lambda a, b, c, d: _not((a | b) & (c | d)),
}


def levelize(circuit: Circuit):
    """Topological level of every combinational gate.

    Primary inputs, clocks, constants and flip-flop outputs are level 0.
    """
    level = {}
    for gi in circuit.comb_order():
        g = circuit.gates[gi]
        level[gi] = 1 + max((level.get(circuit.driver.get(n, -1), 0)
                             for n in g.ins), default=0)
    return level


def _groups(circuit: Circuit):
    """Evaluation plan: list of (op, arity, out_idx, [in_idx per port])."""
    level = levelize(circuit)
    buckets = {}
    for gi, lv in level.items():
        buckets.setdefault((lv, circuit.gates[gi].type), []).append(gi)
    plan = []
    for (lv, t) in sorted(buckets):
        gis = buckets[(lv, t)]
        arity = len(circuit.gates[gis[0]].ins)
        outs = np.array([circuit.gates[gi].out for gi in gis], dtype=np.intp)
        ins = [np.array([circuit.gates[gi].ins[p] for gi in gis], dtype=np.intp)
               for p in range(arity)]
        plan.append((OPS[t], outs, ins))
    return plan


class BitParallelSim:
    """``words * 64`` independent pattern streams simulated in lock-step."""

    def __init__(self, circuit: Circuit, words: int = 64, seed: int = 0,
                 hold: dict = None, random_init: bool = True):
        self.c = circuit
        self.w = words
        self.rng = np.random.default_rng(seed)
        self.plan = _groups(circuit)
        self.hold = dict(hold or {})
        n = len(circuit.nets)
        self.V = np.zeros((n, words), dtype=np.uint64)
        self.pi_idx = np.array(sorted(circuit.pis), dtype=np.intp)
        self.dff = sorted(circuit.dffs)
        self.q_idx = np.array([circuit.gates[g].out for g in self.dff], dtype=np.intp)
        self.d_idx = np.array([circuit.gates[g].data_ins[0] for g in self.dff],
                              dtype=np.intp)
        # enable pins, and asynchronous reset/set groups
        self.en = [(i, circuit.gates[g].seq_net("E")) for i, g in enumerate(self.dff)
                   if circuit.gates[g].seq_net("E") is not None]
        self.r0 = [(i, circuit.gates[g].seq_net("R")) for i, g in enumerate(self.dff)
                   if SEQ_RESET_VALUE.get(circuit.gates[g].type) == 0]
        self.r1 = [(i, circuit.gates[g].seq_net("R")) for i, g in enumerate(self.dff)
                   if SEQ_RESET_VALUE.get(circuit.gates[g].type) == 1]
        self.random_init = random_init
        self.reset_state()

    # -- primitives --------------------------------------------------------
    def _rand_words(self, k):
        return self.rng.integers(0, 1 << 64, size=(k, self.w), dtype=np.uint64)

    def reset_state(self):
        """Initialise state.

        Flop outputs start from a random state by default: in a scan design any
        state is directly loadable, and starting every stream from all-zero
        instead leaves large parts of the FSM unreachable and reports thousands
        of spuriously "stuck" nets (DECISIONS.md V11).
        """
        self.V[:] = 0
        if self.c.const1 is not None:
            self.V[self.c.const1] = ONES
        if self.random_init and len(self.q_idx):
            # Only scannable flops get a random start: an HT's own flip-flops are
            # off the scan chain (DECISIONS.md V16), so they cannot be loaded and
            # power up cleared -- an HT counter starts at 0, not at a random
            # value that would fire the payload in 1 stream out of 8.
            free = np.array([i for i, g in enumerate(self.dff)
                             if not self.c.gates[g].ht], dtype=np.intp)
            if len(free):
                self.V[self.q_idx[free]] = self._rand_words(len(free))

    def _apply_constants(self):
        if self.c.const0 is not None:
            self.V[self.c.const0] = 0
        if self.c.const1 is not None:
            self.V[self.c.const1] = ONES
        for n in self.c.clocks:
            self.V[n] = 0
        for n, val in self.hold.items():
            self.V[n] = ONES if val else 0

    def eval_comb(self):
        V = self.V
        for op, outs, ins in self.plan:
            V[outs] = op(*[V[i] for i in ins])

    def randomize_inputs(self):
        if len(self.pi_idx):
            self.V[self.pi_idx] = self._rand_words(len(self.pi_idx))

    def latch(self):
        """Capture flop D values into Q (enable holds; async reset/set wins)."""
        if not self.dff:
            return
        nxt = self.V[self.d_idx].copy()
        for i, en in self.en:
            e = self.V[en]
            nxt[i] = (nxt[i] & e) | (self.V[self.q_idx[i]] & _not(e))
        for i, rn in self.r0:
            nxt[i] = nxt[i] & _not(self.V[rn])
        for i, rn in self.r1:
            nxt[i] = nxt[i] | self.V[rn]
        self.V[self.q_idx] = nxt

    def step(self):
        """One clock cycle of functional operation with fresh random inputs."""
        self.randomize_inputs()
        self._apply_constants()
        self.eval_comb()
        self.latch()

    # -- measurement -------------------------------------------------------
    def run(self, cycles: int, warmup: int = 16):
        """Run and measure per-net signal and transition probabilities.

        Returns ``(p1, ptrans)``: ``p1[n]`` is the fraction of observations in
        which net ``n`` was 1, and ``ptrans[n]`` the fraction of consecutive-cycle
        observations in which it toggled.
        """
        n = len(self.c.nets)
        ones = np.zeros(n, dtype=np.int64)
        tog = np.zeros(n, dtype=np.int64)
        for _ in range(warmup):
            self.step()
        prev = self.V.copy()
        for _ in range(cycles):
            self.step()
            ones += np.bitwise_count(self.V).sum(axis=1, dtype=np.int64)
            tog += np.bitwise_count(self.V ^ prev).sum(axis=1, dtype=np.int64)
            prev = self.V.copy()
        total = float(cycles * self.w * 64)
        return ones / total, tog / total

    @property
    def n_patterns_per_cycle(self):
        return self.w * 64


def transition_probabilities(circuit: Circuit, cycles: int = 256, words: int = 64,
                             seed: int = 0, hold: dict = None, warmup: int = 64,
                             random_init: bool = True):
    """Convenience wrapper: measure per-net p(1) and transition probability.

    Returns ``(p1, ptrans, n_patterns)``.  Defaults give 2**20 patterns, enough
    to resolve transition probabilities down to about 1e-6.
    """
    sim = BitParallelSim(circuit, words=words, seed=seed, hold=hold,
                         random_init=random_init)
    p1, ptrans = sim.run(cycles, warmup=warmup)
    return p1, ptrans, cycles * sim.n_patterns_per_cycle


def rare_value(p1: float) -> int:
    """The value a signal seldom takes -- what an HT trigger keys on."""
    return 1 if p1 <= 0.5 else 0


def switching_probability(p1):
    """Transition probability as the HT literature defines it: ``p0 * p1``.

    Salmani's HT-insertion work uses this product, not the measured toggle rate,
    and the two differ in a way that matters here: a net latched to a
    state-dependent constant toggles almost never yet has ``p1 ~ 0.5``, so a
    toggle-rate threshold would admit it to the trigger pool even though it is
    at its "rare" value half the time.  ``p0 * p1`` cannot be fooled that way and
    equals the rare-value probability to first order.  See DECISIONS.md V12.
    """
    return p1 * (1.0 - p1)
