"""Try ranked candidates against the combined objective; stop at first exposure.

PLAN13's operational metric, replacing PLAN11/12's candidate-list-size proxy
(REPORT_J's own framing: the list-size bar was a proxy for cost, and this is
the thing it was a proxy *for*). For candidate k = 1, 2, ..., the trigger-side
net is driven to its own rare polarity and the existing stage-3 objective
searches for a vector that also makes a payload effect observable
(`src.trojanatpg.stage3.combined_objective`, unmodified). The first candidate
whose model is **simulator-confirmed** (ID-43 -- the solver proposes, the
simulator disposes) stops the search.

This module never reads a Trojan label: the polarity it drives `t` to is
computed from SCOAP (`sc.cc0`/`sc.cc1`, whichever candidate's own screen
already produced), and the confirmation step checks only that the *candidate's
own target* reached the value asked of it -- never whether the real Trojan
fired. Whether a confirmed exposure is a real Trojan exposure is the calling
evaluation script's question, answered with ground truth it alone is allowed
to hold.
"""
import time
from dataclasses import dataclass, field

from ..bridge.adapter import evaluate_many
from ..trojanatpg.stage3 import SAT, SKIPPED, UNSAT, combined_objective


@dataclass
class Attempt:
    """One candidate's outcome, whichever way it landed."""
    rank: int
    t: int
    v: int
    gate: int
    # "sat_confirmed_stop" (activated AND accepted -- the search stopped here),
    # "sat_confirmed_continue" (activated but the caller's own check rejected
    # it, so the search moved on), "sat_unconfirmed", "unsat", "skipped".
    verdict: str
    row: dict = None         # the confirmed vector, only for the two sat_* cases


@dataclass
class RunResult:
    attempts: list = field(default_factory=list)
    exposed_at: int = None   # rank of first sat_confirmed candidate, or None
    row: dict = None         # that candidate's vector
    seconds: float = 0.0
    truncated: bool = False  # True iff budget_s was hit before k_max/exposure

    @property
    def vectors_to_exposure(self):
        """PLAN13's headline metric: candidates tried up to and including the
        first confirmed one.  `None` if no candidate in the run exposed."""
        return self.exposed_at


def _rare_value(sc, net):
    return 1 if sc.cc1[net] >= sc.cc0[net] else 0


def first_exposure(circuit, candidates, sc, sources, observation, k_max=100,
                   max_depth=3, on_confirmed=None, budget_s=None):
    """Try `candidates` (already ranked) in order; stop at the first accepted one.

    `candidates` is any sequence of objects with `.t`, `.v`, `.gate` (both
    `~src.localize.boundary.Candidate` and
    `~src.localize.feature_boundary.FeatureCandidate` satisfy this). Returns a
    `RunResult` whose `attempts` list lets a caller reconstruct the budget
    curve (exposure rate at any k <= len(attempts)) without re-running.

    Activating a candidate's *own* target is not the same claim as exposing
    the real Trojan -- a false-positive candidate can activate itself without
    the Trojan firing at all. This module has no ground truth to tell the two
    apart, so **acceptance is delegated**: ``on_confirmed(row) -> bool``, called
    only after simulation has confirmed the candidate's own target reached its
    asked-for value (ID-43's discipline, applied before the caller is even
    consulted). Returning ``True`` stops the search here; ``False`` continues
    to the next candidate, with the attempt recorded as
    ``"sat_confirmed_continue"`` so its cost is not lost from the budget curve.
    The default (``on_confirmed=None``) accepts every simulator-confirmed
    candidate -- the right behaviour with no ground truth at all, e.g. the
    golden-circuit false-alarm check, where "was this candidate's own target
    activated" is the only question that exists.

    ``budget_s``, when given, bounds wall-clock the same way
    `int_phase26_stage3.STAGE3_BUDGET_S` already does: checked once per
    candidate, so a single very expensive candidate cannot itself blow the
    whole budget, and the truncation point (`len(res.attempts)`) is honestly
    whatever was reached, not a number chosen to look complete.
    """
    t0 = time.time()
    res = RunResult()
    for rank, cand in enumerate(candidates[:k_max], start=1):
        if budget_s is not None and time.time() - t0 > budget_s:
            res.truncated = True
            break
        value = _rare_value(sc, cand.t)
        verdict, model, _detail = combined_objective(
            circuit, cand.t, value, sources, observation, max_depth=max_depth)
        if verdict == UNSAT:
            res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate, "unsat"))
            continue
        if verdict == SKIPPED:
            res.attempts.append(Attempt(rank, cand.t, cand.v, cand.gate, "skipped"))
            continue
        # SAT: confirm by simulation before counting it (ID-43).  The check is
        # on the CANDIDATE's own target, never on the real Trojan.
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
