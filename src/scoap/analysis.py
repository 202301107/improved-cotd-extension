"""SCOAP controllability / observability analysis (COTD 2017, equations 1, 2, 6).

Produces, for every *signal* -- a net or a cell input pin (DECISIONS.md T2) --
the pair ``<CC, CO>`` that COTD clusters, where

    CC(s) = sqrt(CC0(s)^2 + CC1(s)^2)      (COTD 2017 eq. 2)
    |<CC,CO>| = sqrt(CC^2 + CO^2)          (COTD 2017 eq. 1)

Boundary conditions: ``CC0 = CC1 = 1`` at a primary input, ``CO = 0`` at a
primary output.  Every cell adds 1.  CC0, CC1 and CO are each saturated at
**254**, the limit TetraMAX tracks and the value COTD 2017 substitutes for its
``*`` report.  Note that ``CC`` may therefore reach ``254*sqrt(2) = 359``, which
is exactly the x-axis range of Figure 2(1) of the improved-COTD paper.

Scan handling (DECISIONS.md V5): a scanned flip-flop's Q net is a pseudo primary
input and its D net a pseudo primary output; unscanned flops use the sequential
rules, solved by iterative relaxation because they close loops.
"""
from __future__ import annotations

import numpy as np

from ..circuit import SEQ_RESET_VALUE, Circuit, seq_port
from ..sim.scan import ScanConfig, full_scan, scan_view
from .tables import CTRL, SENS

CAP = 254
MAX_ITER = 200


class Scoap:
    """SCOAP result for one circuit under one scan configuration."""

    def __init__(self, circuit, cc0, cc1, co_net, co_pin, iters):
        self.c = circuit
        self.cc0 = cc0            # per net
        self.cc1 = cc1            # per net
        self.co_net = co_net      # per net (fanout stem)
        self.co_pin = co_pin      # list per gate of per-pin arrays
        self.iters = iters

    def cc(self, net: int) -> float:
        return float(np.hypot(self.cc0[net], self.cc1[net]))

    def signal_values(self):
        """``(keys, X)`` with ``X[i] = (CC, CO)`` for signal ``keys[i]``.

        Key order matches ``Circuit.signals()``: every net stem first, then every
        cell input pin.
        """
        c = self.c
        nets = c.active_nets()
        ccn = np.hypot(self.cc0.astype(float), self.cc1.astype(float))
        rows = [(ccn[n], float(self.co_net[n])) for n in nets]
        keys = [("net", n) for n in nets]
        for gi, g in enumerate(c.gates):
            for p, n in enumerate(g.ins):
                keys.append(("pin", gi, p))
                rows.append((ccn[n], float(self.co_pin[gi][p])))
        return keys, np.asarray(rows, dtype=float)


def _cube_cost(cc0, cc1, ins, cube):
    """Cost of a cube: sum of the controllability of each specified literal."""
    s = 0
    for j, v in cube:
        n = ins[j]
        s += cc1[n] if v else cc0[n]
        if s >= CAP:
            return CAP
    return s


def _best(cc0, cc1, ins, cubes):
    best = CAP
    for cube in cubes:
        c = _cube_cost(cc0, cc1, ins, cube)
        if c < best:
            best = c
            if best == 0:
                break
    return best


def _clock_cost(cc0, cc1, g):
    """Cost of producing a clock pulse: CC0(CK) + CC1(CK)  (COTD 2017 eq. 6)."""
    ck = g.seq_net("C")
    return min(CAP, cc0[ck] + cc1[ck])


def _reset_cost(cc0, g):
    """Cost of holding an active-high asynchronous reset/set inactive."""
    r = g.seq_net("R")
    return 0 if r is None else int(cc0[r])


def _enable_cost(cc1, g):
    """Cost of asserting the enable so the flop actually captures D."""
    e = g.seq_net("E")
    return 0 if e is None else int(cc1[e])


def _load_cost(cc0, cc1, g):
    """Total control cost of clocking D into Q.

    A clock pulse, plus (where present) holding the asynchronous reset inactive
    and asserting the enable.  For a plain ``DFF`` this reduces to
    ``CC0(CK) + CC1(CK)``, i.e. COTD 2017 equation (6).  Enable flops add
    ``CC1(E)``, which is the only new term the ``--dffe`` cells introduce
    (DECISIONS.md V20).
    """
    return min(CAP, _clock_cost(cc0, cc1, g) + _reset_cost(cc0, g)
               + _enable_cost(cc1, g))


