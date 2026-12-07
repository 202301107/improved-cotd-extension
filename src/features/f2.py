"""F2 -- depth-normalized controllability residual (PLAN12 WS-1, ID-80).

SCOAP CC grows with logic depth almost by construction: every gate a signal
passes through adds at least 1. A trigger's inputs are individually rare, but
their *outputs* (the AND-tree's internal nodes, and the payload's own output)
are unusually hard to control **even after accounting for how deep they sit**
-- an ordinary net at the same depth is nowhere near as hard. F2 is that
residual: actual CC minus the *typical* CC for a net at the same depth.

``level`` and ``expected`` are both fit once per circuit and reused across
every net; the per-net cost is then a single array lookup.
"""
import numpy as np

from ..circuit import is_seq

#: A level's median is trusted only with at least this many nets (ID-80);
#: sparser levels borrow the nearest sufficiently-populated level's median.
MIN_LEVEL_N = 8


def levels(circuit):
    """Combinational depth from sources, one forward topological pass.

    Primary inputs, constants and scanned flip-flop Q nets are level 0 (SCOAP's
    own boundary condition, reused rather than redefined); every other net's
    level is one more than the deepest of its driving gate's data inputs. Built
    on `Circuit.comb_order()` -- the pipeline's own topological order -- rather
    than a new traversal.
    """
    n_nets = len(circuit.nets)
    level = np.zeros(n_nets, dtype=np.int32)
    for gi in circuit.comb_order():
        g = circuit.gates[gi]
        if not g.data_ins:
            continue
        level[g.out] = 1 + max(level[n] for n in g.data_ins)
    return level


def hop_distance_to_po(circuit):
    """Forward hop count to the nearest primary output or flip-flop D pin.

    Deliberately a **raw hop count**, not `Scoap.co_net` (SCOAP's own
    cost-weighted observability) -- using CO here would make this covariate
    circular with the very quantity F2 explains. ``-1`` marks a net that
    reaches no output at all (a dead end; rare, but not assumed impossible).
    """
    n_nets = len(circuit.nets)
    dist = np.full(n_nets, -1, dtype=np.int32)
    for n in circuit.pos:
        dist[n] = 0
    for g in circuit.gates:
        if is_seq(g.type):
            d = g.seq_net("D")
            if d is not None:
                dist[d] = 0
    for gi in reversed(circuit.comb_order()):
        g = circuit.gates[gi]
        if dist[g.out] < 0:
            continue
        cand = dist[g.out] + 1
        for n in g.data_ins:
            if dist[n] < 0 or cand < dist[n]:
                dist[n] = cand
    return dist


def expected_cc_by_level(circuit, scoap, level, min_n=MIN_LEVEL_N):
    """Median CC magnitude per level, robust-fit and filled where sparse.

    Returns an array indexed by level (``expected[l]``). A level with fewer
    than ``min_n`` active nets borrows its median from the nearest level that
    has enough, forward-filled then backward-filled so every level in range is
    covered.
    """
    nets = np.asarray(circuit.active_nets())
    cc = np.array([scoap.cc(int(n)) for n in nets])
    L = level[nets]
    max_l = int(L.max()) if len(L) else 0
    med = np.full(max_l + 1, np.nan)
    for l in range(max_l + 1):
        vals = cc[L == l]
        if len(vals) >= min_n:
            med[l] = np.median(vals)
    last = np.nan
    for l in range(max_l + 1):
        if np.isnan(med[l]):
            if not np.isnan(last):
                med[l] = last
        else:
            last = med[l]
    nxt = np.nan
    for l in range(max_l, -1, -1):
        if np.isnan(med[l]):
            if not np.isnan(nxt):
                med[l] = nxt
        else:
            nxt = med[l]
    return med


def f2_residual(scoap, net, level, expected):
    """The pre-declared F2: ``cc(net) - expected[level[net]]``.

    ``None`` when the net's level falls outside the fitted range (should not
    happen for any net the level array itself produced) or the expected value
    at that level is unavailable (every net was too sparse to borrow from).
    """
    l = int(level[net])
    if l >= len(expected) or np.isnan(expected[l]):
        return None
    return scoap.cc(net) - float(expected[l])
