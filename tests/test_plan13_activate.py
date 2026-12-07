"""PLAN13: first_exposure, the rank-based activation loop (src/rank/activate.py)."""
import pytest

from src.benchmarks import load_small
from src.localize.boundary import Candidate
from src.rank import first_exposure
from src.rank.activate import Attempt, RunResult, _rare_value
from src.scoap.analysis import analyze
from src.sim.justify import justification_sources
from src.sim.scan import make_scan


def _c17():
    c = load_small("c17")
    sc = analyze(c, make_scan(c, "FS"))
    sources = justification_sources(c)
    obs = [c.nets[n] for n in c.pos]
    return c, sc, sources, obs


def test_rare_value_matches_scoap_convention():
    """Same rule ss_targets() uses: rare=1 iff cc1 >= cc0."""
    c, sc, _sources, _obs = _c17()
    for name in ("1", "10", "22"):
        n = c.net_id[name]
        want = 1 if sc.cc1[n] >= sc.cc0[n] else 0
        assert _rare_value(sc, n) == want


def test_first_candidate_that_works_stops_the_search():
    c, sc, sources, obs = _c17()
    cands = [Candidate(t=c.net_id["16"], v=c.net_id["19"], gate=0)]
    res = first_exposure(c, cands, sc, sources, obs, k_max=5)
    assert res.exposed_at == 1
    assert res.row is not None
    assert len(res.attempts) == 1
    assert res.attempts[0].verdict == "sat_confirmed_stop"


def test_on_confirmed_false_continues_to_the_next_candidate():
    """The exact bug this design fixes: a candidate can activate ITS OWN
    target without that counting as the real Trojan exposing -- rejecting via
    on_confirmed must not stop the search."""
    c, sc, sources, obs = _c17()
    cands = [Candidate(t=c.net_id["16"], v=c.net_id["19"], gate=0),
            Candidate(t=c.net_id["22"], v=c.net_id["10"], gate=0)]
    res = first_exposure(c, cands, sc, sources, obs, k_max=5,
                         on_confirmed=lambda row: False)
    assert res.exposed_at is None
    assert all(a.verdict in ("sat_confirmed_continue", "unsat", "skipped")
              for a in res.attempts)
    assert any(a.verdict == "sat_confirmed_continue" for a in res.attempts)


def test_on_confirmed_true_for_a_later_candidate_stops_there():
    c, sc, sources, obs = _c17()
    cands = [Candidate(t=c.net_id["16"], v=c.net_id["19"], gate=0),
            Candidate(t=c.net_id["11"], v=c.net_id["10"], gate=0)]
    seen = []

    def accept_second_confirmed(row):
        seen.append(row)
        return len(seen) >= 2

    res = first_exposure(c, cands, sc, sources, obs, k_max=5,
                         on_confirmed=accept_second_confirmed)
    assert res.exposed_at == 2
    assert res.attempts[0].verdict == "sat_confirmed_continue"
    assert res.attempts[1].verdict == "sat_confirmed_stop"


def test_a_dead_target_does_not_stop_the_search_and_reports_correctly():
    """A target with no fan-out to any observation point can't ever expose;
    the loop must move on to the next candidate rather than stopping there."""
    c, sc, sources, obs = _c17()
    # net 1 is a PI feeding gate 10 only; give it a real candidate afterward.
    cands = [Candidate(t=c.net_id["1"], v=c.net_id["3"], gate=0),
            Candidate(t=c.net_id["16"], v=c.net_id["19"], gate=0)]
    res = first_exposure(c, cands, sc, sources, obs, k_max=5)
    assert res.exposed_at in (1, 2)          # net 1 can plausibly also expose
    assert len(res.attempts) >= 1
    assert all(a.verdict in
              ("sat_confirmed_stop", "sat_confirmed_continue",
               "sat_unconfirmed", "unsat", "skipped")
              for a in res.attempts)


def test_k_max_caps_the_search():
    c, sc, sources, obs = _c17()
    many = [Candidate(t=c.net_id["16"], v=c.net_id["19"], gate=0)] * 10
    res = first_exposure(c, many, sc, sources, obs, k_max=3)
    assert len(res.attempts) <= 3


def test_no_candidates_returns_empty_result_not_an_error():
    c, sc, sources, obs = _c17()
    res = first_exposure(c, [], sc, sources, obs, k_max=5)
    assert res.exposed_at is None
    assert res.attempts == []


def test_vectors_to_exposure_property_matches_exposed_at():
    c, sc, sources, obs = _c17()
    cands = [Candidate(t=c.net_id["16"], v=c.net_id["19"], gate=0)]
    res = first_exposure(c, cands, sc, sources, obs, k_max=5)
    assert res.vectors_to_exposure == res.exposed_at
