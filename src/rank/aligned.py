"""PLAN16 WS-4 -- an objective variant that tries the candidate itself as
its own victim, before any downstream frontier point.

`src.trojanatpg.stage3.combined_objective` is used, unmodified, by every
prior campaign (PLAN6 through PLAN15); this project's reproducibility
discipline keeps it that way -- nothing here edits that module. This file
only imports its (private but stable) building blocks to build a second,
opt-in objective function alongside it.

**Motivation (ID-108).** ID-105 proved that for this project's own Trojans
and TRIT's own generator, both built with a reversible one-gate payload
whose trigger input fans out nowhere else (the exact gate family is a
ground-truth/style detail recorded in DECISIONS.md, deliberately not named
here), "does some observation point differ when the trigger's own bit is
complemented" computes the IDENTICAL boolean as Trust-Hub's stricter,
quiescent-forcing definition. `combined_objective` never tries exactly that
comparison: its
`victims` list is `downstream_frontier(target, ...)`, which -- by
`propagate.py`'s own BFS starting the frontier AT `target`, depth 0, and
only adding strictly-downstream gate outputs -- explicitly EXCLUDES `target`
itself. `combined_objective_aligned` tries `target` first, then the exact
same downstream frontier the original searches. This is a strict superset
of candidates, and still fully label-free: which net gets inverted is a
structural choice (the target itself, which every arm already knows without
reading a label), never a ground-truth lookup.
"""
import time

from ..bridge.adapter import evaluate_many
from ..trojanatpg.propagate import downstream_frontier
from ..trojanatpg.stage3 import SAT, SKIPPED, UNSAT, Miter, _fanout_map, _reachable_from
from .activate import Attempt, RunResult, _rare_value


def combined_objective_aligned(circuit, target, value, sources, observation,
                               max_depth: int = 3, max_victims: int = 8,
                               max_obs: int = 40):
    """Identical contract to `combined_objective`: try to satisfy
    "target = value AND a payload effect is visible", trying `target` itself
    as the inverted net before any downstream frontier candidate.

    Returns ``(verdict, model, detail)``; the caller must still confirm any
    model by simulation before counting it (ID-43) -- this function changes
    which candidate victims are searched, not the ID-43 discipline itself.
    """
    victims = [target] + downstream_frontier(circuit, target, sources,
                                             max_depth=max_depth)
    fo = _fanout_map(circuit)
    tried = 0
    for victim in victims[:max_victims + 1]:
        reach = _reachable_from(circuit, victim, fo) | {victim}
        cands = sorted((n for n in reach if circuit.nets[n] in observation),
                       key=lambda n: circuit.nets[n])
        for obs in cands[:max_obs]:
            m = Miter(circuit, sources)
            if not m.build(target, value, victim, obs):
                continue
            tried += 1
            model = m.solve()
            if model is not None:
                return SAT, model, "victim=%s obs=%s%s" % (
                    circuit.nets[victim], circuit.nets[obs],
                    " (self)" if victim == target else "")
    if tried == 0:
        return SKIPPED, None, "no observation point downstream of any victim"
    return UNSAT, None, "%d (victim, obs) pairs all UNSAT" % tried


def first_exposure_aligned(circuit, candidates, sc, sources, observation,
                           k_max=100, max_depth=3, on_confirmed=None,
                           budget_s=None):
    """`src.rank.activate.first_exposure`, with `combined_objective_aligned`
    in place of `combined_objective` -- otherwise byte-identical logic
    (ID-43's simulate-before-counting discipline included), duplicated
    rather than added as a parameter to the shared, already-tested
    `first_exposure` so that function's exact behaviour for every existing
    caller (PLAN13, PLAN15) is provably untouched by this campaign."""
    t0 = time.time()
    res = RunResult()
    for rank, cand in enumerate(candidates[:k_max], start=1):
        if budget_s is not None and time.time() - t0 > budget_s:
            res.truncated = True
            break
        value = _rare_value(sc, cand.t)
        verdict, model, _detail = combined_objective_aligned(
            circuit, cand.t, value, sources, observation, max_depth=max_depth)
        if verdict == UNSAT:
            res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate, "unsat"))
            continue
        if verdict == SKIPPED:
            res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate, "skipped"))
            continue
        row = {circuit.nets[n]: v for n, v in model.items()}
        got = int(evaluate_many(circuit, [row])[circuit.nets[cand.t]][0])
        if got != value:
            res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate,
                                        "sat_unconfirmed"))
            continue
        accept = True if on_confirmed is None else bool(on_confirmed(row))
        if accept:
            res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate,
                                        "sat_confirmed_stop", row=row))
            res.exposed_at = rank
            res.row = row
            res.seconds = time.time() - t0
            return res
        res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate,
                                    "sat_confirmed_continue", row=row))
    res.seconds = time.time() - t0
    return res
