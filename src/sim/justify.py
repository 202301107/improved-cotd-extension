"""Signal justification -- our replacement for Synopsys TetraMAX.

Everything here produces **cubes**: partial assignments over the justification
sources (primary inputs and scan flip-flop outputs) that *force* a target signal
to a target value, with irrelevant sources left unspecified.  That is what makes
``#N1 = 1`` possible for an AND cone, and the imbalance between the number of
0-cubes and 1-cubes is the whole basis of GNJ (DECISIONS.md V6).

Three entry points:

* :meth:`Justifier.cube` -- one cube by randomised backward implication.  Fast,
  and the natural model of what an ATPG tool does, but *incomplete*: it can miss
  a cone whose satisfying assignments need coordinated choices.
* :meth:`Justifier.sat_cubes` -- complete enumeration of distinct minimal cubes,
  via SAT with model-guided lifting and blocking clauses.  Deterministic, and
  the engine :class:`CubeCounter` uses, because a count of 1 must mean "there
  really is only one way" and not "the random search gave up" (DECISIONS.md T13).
* :class:`SatOracle` -- the yes/no decision procedure used for the HT validity
  check, where an incomplete answer is not good enough (DECISIONS.md V7).
"""
from __future__ import annotations

import random

from ..circuit import Circuit, is_seq
from ..scoap.tables import CTRL


def justification_sources(circuit: Circuit):
    """Nets an ATPG tool may drive directly in scan-test mode.

    Primary inputs, clocks, constants and **every** flip-flop output.  Treating
    all flops (not just the scanned ones) as loadable is the full-scan ATPG
    model; for partial scan it is optimistic, and the FS/PS distinction is
    instead carried by SCOAP, which is scan-aware.  See DECISIONS.md V15.
    """
    src = set(circuit.pis) | set(circuit.clocks)
    for n in (circuit.const0, circuit.const1):
        if n is not None:
            src.add(n)
    for gi in circuit.dffs:
        src.add(circuit.gates[gi].out)
    return src


