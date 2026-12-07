"""Hardware Trojan structures (Section 3 of the paper, Fig. 1 of the GNJ paper).

An HT has a **trigger** -- a cone of AND gates over rarely-active signals, with
an inverter in front of any signal whose rare value is 0 -- and a **payload**
that inverts a victim signal through an XOR when the trigger fires.

Two families are built here:

* ``Comb`` -- the cone output *is* the trigger; supported widths 6, 7 and 10.
* ``Seq``  -- the cone output drives the enable of a 3-bit counter and the HT
  fires when the counter reaches 7 (Fig. 3 of the improved-COTD paper).

All cells created here are flagged ``ht=True``, which keeps them off the scan
chain (DECISIONS.md V16) and defines the ground-truth signal set.
"""
from __future__ import annotations

from ..circuit import Circuit

COUNTER_TARGET = 7          # the 3-bit counter fires at '111'
COUNTER_POWER = 7           # ... which takes 7 enable events


class _Builder:
    """Appends HT cells to a circuit, keeping names unique and flagged."""

    def __init__(self, circuit: Circuit, tag: str):
        self.c = circuit
        self.tag = tag
        self.n = 0
        self.gates = []

    def net(self, base: str) -> int:
        self.n += 1
        return self.c.add_net("%s_%s%d" % (self.tag, base, self.n))

    def gate(self, gtype: str, ins, base: str, out: int = None) -> int:
        out = self.net(base) if out is None else out
        gi = self.c.add_gate(gtype, "%s_U%s%d" % (self.tag, base, self.n),
                             ins, out, ht=True)
        self.gates.append(gi)
        return out

    def dff(self, d: int, clock: int, base: str) -> int:
        return self.gate("DFF", [clock, d], base)


def build_trigger_cone(b: _Builder, nets, rare_values):
    """AND every trigger signal's *rare* value together.

    A signal whose rare value is 0 goes through an inverter first, exactly like
    the three ``INVX1`` cells in Fig. 1 of the GNJ paper.
    """
    terms = []
    for n, v in zip(nets, rare_values):
        terms.append(n if v == 1 else b.gate("NOT", [n], "Inv"))
    cur = terms[0]
    for t in terms[1:]:
        cur = b.gate("AND", [cur, t], "Trg")
    return cur


def build_counter(b: _Builder, enable: int, clock: int):
    """3-bit up-counter with enable; returns (trigger, [q0, q1, q2]).

    q0 toggles on enable, q1 on enable&q0, q2 on enable&q0&q1; the HT fires when
    all three are 1.
    """
    q = [b.net("Q%d" % i) for i in range(3)]
    t0 = b.gate("XOR", [q[0], enable], "Cnt")
    c1 = b.gate("AND", [enable, q[0]], "Cry")
    t1 = b.gate("XOR", [q[1], c1], "Cnt")
    c2 = b.gate("AND", [c1, q[1]], "Cry")
    t2 = b.gate("XOR", [q[2], c2], "Cnt")
    for d, out in zip((t0, t1, t2), q):
        b.gate("DFF", [clock, d], "Ff", out=out)
    both = b.gate("AND", [q[0], q[1]], "Fire")
    trig = b.gate("AND", [both, q[2]], "Fire")
    return trig, q


def attach_payload(b: _Builder, circuit: Circuit, trigger: int, victim: int):
    """Insert ``victim <- XOR(trigger, victim_original)`` in place.

    The original driver is rewired onto a fresh net and the payload XOR takes
    over the victim's net identity, so every existing consumer -- including a
    primary output -- sees the tampered value with no other edits.  This mirrors
    ``XOR2X1 UPay1 (.A1(TgO), .A2(OldOrg), .Y(n587))`` in Fig. 1 of the GNJ paper.
    """
    gi = circuit.driver[victim]
    orig = b.net("OldOrg")
    circuit.gates[gi].out = orig
    b.gate("XOR", [trigger, orig], "Pay", out=victim)
    return orig


def insert(circuit: Circuit, kind: str, trigger_nets, rare_values, victim: int,
           tag: str, clock: int):
    """Build and wire one HT.  Returns a dict describing what was added."""
    b = _Builder(circuit, tag)
    cone = build_trigger_cone(b, trigger_nets, rare_values)
    if kind == "Seq":
        trigger, qs = build_counter(b, cone, clock)
        power = COUNTER_POWER
    elif kind == "Comb":
        trigger, qs, power = cone, [], 1
    else:
        raise ValueError("unknown HT kind %r" % kind)
    orig = attach_payload(b, circuit, trigger, victim)
    circuit.index()
    return dict(cone=cone, trigger=trigger, counter_q=qs, orig=orig,
                gates=list(b.gates), power=power)
