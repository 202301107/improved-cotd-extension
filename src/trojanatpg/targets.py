"""SS -> fault list: the central reduction of PLAN3_INTEGRATION.md.

"Set suspicious signal s to its rare value v and make the effect observable"
is (approximately) "detect the stuck-at-(1-v) fault on s": PODEM's activation
objective for that fault is exactly (s, v), and detection additionally
propagates the discrepancy to an observation point.

Rare polarity comes from SCOAP alone (Integration Decision ID-7): the side with
the **higher controllability cost is the rare one** -- SCOAP CC counts the
minimum assignments needed to force the value, and a value that is expensive to
force is the value random stimulus rarely produces.  ``rare = 1`` when
``CC1 > CC0``, ``rare = 0`` when ``CC0 > CC1``, and on a tie ``rare = 1`` (the
classic rare-high trigger convention; ties are counted and reported, not
hidden).

Suspicious-set entries that are cell input *pins* map to their driving net's
stem (ID-6): a pin shares its net's value, this repo's own GNJ already treats
the two as one justification profile, and after decomposition the original
complex-gate pin has no stable vendored branch to correspond to.  The mapping
dedupes, so one net targeted by several SS entries yields one fault.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Target:
    """One SS-derived ATPG objective, with the evidence that produced it."""
    net: int                  # this repo's net id
    name: str                 # net name (the cross-engine correspondence key)
    rare: int                 # value to justify (activation objective)
    stuck: int                # 1 - rare: the fault whose activation is that
    cc0: float
    cc1: float
    co: float                 # net-stem observability
    magnitude: float          # |<CC, CO>|
    n_signals: int            # how many SS entries collapsed onto this net
    tie: bool                 # CC0 == CC1, polarity fell to the convention


def ss_targets(circuit, scoap, ss_indices, keys) -> list:
    """Derive the fault-list targets from a suspicious set.

    ``scoap`` is the :class:`~src.scoap.analysis.Scoap` result for the same
    circuit and scan view that produced ``ss_indices`` over ``keys``.
    """
    counts: dict[int, int] = {}
    for i in ss_indices:
        k = keys[int(i)]
        net = k[1] if k[0] == "net" else circuit.gates[k[1]].ins[k[2]]
        counts[int(net)] = counts.get(int(net), 0) + 1

    cc0, cc1, co = scoap.cc0, scoap.cc1, scoap.co_net
    out = []
    for net in sorted(counts):
        a, b = float(cc0[net]), float(cc1[net])
        tie = a == b
        rare = 1 if b >= a else 0
        out.append(Target(
            net=net, name=circuit.nets[net], rare=rare, stuck=1 - rare,
            cc0=a, cc1=b, co=float(co[net]),
            magnitude=float(np.hypot(np.hypot(a, b), float(co[net]))),
            n_signals=counts[net], tie=tie))
    return out


def to_faults(targets, vendored):
    """Vendored ``Fault`` objects for a target list, name-correspondence (ID-1).

    Returns ``(faults, missing)`` -- a target whose net does not exist in the
    vendored view (only constants can do this) lands in ``missing``.
    """
    from smartatpg import Fault
    faults, missing = [], []
    for t in targets:
        node = vendored.name_to_id.get(t.name)
        if node is None:
            missing.append(t)
        else:
            faults.append((t, Fault(node, t.stuck)))
    return faults, missing
