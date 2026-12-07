"""PLAN19 -- the deployable pipeline's three front ends, as first-class,
reusable functions rather than one-off campaign scripts.

Each produces a candidate NET SET from a circuit alone -- fully label-free
(no ground truth, no Trojan annotation read anywhere in this module) --
feeding the SAME F2-ranked candidate-gate formation
(`src.localize.feature_boundary.localize_feature_boundary`) and the SAME
aligned combined objective (`src.rank.aligned.first_exposure_aligned`)
downstream, exactly as `scripts/plan16_ws3_bakeoff.py` and
`scripts/plan17_ws1_cop_aligned.py` already established campaign by
campaign. This module exists so the deployable CLI (`src.trojanatpg.scan`)
and the sealed evaluation (PLAN19 WS-3) share one implementation instead
of a script-local copy each.

* **gsim** -- MERO/TARMAC-style empirical rare-net front end: simulate
  N=2048 random patterns, threshold at theta=0.10 (`scripts/plan9_armg.py`'s
  own recipe, reproduced here for library use, unchanged).
* **cop** -- COP (Brglez et al. 1984) analytic signal probability,
  size-matched to g-sim's own list size on the same circuit (the identical
  construction PLAN17 used, ID-113).
* **union** -- `gsim | cop`, the cross-check arm for environments where
  simulation is affordable.
"""
from __future__ import annotations

import time

import numpy as np

from ..bridge.adapter import evaluate_many
from ..cop.analysis import controllability as cop_controllability
from ..cop.analysis import rarity as cop_rarity

FRONT_ENDS = ("gsim", "cop", "union")

N_PATTERNS = 2048
THETA = 0.10
GSIM_SEED = 17


def gsim_p1(circuit, n: int = N_PATTERNS, seed: int = GSIM_SEED) -> np.ndarray:
    """Raw empirical p1 per net -- `rare_net_front_end`'s own recipe
    (`scripts/plan9_armg.py`), minus the thresholding."""
    rng = np.random.default_rng(seed)
    names = ([circuit.nets[m] for m in circuit.pis]
            + [circuit.nets[circuit.gates[gi].out] for gi in circuit.dffs])
    rows = [{nm: int(v) for nm, v in zip(names, rng.integers(0, 2, len(names)))}
           for _ in range(n)]
    val = evaluate_many(circuit, rows)
    p1 = np.full(len(circuit.nets), np.nan, dtype=float)
    for nid in circuit.active_nets():
        nm = circuit.nets[nid]
        if nm in val:
            p1[nid] = float(val[nm].mean())
    return p1


def gsim_nets(circuit, theta: float = THETA, n: int = N_PATTERNS,
              seed: int = GSIM_SEED) -> set:
    p1 = gsim_p1(circuit, n=n, seed=seed)
    out = set()
    for nid in circuit.active_nets():
        p = p1[nid]
        if p == p and min(p, 1.0 - p) < theta:
            out.add(nid)
    return out


def cop_nets_size_matched(circuit, size: int) -> set:
    """COP's rarest `size` nets by `min(p0, p1)` -- the identical
    list-size-matching rule PLAN16/17 declared before any outcome was
    read (never tuned)."""
    p1 = cop_controllability(circuit)
    r = cop_rarity(p1)
    active = circuit.active_nets()
    ranked = sorted(active, key=lambda n: r[n])
    return set(ranked[:size])


def front_end_nets(circuit, name: str):
    """`name` in `FRONT_ENDS` -> `(candidate net set, cost dict)`.

    COP is always size-matched to g-sim's own list size on this circuit,
    so g-sim's front end is computed first regardless of which name was
    requested (matching every prior campaign's own construction) -- its
    cost is charged only to the front end(s) that actually use it.
    """
    if name not in FRONT_ENDS:
        raise ValueError("front end must be one of %r, got %r" % (FRONT_ENDS, name))

    t0 = time.time()
    g = gsim_nets(circuit)
    gsim_seconds = round(time.time() - t0, 4)

    if name == "gsim":
        return g, dict(front_end="gsim", front_end_seconds=gsim_seconds,
                       list_size=len(g), gsim_seconds=gsim_seconds, cop_seconds=0.0)

    t0 = time.time()
    c = cop_nets_size_matched(circuit, len(g))
    cop_seconds = round(time.time() - t0, 4)

    if name == "cop":
        return c, dict(front_end="cop", front_end_seconds=cop_seconds,
                       list_size=len(c), gsim_seconds=gsim_seconds, cop_seconds=cop_seconds,
                       gsim_list_size_used_for_matching=len(g))

    u = g | c
    return u, dict(front_end="union", front_end_seconds=gsim_seconds + cop_seconds,
                   list_size=len(u), gsim_seconds=gsim_seconds, cop_seconds=cop_seconds,
                   gsim_only_size=len(g), cop_only_size=len(c))
