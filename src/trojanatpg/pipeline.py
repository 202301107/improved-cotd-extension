"""PLAN19 -- the deployable pipeline, as one shared implementation.

Front end (`src.rank.frontends.front_end_nets`) -> F2-ranked candidates
(`src.localize.feature_boundary.localize_feature_boundary`) -> the aligned
combined objective (`src.rank.aligned.first_exposure_aligned`). Two
consumers share this exactly:

* **Evaluation** (`run_for_evaluation`) -- used by PLAN19 WS-3's sealed
  comparison and by every earlier campaign's own measure() functions this
  one generalizes. Takes ground truth's `on_confirmed` callback and stops
  at the FIRST confirmed exposure, matching this project's own
  vectors-to-first-exposure metric (unchanged from every prior campaign,
  for comparability).
* **Deployment** (`scan`) -- used by the shipped CLI (`src.trojanatpg.scan`,
  PLAN19 WS-4). No ground truth exists at deployment time, so there is no
  `on_confirmed` oracle to stop early on; instead it tries every candidate
  in rank order up to the budget and reports EVERY self-consistent SAT
  confirmation it finds (forced value holds under full-circuit simulation,
  ID-43's own discipline), not just the first.

Nothing here reads a Trojan ground-truth flag or ground-truth JSON -- this
module lives inside the same label firewall as `src.rank`/`src.localize`/
`src.features` (ID-5/18/52).
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from ..eval.exposure import arm_observation
from ..features import expected_cc_by_level, f2_residual, levels
from ..features.f1 import f1_primary
from ..localize.feature_boundary import localize_feature_boundary
from ..rank.activate import _rare_value
from ..rank.aligned import combined_objective_aligned, first_exposure_aligned
from ..rank.frontends import front_end_nets
from ..scoap.analysis import analyze
from ..sim.justify import justification_sources
from ..sim.scan import make_scan
from .stage3 import SAT, SKIPPED, UNSAT

import functools


def _feature_fns(circuit, sc):
    cache1 = {}
    f1_of = functools.partial(f1_primary, circuit, sc, cache=cache1)
    lv = levels(circuit)
    exp = expected_cc_by_level(circuit, sc, lv)
    f2_of = functools.partial(f2_residual, sc, level=lv, expected=exp)
    return f1_of, f2_of


def prepare(circuit, scan_mode: str = "FS"):
    """The circuit-level analysis shared by every front end: SCOAP,
    justification sources, F1/F2 feature functions. Computed once per
    circuit and passed to `build_candidates`/`run_for_evaluation`/`scan`
    so a caller comparing multiple front ends on the same circuit does
    not redundantly re-analyze it."""
    sc = analyze(circuit, make_scan(circuit, scan_mode))
    sources = justification_sources(circuit)
    f1_of, f2_of = _feature_fns(circuit, sc)
    return dict(sc=sc, sources=sources, f1_of=f1_of, f2_of=f2_of)


def build_candidates(circuit, front_end: str, prepared: dict = None):
    """`front_end` in `src.rank.frontends.FRONT_ENDS` -> (candidates,
    cost dict). `prepared` is `prepare(circuit)`'s own output, reused if
    given (computed fresh otherwise)."""
    prepared = prepared or prepare(circuit)
    nets, cost = front_end_nets(circuit, front_end)
    t0 = time.time()
    candidates = localize_feature_boundary(
        circuit, nets, prepared["f1_of"], prepared["f2_of"], variant="f2")
    cost["rank_seconds"] = round(time.time() - t0, 4)
    cost["n_candidates"] = len(candidates)
    return candidates, cost


def run_for_evaluation(circuit, front_end: str, on_confirmed, prepared: dict = None,
                       k_max: int = 100, budget_s: float = 180.0, max_depth: int = 3):
    """The evaluation path: stop at first confirmed exposure (this
    project's own metric, unchanged). Returns (RunResult, candidates, cost)."""
    prepared = prepared or prepare(circuit)
    candidates, cost = build_candidates(circuit, front_end, prepared)
    obs = list(arm_observation(circuit, "realistic"))
    t0 = time.time()
    res = first_exposure_aligned(circuit, candidates, prepared["sc"], prepared["sources"],
                                 obs, k_max=k_max, max_depth=max_depth,
                                 on_confirmed=on_confirmed, budget_s=budget_s)
    cost["search_seconds"] = round(time.time() - t0, 2)
    return res, candidates, cost


@dataclass
class ExposedCandidate:
    """One candidate the deployed tool found a self-consistent SAT model
    for -- forced value holds under full-circuit simulation (ID-43), but
    UNLIKE evaluation there is no ground truth to further confirm against."""
    rank: int
    gate: int
    trigger_net: str
    suspected_victim_net: str
    score: float
    detail: str
    row: dict = field(default_factory=dict)


@dataclass
class ScanResult:
    candidates: list          # every ranked FeatureCandidate, as rows
    exposed: list              # list[ExposedCandidate], rank order
    n_tried: int
    cost: dict
    truncated: bool = False


def scan(circuit, front_end: str = "gsim", budget: int = 10, prepared: dict = None,
         max_depth: int = 3, budget_s: float = 180.0):
    """The deployment path (PLAN19 WS-4): no ground truth, no early stop
    on the first hit -- tries every candidate up to `budget` and collects
    EVERY self-consistent confirmation found, so a circuit with more than
    one live anomaly is not silently truncated to the first."""
    prepared = prepared or prepare(circuit)
    candidates, cost = build_candidates(circuit, front_end, prepared)
    obs = list(arm_observation(circuit, "diagnostic"))   # label-free: no exclusion

    exposed = []
    t0 = time.time()
    n_tried = 0
    truncated = False
    for rank, cand in enumerate(candidates[:budget], start=1):
        if time.time() - t0 > budget_s:
            truncated = True
            break
        n_tried = rank
        value = _rare_value(prepared["sc"], cand.t)
        verdict, model, detail = combined_objective_aligned(
            circuit, cand.t, value, prepared["sources"], obs, max_depth=max_depth)
        if verdict != SAT:
            continue
        from ..bridge.adapter import evaluate_many
        row = {circuit.nets[n]: v for n, v in model.items()}
        got = int(evaluate_many(circuit, [row])[circuit.nets[cand.t]][0])
        if got != value:
            continue
        exposed.append(ExposedCandidate(
            rank=rank, gate=cand.gate, trigger_net=circuit.nets[cand.t],
            suspected_victim_net=circuit.nets[cand.v], score=cand.score, detail=detail, row=row))

    cost["scan_seconds"] = round(time.time() - t0, 2)
    return ScanResult(candidates=candidates, exposed=exposed, n_tried=n_tried,
                      cost=cost, truncated=truncated)
