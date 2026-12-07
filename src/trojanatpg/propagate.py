"""Propagation-aware second stage: turn assembly into exposure (Phase 15).

Phase 8/9 measured a gap between TAR (a vector assembles the trigger) and EXP
(the payload effect reaches a real observation point): 74% of sequential
assemblies expose, 86% of combinational ones, and s15850_C6 assembles 11 times
and exposes none.  Phase 13 reproduced the gap on an external benchmark
(s38417t100: 27 assembled, 0 exposed), so it is a property of the flow rather
than of our platform.

The cause is structural: the first stage aims PODEM at *activation* only.  A
stuck-at fault on a suspicious net is detected when its value is forced AND the
discrepancy reaches an output -- but the suspicious nets that assemble a
trigger are cone stages, and propagating a cone stage's discrepancy is not the
same as propagating the *payload's*.

This module adds the missing objective, label-free.  For a suspicious net ``s``
already driven to its rare value, the payload boundary is whatever ``s``
eventually drives; so the second stage simply asks the vendored engine for a
full stuck-at test on each **downstream** net of an assembling target -- i.e.
detection, not justification -- and keeps a vector only if it still assembles
the original objective.  Nothing here reads Trojan labels: "downstream of a
suspicious net" is a structural relation (ID-25).
"""
from __future__ import annotations


def downstream_frontier(circuit, net, sources, max_depth: int = 3,
                        limit: int = 64):
    """Nets within ``max_depth`` combinational levels downstream of ``net``.

    The payload of a Trojan whose trigger is ``net`` sits a small, bounded
    number of gates away -- an XOR/MUX/OR injection plus a few buffers -- so a
    shallow frontier is the right search space and keeps the second stage
    cheap.  Flip-flops terminate a path (capture view).
    """
    from ..circuit import is_seq
    out, seen, frontier = [], {net}, [(net, 0)]
    while frontier and len(out) < limit:
        n, d = frontier.pop(0)
        if d >= max_depth:
            continue
        for ci, _pin in circuit.fanout(n):
            g = circuit.gates[ci]
            if g.out in seen:
                continue
            seen.add(g.out)
            out.append(g.out)
            if not is_seq(g.type):
                frontier.append((g.out, d + 1))
    return out


def propagation_vectors(circuit, vendored, engine, targets, assembling,
                        sources, max_depth: int = 3, per_target: int = 8,
                        limit: int = 64):
    """Second-stage vectors: detect faults on nets downstream of a target.

    ``assembling`` is the subset of ``targets`` whose first-stage vector was
    kept (the caller decides which -- for the sweep it is every detected one).
    For each, take up to ``per_target`` downstream nets and run a full PODEM
    detection on the fault that forces the *quiescent* polarity, so a test must
    both drive the payload boundary and propagate it to an observation point.

    Returns ``[(target_name, downstream_name, pattern)]``.  The caller verifies
    every pattern by simulation before counting anything.
    """
    from smartatpg import Fault, Status

    out = []
    for t in assembling:
        downs = downstream_frontier(circuit, t.net, sources,
                                    max_depth=max_depth, limit=limit)
        tried = 0
        for d in downs:
            if tried >= per_target:
                break
            name = circuit.nets[d]
            node = vendored.name_to_id.get(name)
            if node is None:
                continue
            tried += 1
            for stuck in (0, 1):
                r = engine.run(Fault(node, stuck))
                if r.status is Status.DETECTED:
                    out.append((t.name, name, r.pattern(vendored)))
                    break
    return out
