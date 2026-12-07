"""Per-cell SCOAP rule tables, derived from each cell's truth table.

The mapped netlists contain complex cells (AOI/OAI/MUX/ANDNOT/...) that have no
textbook SCOAP rule.  Rather than decompose them -- which would inflate the gate
count away from Table 1 of the paper -- the rules are generated from the truth
table.  This is the standard generalisation of SCOAP and it reproduces the
textbook AND/OR/NAND/NOR/XOR/XNOR/NOT/MUX rules *exactly* (asserted in the
Phase 2 tests).

The generalisation must be stated over **cubes**, not over full input
assignments, or it charges for don't-care inputs and inflates every value.  The
criterion in both directions is the D-algebra one: an input left unspecified is
X, and the rule is valid only if the result is independent of it.

For a cell with output function ``f`` over inputs ``x_0..x_{k-1}``:

* ``CTRL[type][v]`` -- the minimal cubes ``c`` for which ``f`` is constantly
  ``v`` over every completion of ``c``.  Then
  ``CCv(Y) = 1 + min over CTRL[type][v] of sum over (j, val) in c of CCval(x_j)``.
  For a NAND this yields ``CC1 = 1 + min(CC0(A), CC0(B))`` and
  ``CC0 = 1 + CC1(A) + CC1(B)``, the textbook rule.

* ``SENS[type][i]`` -- the minimal cubes over the *other* inputs under which the
  cell propagates a D on ``x_i``: ``f(x_i = 0, .)`` is constant, ``f(x_i = 1, .)``
  is constant, and the two constants differ.  Then
  ``CO(x_i) = CO(Y) + 1 + min over SENS[type][i] of sum over (j, val) of CCval(x_j)``.
  For an AND this yields ``CO(A) = CO(Y) + CC1(B) + 1``; for an XOR,
  ``CO(A) = CO(Y) + min(CC0(B), CC1(B)) + 1`` -- the other input must be
  *specified*, since an XOR with an X on one input outputs X, not D.

Cubes are pruned to the minimal (prime) ones: costs are non-negative, so a cube
with a subset of another's literals is never worse.
"""
from __future__ import annotations

import itertools

from ..circuit import COMB_CELLS

CTRL, SENS, ARITY = {}, {}, {}


def _completions(cube, k):
    free = [j for j in range(k) if j not in dict(cube)]
    fixed = dict(cube)
    for vals in itertools.product((0, 1), repeat=len(free)):
        a = [0] * k
        for j, v in fixed.items():
            a[j] = v
        for j, v in zip(free, vals):
            a[j] = v
        yield a


def _cubes(k):
    """Every cube over k inputs, as a tuple of (index, value) pairs."""
    for spec in itertools.product((0, 1, None), repeat=k):
        yield tuple((j, v) for j, v in enumerate(spec) if v is not None)


def _minimal(cubes):
    """Drop any cube that strictly contains another valid one."""
    sets = [frozenset(c) for c in cubes]
    out = []
    for c, s in zip(cubes, sets):
        if not any(o < s for o in sets):
            out.append(c)
    return out


def _build():
    for t, (ports, fn) in COMB_CELLS.items():
        k = len(ports)
        ARITY[t] = k
        forces = {0: [], 1: []}
        for cube in _cubes(k):
            vals = {fn(*a) for a in _completions(cube, k)}
            if len(vals) == 1:
                forces[vals.pop()].append(cube)
        CTRL[t] = {v: _minimal(cs) for v, cs in forces.items()}

        sens = []
        for i in range(k):
            good = []
            for cube in _cubes(k - 1):
                # re-index the cube from "other inputs" back to real positions
                real = tuple((j if j < i else j + 1, v) for j, v in cube)
                lo = {fn(*a) for a in _completions(real + ((i, 0),), k)}
                hi = {fn(*a) for a in _completions(real + ((i, 1),), k)}
                if len(lo) == 1 and len(hi) == 1 and lo != hi:
                    good.append(real)
            sens.append(_minimal(good))
        SENS[t] = sens


_build()