def controllability(c: Circuit, scan: ScanConfig, order=None):
    n = len(c.nets)
    cc0 = np.full(n, CAP, dtype=np.int32)
    cc1 = np.full(n, CAP, dtype=np.int32)
    ppi, ppo, unscanned = scan_view(c, scan)

    def seed():
        for net in list(c.pis) + list(c.clocks):
            cc0[net] = cc1[net] = 1
        for net in ppi:                      # scanned flop Q: a pseudo input
            cc0[net] = cc1[net] = 1
        if c.const0 is not None:
            cc0[c.const0], cc1[c.const0] = 1, CAP
        if c.const1 is not None:
            cc0[c.const1], cc1[c.const1] = CAP, 1

    order = order if order is not None else c.comb_order()
    seed()
    iters = 0
    for it in range(MAX_ITER):
        iters = it + 1
        changed = False
        for gi in order:
            g = c.gates[gi]
            t = g.type
            a = min(CAP, 1 + _best(cc0, cc1, g.ins, CTRL[t][0]))
            b = min(CAP, 1 + _best(cc0, cc1, g.ins, CTRL[t][1]))
            if cc0[g.out] != a or cc1[g.out] != b:
                cc0[g.out], cc1[g.out] = a, b
                changed = True
        for gi in unscanned:
            g = c.gates[gi]
            d = g.data_ins[0]
            load = _load_cost(cc0, cc1, g)
            a = min(CAP, cc0[d] + load)
            b = min(CAP, cc1[d] + load)
            rv = SEQ_RESET_VALUE.get(g.type)
            if rv is not None:               # async reset/set drives Q directly
                direct = int(cc1[g.seq_net("R")])
                if rv == 0:
                    a = min(a, direct)
                else:
                    b = min(b, direct)
            if cc0[g.out] != a or cc1[g.out] != b:
                cc0[g.out], cc1[g.out] = a, b
                changed = True
        seed()                               # sources are pinned every round
        if not changed:
            break
    return cc0, cc1, iters


def observability(c: Circuit, scan: ScanConfig, cc0, cc1, order=None):
    n = len(c.nets)
    ppi, ppo, unscanned = scan_view(c, scan)
    order = order if order is not None else c.comb_order()
    rorder = list(reversed(order))
    sinks = set(c.pos) | set(ppo)
    co = np.full(n, CAP, dtype=np.int32)
    co_pin = [np.full(len(g.ins), CAP, dtype=np.int32) for g in c.gates]
    unscanned_set = set(unscanned)

    iters = 0
    for it in range(MAX_ITER):
        iters = it + 1
        new = np.full(n, CAP, dtype=np.int32)
        for net in sinks:
            new[net] = 0
        # Seed the D nets of unscanned flops from last round's CO of their Q.
        for gi in unscanned:
            g = c.gates[gi]
            d = g.data_ins[0]
            v = min(CAP, co[g.out] + _load_cost(cc0, cc1, g))
            if v < new[d]:
                new[d] = v
        for gi in rorder:
            g = c.gates[gi]
            base = int(new[g.out])
            if base >= CAP:
                co_pin[gi][:] = CAP
                continue
            t = g.type
            for i in range(len(g.ins)):
                cand = SENS[t][i]
                v = CAP if not cand else min(
                    CAP, base + 1 + _best(cc0, cc1, g.ins, cand))
                co_pin[gi][i] = v
                if v < new[g.ins[i]]:
                    new[g.ins[i]] = v
        # Flip-flop pins are resolved last: CO(Q) is only final once every
        # combinational consumer of Q has been processed.
        for gi in c.dffs:
            g = c.gates[gi]
            cq = int(new[g.out])
            ck = _clock_cost(cc0, cc1, g)
            rst = _reset_cost(cc0, g)
            ena = _enable_cost(cc1, g)
            load = _load_cost(cc0, cc1, g)
            d = g.data_ins[0]
            d_pin = seq_port(g.type, "D")
            if gi in unscanned_set:
                co_pin[gi][d_pin] = min(CAP, cq + load)
            else:
                co_pin[gi][d_pin] = 0            # scan-out point
            # Observing the clock line needs the flop to actually change state,
            # i.e. D controllable to both values (DECISIONS.md V14).
            co_pin[gi][seq_port(g.type, "C")] = min(
                CAP, cq + cc0[d] + cc1[d] + rst + ena)
            rv = SEQ_RESET_VALUE.get(g.type)
            if rv is not None:
                # To see the reset line, Q must first hold the opposite value.
                pre = cc1[d] if rv == 0 else cc0[d]
                co_pin[gi][seq_port(g.type, "R")] = min(CAP, cq + int(pre) + ck + ena)
            e_pin = seq_port(g.type, "E")
            if e_pin is not None:
                # Seeing the enable needs D to differ from the held Q, so D must
                # be controllable both ways -- same argument as the clock pin.
                co_pin[gi][e_pin] = min(CAP, cq + cc0[d] + cc1[d] + rst + ck)
            for p, net in enumerate(g.ins):
                if co_pin[gi][p] < new[net]:
                    new[net] = co_pin[gi][p]
        if np.array_equal(new, co):
            co = new
            break
        co = new
    return co, co_pin, iters


def analyze(circuit: Circuit, scan: ScanConfig = None) -> Scoap:
    """Full SCOAP analysis of ``circuit`` under ``scan`` (default: full scan)."""
    scan = scan or full_scan(circuit)
    order = circuit.comb_order()
    cc0, cc1, i1 = controllability(circuit, scan, order)
    co, co_pin, i2 = observability(circuit, scan, cc0, cc1, order)
    return Scoap(circuit, cc0, cc1, co, co_pin, (i1, i2))
