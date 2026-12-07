"""Stage 3 -- the combined activation-and-propagation objective.

Stage 1 aims PODEM at **activation**: drive a suspicious signal to its rare
value.  Stage 2 (:mod:`.propagate`) aims at a downstream **stuck-at fault** as a
proxy for propagation.  Neither asks for both at once, and PLAN6 D2 showed that
this is not a cosmetic distinction: when the vectors that assemble a trigger and
the vectors that propagate its payload are *disjoint* sets, no amount of effort
in either stage can land in the intersection, and the flow reports a zero that
looks like impossibility but is really a consequence of how the objectives were
posed.

This module poses both at once, as a **miter**: two copies of the circuit
sharing their sources, differing only below a candidate victim net (whose value
is inverted in the faulty copy -- what a payload does when it fires), asserting

    target = rare value   AND   some observation point differs between copies

Two outcomes, both useful:

* **SAT** -- a model is a vector that assembles *and* exposes.  It is emitted as
  a source assignment for the caller to simulate.
* **UNSAT** -- a *certificate* that no single vector can do both for that
  (target, victim) pair under the given observation set.  That is strictly more
  informative than a search-budget failure.

**Label discipline.**  This module is part of the pipeline, so it may never read
ground truth (ID-5, ID-18, extended to stage 3 by ID-52).  Candidate victims come
from :func:`~.propagate.downstream_frontier` -- structure, not labels -- and the
observation set is passed in by the caller.  Nothing here knows which net is the
Trojan's.

**Nothing here is counted as a success.**  This module returns models; the
caller must re-simulate every one with an independent evaluator before counting
it.  A model the simulator does not confirm is ``SAT_model_not_confirmed``
(ID-43).  That separation is deliberate: the solver's answer and the
simulator's are produced by code that shares nothing.
"""
from __future__ import annotations

from ..circuit import COMB_CELLS, is_seq
from .propagate import downstream_frontier

#: Verdicts a (target, victim) pair can reach.
SAT = "SAT"
UNSAT = "UNSAT_certificate"
SKIPPED = "no_observation_point_downstream"


def _fanout_map(circuit):
    out = {}
    for gi, g in enumerate(circuit.gates):
        for m in g.ins:
            out.setdefault(m, []).append(gi)
    return out


def _reachable_from(circuit, start, fo):
    """Combinational transitive fan-out of ``start`` (flops terminate)."""
    seen, stack = set(), [start]
    while stack:
        n = stack.pop()
        for gi in fo.get(n, ()):
            g = circuit.gates[gi]
            if is_seq(g.type):
                continue
            if g.out not in seen:
                seen.add(g.out)
                stack.append(g.out)
    return seen


class Miter:
    """Good/faulty copies sharing sources, differing only below the victim."""

    def __init__(self, circuit, sources):
        self.c = circuit
        self.sources = set(sources)
        self.var = {}
        self.clauses = []
        self.diff = set()
        self.assumptions = []

    def _lit(self, key):
        v = self.var.get(key)
        if v is None:
            v = self.var[key] = len(self.var) + 1
        return v

    def _fanin_support(self, seeds):
        c, stack, done = self.c, list(seeds), set()
        while stack:
            n = stack.pop()
            if n in done:
                continue
            done.add(n)
            if n in self.sources:
                continue
            gi = c.driver.get(n)
            if gi is None:
                continue
            g = c.gates[gi]
            if is_seq(g.type):
                continue
            stack.extend(g.ins)
        return done

    def _emit(self, n, copy):
        c = self.c
        gi = c.driver.get(n)
        if gi is None:
            return
        g = c.gates[gi]
        if is_seq(g.type):
            return
        ports, fn = COMB_CELLS[g.type]
        k = len(ports)
        y = self._lit((n, copy))
        ins = [self._lit((m, copy if (copy == "g" or m in self.diff) else "g"))
               for m in g.ins]
        for mask in range(1 << k):
            bits = [(mask >> j) & 1 for j in range(k)]
            cl = [(-ins[j] if bits[j] else ins[j]) for j in range(k)]
            cl.append(y if fn(*bits) else -y)
            self.clauses.append(cl)

    def build(self, target, value, victim, obs):
        """``target = value`` AND ``obs`` differs when ``victim`` is inverted."""
        c = self.c
        support = self._fanin_support([target, obs])
        self.diff = (_reachable_from(c, victim, _fanout_map(c)) & support) | {victim}
        if obs not in self.diff:
            return False
        for n in support:
            self._emit(n, "g")
        for n in self.diff:
            if n != victim:
                self._emit(n, "f")
        vg, vf = self._lit((victim, "g")), self._lit((victim, "f"))
        self.clauses += [[vg, vf], [-vg, -vf]]          # victim inverted
        if c.const0 is not None and c.const0 in support:
            self.clauses.append([-self._lit((c.const0, "g"))])
        if c.const1 is not None and c.const1 in support:
            self.clauses.append([self._lit((c.const1, "g"))])
        og, of = self._lit((obs, "g")), self._lit((obs, "f"))
        self.clauses += [[og, of], [-og, -of]]          # obs differs
        t = self._lit((target, "g"))
        self.assumptions = [t if value else -t]
        return True

    def solve(self):
        """Source assignment satisfying the conjunction, or ``None``."""
        from pysat.solvers import Minisat22
        with Minisat22(bootstrap_with=self.clauses) as s:
            if not s.solve(assumptions=self.assumptions):
                return None
            model = set(s.get_model())
        return {n: (1 if v in model else 0)
                for (n, copy), v in self.var.items()
                if copy == "g" and n in self.sources}


def combined_objective(circuit, target, value, sources, observation,
                       max_depth: int = 3, max_victims: int = 8,
                       max_obs: int = 40):
    """Try to satisfy "target = value AND a payload effect is visible".

    ``observation`` is the set of observation-point net **names** for the arm
    being measured -- the caller supplies it, so the arm's policy lives with the
    caller and this module stays arm-agnostic.

    Returns ``(verdict, model, detail)``.  ``model`` is a source assignment on
    SAT and ``None`` otherwise.  **The caller must confirm any model by
    simulation before counting it** (ID-43).
    """
    victims = downstream_frontier(circuit, target, sources, max_depth=max_depth)
    if not victims:
        return SKIPPED, None, "no downstream frontier"
    fo = _fanout_map(circuit)
    tried = 0
    for victim in victims[:max_victims]:
        reach = _reachable_from(circuit, victim, fo) | {victim}
        cands = sorted((n for n in reach if circuit.nets[n] in observation),
                       key=lambda n: circuit.nets[n])
        for obs in cands[:max_obs]:
            m = Miter(circuit, sources)
            if not m.build(target, value, victim, obs):
                continue
            tried += 1
            model = m.solve()
            if model is not None:
                return SAT, model, "victim=%s obs=%s" % (circuit.nets[victim],
                                                         circuit.nets[obs])
    if tried == 0:
        return SKIPPED, None, "no observation point downstream of any victim"
    return UNSAT, None, "%d (victim, obs) pairs all UNSAT" % tried