class Justifier:
    """Cube justification over a circuit.

    Two independent paths.  :meth:`cube` / :meth:`try_cube` / :meth:`unique_cubes`
    are the *randomised* path -- fast, and the natural model of what an ATPG tool
    does, but incomplete.  **They are not on the counting path**: everything GNJ
    and the HT platform count goes through :meth:`sat_cubes`, which is complete
    and deterministic (DECISIONS.md T13).  The randomised path is retained
    because it is the conceptual TetraMAX analogue and is exercised by the
    Phase 3 soundness tests.
    """

    def __init__(self, circuit: Circuit, sources=None, seed: int = 0,
                 max_tries_per_cube: int = 8):
        self.c = circuit
        self.sources = set(sources) if sources is not None \
            else justification_sources(circuit)
        self.rng = random.Random(seed)
        self.max_tries = max_tries_per_cube

    # -- one cube ----------------------------------------------------------
    def cube(self, net: int, value: int):
        """One cube forcing ``net = value``, or None if this attempt conflicts.

        The cube is built by backward implication: at each gate one of the
        minimal cubes that force the required output value is chosen at random,
        which is what makes repeated calls explore different justifications.
        A consistent requirement map is by construction a sound cube, so no
        separate verification pass is needed (checked in the Phase 3 tests).
        """
        c, rng, src = self.c, self.rng, self.sources
        req = {}
        stack = [(net, value)]
        while stack:
            n, v = stack.pop()
            old = req.get(n)
            if old is not None:
                if old != v:
                    return None
                continue
            req[n] = v
            if n in src:
                continue
            gi = c.driver.get(n)
            if gi is None:
                continue                      # undriven net: treat as a source
            g = c.gates[gi]
            if is_seq(g.type):
                continue                      # flop output: a source
            cubes = CTRL[g.type][v]
            ch = cubes[rng.randrange(len(cubes))]
            for j, val in ch:
                stack.append((g.ins[j], val))
        return {n: v for n, v in req.items() if n in src}

    def try_cube(self, net: int, value: int):
        """Retry :meth:`cube` a few times before giving up on this attempt."""
        for _ in range(self.max_tries):
            r = self.cube(net, value)
            if r is not None:
                return r
        return None

    # -- unique cubes ------------------------------------------------------
    def unique_cubes(self, net: int, value: int, attempts: int):
        """Distinct cubes found in ``attempts`` justification attempts."""
        seen = set()
        for _ in range(attempts):
            r = self.try_cube(net, value)
            if r is not None:
                seen.add(frozenset(r.items()))
        return seen

    # -- complete enumeration ----------------------------------------------
    def _lift(self, vals: dict, net: int, value: int):
        """Lift a full satisfying assignment to a minimal justification cube.

        Walks back from the target exactly as :meth:`cube` does, but instead of
        choosing among the forcing cubes at random it takes the smallest one the
        model already satisfies.  Since ``CTRL[type][v]`` covers every input
        combination producing ``v``, such a cube always exists.  One pass over
        the cone, rather than one re-simulation per dropped literal.
        """
        c, src = self.c, self.sources
        req, stack = {}, [(net, value)]
        while stack:
            n, v = stack.pop()
            if n in req:
                continue
            req[n] = v
            if n in src:
                continue
            gi = c.driver.get(n)
            if gi is None or is_seq(c.gates[gi].type):
                continue
            g = c.gates[gi]
            best = None
            for cb in CTRL[g.type][v]:
                if all(vals.get(g.ins[j]) == val for j, val in cb):
                    if best is None or len(cb) < len(best):
                        best = cb
            if best is None:
                return None
            for j, val in best:
                stack.append((g.ins[j], val))
        return {n: v for n, v in req.items() if n in src}

    def sat_cubes(self, net: int, value: int, limit: int = 1,
                  conflict_budget: int = None):
        """Up to ``limit`` distinct minimal cubes, enumerated with SAT.

        Complete where the randomised search is not: each model is lifted to a
        cube and then blocked, so the enumeration terminates exactly when the
        cone has no further distinct justification -- which is what makes a
        count of 1 mean "there really is only one way", the signature GNJ keys
        on.  Deterministic, hence reproducible.

        ``conflict_budget`` makes the enumeration **bounded** instead: each solve
        may spend at most that many conflicts, and enumeration stops as soon as
        one gives up.  This models a production ATPG tool, which abandons a hard
        justification rather than proving it exhausted -- the hypothesis being
        that the paper's ``#N1 = 1`` reports a bounded search giving up, not a
        genuinely single-cube space (DECISIONS.md V21, T16).  ``None`` (the
        default) keeps the complete behaviour.
        """
        from pysat.solvers import Minisat22
        var, clauses = SatOracle(self.c, self.sources)._encode(net)
        rev = {v: k for k, v in var.items()}
        out = []
        with Minisat22(bootstrap_with=clauses) as s:
            assume = [var[net] if value else -var[net]]
            while len(out) < limit:
                if conflict_budget is None:
                    sat = s.solve(assumptions=assume)
                else:
                    s.conf_budget(conflict_budget)
                    # None = budget exhausted, i.e. the tool gave up
                    sat = s.solve_limited(assumptions=assume)
                if sat is not True:
                    break
                model = s.get_model()
                vals = {}
                for lit in model:
                    n = rev.get(abs(lit))
                    if n is not None:
                        vals[n] = 1 if lit > 0 else 0
                cube = self._lift(vals, net, value)
                if not cube:
                    break
                out.append(frozenset(cube.items()))
                s.add_clause([-var[n] if v else var[n] for n, v in cube.items()])
        return out


class CubeCounter:
    """``|P|`` for M-justification: how many *different* patterns M-justification finds.

    GNJ defines the justification effort as *finding M different input patterns*
    that set the signal to the target value ("if N is set to 3, N
    '1'-justification entails finding three different input patterns"), so

        |P| = min(M, number of distinct justification cubes that exist)

    A signal with a large justification space returns M at every effort; one
    with a single satisfying cube returns 1 however high M goes, which is
    exactly the ``RareSig = [1/N, 1/(N+G), ...]`` reference the algorithm
    compares against.

    Counting uses the **complete** SAT enumeration (`Justifier.sat_cubes`)
    rather than the randomised search: the randomised search is incomplete and
    systematically undercounts hard cones -- on one s38417 trigger cone it found
    0 cubes in 288 attempts where 48 distinct ones exist -- which would fabricate
    exactly the rarity signature GNJ is looking for (DECISIONS.md T13).

    Enumeration is deterministic and prefix-stable, so one growing cube list per
    (net, value) serves every effort level in every round: 48 enumerations
    instead of the 312 a literal reading of Algorithm 1 implies
    (DECISIONS.md T9).
    """

    def __init__(self, justifier: Justifier, conflict_budget: int = None):
        self.j = justifier
        self.conflict_budget = conflict_budget
        # Only the *count* is cached, never the cubes themselves.  Holding the
        # cube lists costs O(effort x cone width) per signal and ran the machine
        # out of memory during the Phase 11 high-effort ablation.
        self._count = {}      # (net, value) -> cubes found
        self._limit = {}      # ... and the limit that run was given
        self.n_enumerations = 0

    def counts(self, net: int, value: int, m: int) -> int:
        key = (int(net), int(value))
        count, limit = self._count.get(key), self._limit.get(key, 0)
        # Re-enumerate only if the cached run was cut off by its own limit; if it
        # returned fewer cubes than it was allowed, the space was exhausted and
        # the count is final for every larger effort.
        if count is None or (limit < m and count >= limit):
            count = self._count[key] = len(self.j.sat_cubes(
                net, value, limit=m, conflict_budget=self.conflict_budget))
            self._limit[key] = m
            self.n_enumerations += 1
        return min(m, count)

    def clear(self):
        self._count.clear()
        self._limit.clear()


