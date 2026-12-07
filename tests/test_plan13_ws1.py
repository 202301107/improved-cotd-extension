"""PLAN13 WS-1: the helper functions around the six-arm evaluation, tested
without paying for a full GNJ/PODEM run per case."""
import os
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "scripts"))
import plan13_ws1_dev as m  # noqa: E402

from src.benchmarks import load_small
from src.scoap.analysis import analyze
from src.sim.scan import make_scan


def _c17():
    c = load_small("c17")
    sc = analyze(c, make_scan(c, "FS"))
    return c, sc


def test_feature_fns_agree_with_the_underlying_module():
    from src.features import expected_cc_by_level, f2_residual, levels
    from src.features.f1 import f1_primary
    c, sc = _c17()
    f1_of, f2_of = m._feature_fns(c, sc)
    net = c.net_id["16"]
    assert f1_of(net) == f1_primary(c, sc, net, cache={})
    lv = levels(c)
    exp = expected_cc_by_level(c, sc, lv)
    assert f2_of(net) == f2_residual(sc, net, lv, exp)


def test_per_vector_exposed_empty_rows_returns_empty_array():
    c, sc = _c17()
    tj = SimpleNamespace(trigger_net=c.net_id["16"], cone_net=c.net_id["16"])
    out = m._per_vector_exposed(c, tj, [])
    assert isinstance(out, np.ndarray) and len(out) == 0


def test_per_vector_exposed_matches_single_vector_metrics_sum():
    """The per-vector array this script uses for rank-finding must sum to the
    same total single_vector_metrics reports, or the two are answering
    different questions."""
    from src.eval.exposure import single_vector_metrics
    c, sc = _c17()
    tj = SimpleNamespace(trigger_net=c.net_id["16"], cone_net=c.net_id["16"])
    rows = [{"1": 1, "2": 0, "3": 1, "6": 0, "7": 1},
           {"1": 0, "2": 1, "3": 0, "6": 1, "7": 0}]
    per_vec = m._per_vector_exposed(c, tj, rows)
    total = single_vector_metrics(c, tj, rows, "realistic")["exposed"]
    assert int(per_vec.sum()) == total


def test_exposure_rate_at_counts_only_ranks_within_budget():
    s = pd.DataFrame({"x": [1, 5, 11, None, 3]})
    assert m._exposure_rate_at("x", 5, s) == 0.6    # 1, 5, 3 <= 5 (3 of 5)
    assert m._exposure_rate_at("x", 10, s) == 0.6
    assert m._exposure_rate_at("x", 11, s) == 0.8


def test_random_rate_at_averages_over_seeds():
    s = pd.DataFrame({"random_exposed_at": [[1, None, 3], [5, 5, None]]})
    # row 1: 1<=5 T, None F, 3<=5 T -> 2/3;  row 2: 5<=5 T, 5<=5 T, None F -> 2/3
    got = m._random_rate_at(5, s)
    assert abs(got - (2 / 3)) < 1e-9


def test_random_rate_at_handles_stringified_lists():
    """Defence against the eval fallback if this were ever called on a
    re-loaded CSV, where list columns come back as strings."""
    s = pd.DataFrame({"random_exposed_at": ["[1, None, 3]"]})
    got = m._random_rate_at(5, s)
    assert abs(got - (2 / 3)) < 1e-9


def test_on_confirmed_agrees_with_single_vector_metrics_over_random_rows():
    """`_on_confirmed`'s callback must answer exactly what the project's own
    established `exposed` definition would, for every row, not just by
    construction -- checked over a spread of random vectors rather than one
    hand-picked case, since c17's small size makes hand-deriving the exact
    activation condition error-prone."""
    from src.eval.exposure import single_vector_metrics
    c, sc = _c17()
    tj = SimpleNamespace(trigger_net=c.net_id["22"], cone_net=c.net_id["22"])
    cb = m._on_confirmed(c, tj)
    rng = np.random.default_rng(0)
    pis = ["1", "2", "3", "6", "7"]
    for _ in range(8):
        row = {p: int(v) for p, v in zip(pis, rng.integers(0, 2, len(pis)))}
        want = single_vector_metrics(c, tj, [row], "realistic")["exposed"] > 0
        assert cb(row) == want, row
