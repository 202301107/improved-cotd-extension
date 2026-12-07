"""F1 -- fan-in neighborhood rarity (PLAN12 WS-1, ID-80).

PLAN11's boundary localizer failed because the payload merge gate's *own* two
inputs are usually both in SS: the payload lifts the attacked wire's own
controllability, so the screen admits it too, and a check at the node itself
cannot tell trigger from victim. F1 looks one layer further out instead of at
the node: not "is this net rare" but "is the logic *feeding into* this net
rare, on average".

The primary statistic -- fixed in ID-80, before this module's own diagnostic
ran -- is the **mean SCOAP CC magnitude over the 2-hop fan-in neighborhood**.
Every other combination named in the plan (radius 1, the fan-out direction,
`max` and `fraction-in-SS`) is implemented here too, because WS-1's job is to
report all of them side by side; only the primary one may decide GATE F0.
"""
from ..circuit import is_seq


def fanin_neighborhood(circuit, net, radius, cache=None):
    """Net ids reachable within ``radius`` fan-in hops of ``net`` (excluded).

    Mirrors `scripts/plan10_methodv2.target_depth`'s traversal rule: a
    sequential gate's output is treated as a source and its own inputs are not
    explored further, matching SCOAP's treatment of a scanned flip-flop's Q net
    as a pseudo primary input.
    """
    key = (net, radius, "in")
    if cache is not None and key in cache:
        return cache[key]
    seen = set()
    frontier = {net}
    for _ in range(radius):
        nxt = set()
        for n in frontier:
            gi = circuit.driver.get(n)
            if gi is None:
                continue
            g = circuit.gates[gi]
            if is_seq(g.type):
                continue
            for m in g.data_ins:
                if m != net and m not in seen:
                    nxt.add(m)
        seen |= nxt
        frontier = nxt
        if not frontier:
            break
    if cache is not None:
        cache[key] = seen
    return seen


def fanout_neighborhood(circuit, net, radius, cache=None):
    """Net ids reachable within ``radius`` fan-out hops of ``net`` (excluded).

    The forward mirror of :func:`fanin_neighborhood`: stops at a sequential
    sink (the D pin is a pseudo primary output) rather than crossing into it.
    """
    key = (net, radius, "out")
    if cache is not None and key in cache:
        return cache[key]
    seen = set()
    frontier = {net}
    for _ in range(radius):
        nxt = set()
        for n in frontier:
            for gi, _pin in circuit.fanout(n):
                g = circuit.gates[gi]
                if is_seq(g.type):
                    continue
                if g.out != net and g.out not in seen:
                    nxt.add(g.out)
        seen |= nxt
        frontier = nxt
        if not frontier:
            break
    if cache is not None:
        cache[key] = seen
    return seen


def neighborhood_stats(circuit, scoap, ss, net, radius, direction="in", cache=None):
    """``mean``/``max``/``frac_in_ss`` of CC magnitude over a neighborhood.

    ``direction`` is ``"in"`` (fan-in, F1's primary direction) or ``"out"``.
    An empty neighborhood (a primary input or output with nothing on that
    side) reports all three statistics as ``None`` rather than a misleading 0.
    """
    fn = fanin_neighborhood if direction == "in" else fanout_neighborhood
    nb = fn(circuit, net, radius, cache=cache)
    if not nb:
        return dict(mean=None, max=None, frac_in_ss=None, n=0)
    vals = [scoap.cc(n) for n in nb]
    return dict(mean=sum(vals) / len(vals), max=max(vals),
               frac_in_ss=sum(1 for n in nb if n in ss) / len(nb), n=len(nb))


def f1_primary(circuit, scoap, net, cache=None):
    """The pre-declared F1: mean CC magnitude over the 2-hop fan-in neighborhood.

    ``None`` when the neighborhood is empty (net has no fan-in within 2 hops --
    e.g. a primary input, or one hop from a sequential source).
    """
    nb = fanin_neighborhood(circuit, net, 2, cache=cache)
    if not nb:
        return None
    return sum(scoap.cc(n) for n in nb) / len(nb)