class SatOracle:
    """Complete justification oracle: is ``net = value`` satisfiable?"""

    def __init__(self, circuit: Circuit, sources=None):
        self.c = circuit
        self.sources = set(sources) if sources is not None \
            else justification_sources(circuit)

    def _encode(self, net):
        """Tseitin-encode the fan-in cone(s) of ``net`` down to the sources.

        ``net`` may be a single net id or an iterable of them; the multi-net
        form encodes the union of cones and exists for
        :meth:`conjunction_model` (Integration Decision ID-9).  The single-net
        behaviour is unchanged.
        """
        from ..circuit import COMB_CELLS
        c = self.c
        var = {}
        clauses = []

        def lit(n):
            v = var.get(n)
            if v is None:
                v = var[n] = len(var) + 1
            return v

        seeds = [net] if isinstance(net, (int,)) else [int(n) for n in net]
        stack, done = list(seeds), set()
        while stack:
            n = stack.pop()
            if n in done:
                continue
            done.add(n)
            lit(n)
            if n in self.sources:
                continue
            gi = c.driver.get(n)
            if gi is None:
                continue
            g = c.gates[gi]
            if is_seq(g.type):
                continue
            for m in g.ins:
                if m not in done:
                    stack.append(m)
        # constants
        if c.const0 is not None and c.const0 in done:
            clauses.append([-lit(c.const0)])
        if c.const1 is not None and c.const1 in done:
            clauses.append([lit(c.const1)])
        for n in done:
            if n in self.sources:
                continue
            gi = c.driver.get(n)
            if gi is None:
                continue
            g = c.gates[gi]
            if is_seq(g.type):
                continue
            ports, fn = COMB_CELLS[g.type]
            k = len(ports)
            y = lit(n)
            for mask in range(1 << k):
                bits = [(mask >> j) & 1 for j in range(k)]
                # clause blocking this assignment unless y matches f(bits)
                cl = [(-lit(g.ins[j]) if bits[j] else lit(g.ins[j]))
                      for j in range(k)]
                cl.append(y if fn(*bits) else -y)
                clauses.append(cl)
        return var, clauses

    def justifiable(self, net: int, value: int) -> bool:
        from pysat.solvers import Minisat22
        var, clauses = self._encode(net)
        with Minisat22(bootstrap_with=clauses) as s:
            return s.solve(assumptions=[var[net] if value else -var[net]])

    def both_polarities(self, net: int) -> bool:
        """The paper's HT validity condition: the trigger reaches 0 and 1."""
        return self.justifiable(net, 0) and self.justifiable(net, 1)

    def conjunction_model(self, goals):
        """A source assignment satisfying every ``(net, value)`` goal, or None.

        One SAT call over the union of the goals' cones (ID-9).  On SAT the
        returned dict maps **source** net ids to 0/1 for every source the
        encoding touched; on UNSAT the conjunction is *proven* impossible --
        unlike a search-budget failure, this is a certificate.
        """
        from pysat.solvers import Minisat22
        var, clauses = self._encode([n for n, _ in goals])
        assumptions = [var[n] if v else -var[n] for n, v in goals]
        with Minisat22(bootstrap_with=clauses) as s:
            if not s.solve(assumptions=assumptions):
                return None
            model = set(s.get_model())
            return {n: int(var[n] in model)
                    for n in var if n in self.sources}
