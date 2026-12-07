"""The COTD-2017 recovery flow, reproduced as written (PLAN11 WS-1, ID-75).

`COTD_2017.pdf` §V (Fig. 11) claims that, given the Trojan Signals List produced
by COTD clustering, the inserted Trojan can be **fully restored** -- its gates,
its triggering signals, and the main-circuit nets its payload attacks. This
project reproduced COTD's *detection* and never this half. Here it is.

The paper's four reconstruction rules, quoted:

    Any signal that drives a Trojan gate and is not driven by any Trojan gate
    is identified as a Trojan triggering signal. Any signal that is not a
    Trojan signal but passing through a Trojan gate is identified as a Trojan
    payload signal. Any gate whose one of inputs is a payload signal composes
    the Trojan payload circuitry. The remaining Trojan gates compose the Trojan
    trigger circuitry.

Three things the paper does not say are resolved in **DECISIONS.md ID-75** and
implemented here exactly as recorded there:

**(a) What lifts a Trojan *signal* to a Trojan *gate*.** Adopted: a gate whose
**output** net is a Trojan signal. The alternatives are selectable via ``mode``
and measured in WS-2, so the choice is reported rather than asserted.

**(b) "Passing through" collides with the triggering rule.** The payload victim
also drives a Trojan gate and is also not driven by one, so both rules match it.
Adopted: the payload rule is evaluated first and removes its matches from the
trigger candidates; "passing through" means the Trojan gate's output **returns
into genuine logic** rather than staying inside the Trojan.

**(c) The flow is not ranked.** It returns sets. It is therefore scored as sets
and never forced into a top-k it does not define -- ranking it by a criterion
the paper never gave would make the reproduction unfalsifiable.

This module is inside the label firewall: it receives a suspicious-set net
collection and a circuit, and never consults a Trojan annotation.
"""
from dataclasses import dataclass, field

#: How a Trojan *signal* is lifted to a Trojan *gate* (ID-75a).
MODES = ("output", "anypin", "allins")


@dataclass
class Recovered:
    """The flow's output: sets, exactly as the paper defines them."""
    gates: set = field(default_factory=set)             # Trojan gate indices
    trigger_gates: set = field(default_factory=set)     # trigger circuitry
    payload_gates: set = field(default_factory=set)     # payload circuitry
    trigger_signals: set = field(default_factory=set)   # main-circuit net ids
    payload_signals: set = field(default_factory=set)   # attacked net ids
    internal_signals: set = field(default_factory=set)  # nets driven by Trojan gates
    collided: set = field(default_factory=set)          # matched BOTH rules (ID-75b)

    def summary(self):
        return dict(n_gates=len(self.gates), n_trigger_gates=len(self.trigger_gates),
                    n_payload_gates=len(self.payload_gates),
                    n_trigger_signals=len(self.trigger_signals),
                    n_payload_signals=len(self.payload_signals),
                    n_internal=len(self.internal_signals),
                    n_collided=len(self.collided))


def trojan_gates(circuit, ss_nets, mode="output"):
    """The **Trojan Gates Identification** step (ID-75a).

    ``ss_nets`` is the Trojan Signals List as net ids.  ``mode`` selects the
    reading of "Trojan gate": ``output`` (adopted) takes gates whose output net
    is a Trojan signal; ``anypin`` takes any gate touching one; ``allins`` takes
    gates all of whose inputs are Trojan signals.
    """
    if mode not in MODES:
        raise ValueError("mode must be one of %r" % (MODES,))
    ss = set(int(n) for n in ss_nets)
    out = set()
    for gi, g in enumerate(circuit.gates):
        if mode == "output":
            hit = g.out in ss
        elif mode == "anypin":
            hit = g.out in ss or any(n in ss for n in g.ins)
        else:
            hit = bool(g.ins) and all(n in ss for n in g.ins)
        if hit:
            out.add(gi)
    return out


def _returns_to_genuine_logic(circuit, net, tgates):
    """Does this net carry the Trojan's effect back into the main circuit?

    True when the net is a primary output, or drives any gate that is not
    itself a Trojan gate.  This is the structural reading of "passing through"
    adopted in ID-75b.
    """
    if net in circuit.pos:
        return True
    return any(gi not in tgates for gi, _pin in circuit.fanout(net))


def recover(circuit, ss_nets, mode="output"):
    """Run the flow.  Returns :class:`Recovered`.

    Linear in the number of Trojan gates and their pins, matching the paper's
    stated complexity ("an order of the number of Trojan signals").
    """
    ss = set(int(n) for n in ss_nets)
    tgates = trojan_gates(circuit, ss, mode=mode)
    internal = {circuit.gates[gi].out for gi in tgates}

    # Rule 2 first (ID-75b): a non-Trojan signal entering a Trojan gate whose
    # output returns into genuine logic is a payload signal.
    payload_signals, payload_gates = set(), set()
    for gi in tgates:
        g = circuit.gates[gi]
        if not _returns_to_genuine_logic(circuit, g.out, tgates):
            continue
        for n in g.ins:
            if n in ss:
                continue
            payload_signals.add(n)
            payload_gates.add(gi)           # rule 3: it composes payload circuitry

    # Rule 1: drives a Trojan gate and is not driven by any Trojan gate.  The
    # payload rule has already claimed its matches; the overlap is recorded
    # rather than silently dropped, because it is a finding about the paper.
    trigger_signals, collided = set(), set()
    for gi in tgates:
        for n in circuit.gates[gi].ins:
            if circuit.driver.get(n) in tgates:
                continue
            if n in payload_signals:
                collided.add(n)
                continue
            trigger_signals.add(n)

    # Rule 4: the remaining Trojan gates compose the trigger circuitry.
    return Recovered(gates=tgates,
                     trigger_gates=tgates - payload_gates,
                     payload_gates=payload_gates,
                     trigger_signals=trigger_signals,
                     payload_signals=payload_signals,
                     internal_signals=internal,
                     collided=collided)
