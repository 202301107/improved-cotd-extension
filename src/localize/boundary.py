"""The boundary localizer: where a suspicious signal merges into a genuine wire.

PLAN11's hypothesis, stated structurally. A payload gate is the place the
Trojan's trigger output meets the main circuit: a gate with **at least one input
from the suspicious region**, **at least one from the genuine region**, whose
**output continues on into genuine logic**. Each such gate yields a candidate
``(t, v, G)`` -- suspicious-side input, genuine-side input, merge gate.

Unlike the paper's recovery flow (:mod:`~src.localize.recovery`), this one
**ranks**, which is what GATE L1's top-k recall needs.

The score, declared in DECISIONS.md ID-76 **before** any dev result beyond a
3-benchmark smoke test was looked at, over exactly the four features PLAN11
names:

======================  ==========================================  ===========
feature                 rationale                                   direction
======================  ==========================================  ===========
``width``               |SS ∩ fan-in cone of t|: a trigger root      higher
                        sits above a conjunction of rare nets
``rarity``              SCOAP CC at t's active (rare) polarity       higher
``fanout``              a trigger output is consumed once, by its    lower
                        payload; functional nets fan out widely
``rootness``            t has no suspicious successor other than     higher
                        G -- it is the *top* of its rare subgraph
======================  ==========================================  ===========

Combined as the **mean of the four percentile ranks** within the candidate list.
Percentile ranks rather than raw values because the four quantities have
incomparable units; equal weights because any other weighting would be a tuned
constant, and this score is fixed before the data that could tune it is seen.

This module is inside the label firewall and the style firewall: it never reads
a Trojan annotation, and it never looks at a cell's *type*. Our own generator
merges its payload with one particular cell type; keying on that would score
well here and nowhere else, since third-party benchmarks merge differently.
"""
from dataclasses import dataclass


@dataclass
class Candidate:
    """One ``(trigger root, attacked signal, merge gate)`` hypothesis."""
    t: int                  # suspicious-side input -- the candidate trigger root
    v: int                  # genuine-side input -- the candidate attacked signal
    gate: int               # the merge gate index
    t_name: str = ""
    v_name: str = ""
    width: int = 0
    rarity: float = 0.0
    fanout: int = 0
    rootness: int = 0
    score: float = 0.0

    def as_row(self):
        return dict(t=self.t, v=self.v, gate=self.gate, t_name=self.t_name,
                    v_name=self.v_name, width=self.width, rarity=self.rarity,
                    fanout=self.fanout, rootness=self.rootness,
                    score=round(self.score, 6))


def _fanin_suspicious_width(circuit, net, ss, cache):
    """|SS ∩ fan-in cone of ``net``|, stopping at sequential boundaries.

    Cached across candidates: cones overlap heavily and the localizer is meant
    to be cheap enough to run on every gate of a 30k-gate netlist.
    """
    if net in cache:
        return cache[net]
    seen, stack, count = set(), [net], 0
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        if n in ss:
            count += 1
        gi = circuit.driver.get(n)
        if gi is None:
            continue
        g = circuit.gates[gi]
        for s in g.data_ins:
            if s not in seen:
                stack.append(s)
    cache[net] = count
    return count


def _percentiles(values, reverse=False):
    """Percentile rank of each value in ``values``, ties sharing a rank.

    ``reverse=True`` ranks small values highest.
    """
    n = len(values)
    if n == 0:
        return []
    if n == 1:
        return [1.0]
    order = sorted(range(n), key=lambda i: values[i], reverse=reverse)
    out = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        # Mid-rank for ties, normalised to [0, 1].
        rank = (i + j) / 2.0 / (n - 1)
        for k in range(i, j + 1):
            out[order[k]] = rank
        i = j + 1
    return out


def _continues_into_genuine_logic(circuit, net, ss):
    """Does the merged signal flow onward, rather than terminating?

    True when the net is a primary output or drives at least one gate.

    **Why this is not tested against the suspicious set.** The obvious reading --
    "drives a gate whose own output is *not* suspicious" -- is wrong, and the
    3-benchmark pilot showed why (ID-76). A payload merge lifts its output's
    controllability, and that lift propagates: the merge's successors inherit
    extreme SCOAP values and are themselves admitted to SS. On
    `s13207_C10_Tj679Comb` the true payload merge feeds exactly two gates and
    *both* their outputs are suspicious, so the SS-based test rejected the one
    gate the localizer exists to find.

    The condition is in any case nearly redundant: a gate strictly inside the
    trigger has *all* inputs suspicious, so requiring one genuine-side input
    already excludes it. What remains for this test to do is drop dead ends.
    """
    return net in circuit.pos or bool(circuit.fanout(net))


def localize_boundary(circuit, ss_nets, scoap, k=None):
    """Rank every suspicious/genuine merge in ``circuit``.

    ``ss_nets`` is the suspicious set as net ids; ``scoap`` is the analysis
    whose ``cc0``/``cc1`` gave rise to it.  Returns candidates sorted by score,
    highest first, truncated to ``k`` when given.
    """
    ss = set(int(n) for n in ss_nets)
    cache = {}
    cands = []
    for gi, g in enumerate(circuit.gates):
        ins = list(dict.fromkeys(g.data_ins))
        sus = [n for n in ins if n in ss]
        gen = [n for n in ins if n not in ss]
        if not sus or not gen:
            continue
        if not _continues_into_genuine_logic(circuit, g.out, ss):
            continue
        for t in sus:
            # rootness: t feeds no suspicious gate other than this merge
            rootness = 1
            for fi, _pin in circuit.fanout(t):
                if fi != gi and circuit.gates[fi].out in ss:
                    rootness = 0
                    break
            width = _fanin_suspicious_width(circuit, t, ss, cache)
            rarity = max(float(scoap.cc0[t]), float(scoap.cc1[t]))
            fan = len(circuit.fanout(t))
            for v in gen:
                cands.append(Candidate(
                    t=t, v=v, gate=gi,
                    t_name=circuit.nets[t], v_name=circuit.nets[v],
                    width=width, rarity=rarity, fanout=fan, rootness=rootness))

    if not cands:
        return []
    pw = _percentiles([c.width for c in cands])
    pr = _percentiles([c.rarity for c in cands])
    pf = _percentiles([c.fanout for c in cands], reverse=True)
    for i, c in enumerate(cands):
        c.score = (pw[i] + pr[i] + pf[i] + float(c.rootness)) / 4.0
    # Deterministic order: score, then net ids, so reruns are byte-identical.
    cands.sort(key=lambda c: (-c.score, c.t, c.v, c.gate))
    return cands[:k] if k else cands
