"""Phase 4: improved COTD multi-round clustering, and the metric definitions."""
import os

os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pytest

from src.cotd.cotd import (SEPARATION_THRESHOLD, improved_cotd, original_cotd,
                           separation)
from src.eval.metrics import fpr, score
from src.eval.pipeline import all_configs, load_config
from src.trojan.campaign import suite_names

CONFIGS = list(all_configs())
needs_suite = pytest.mark.skipif(not suite_names(),
                                 reason="requires the tampered-circuit suite, which is not shipped")


# ------------------------------------------------------------------ formula
def test_separation_is_the_mean_pairwise_centroid_distance():
    """Paper: Separation = (|c0-c1| + |c0-c2| + |c1-c2|) / 3."""
    c = np.array([[0.0, 0.0], [3.0, 4.0], [0.0, 10.0]])
    expect = (5.0 + 10.0 + np.hypot(3.0, 6.0)) / 3.0
    assert separation(c) == pytest.approx(expect)


def test_threshold_is_the_papers_seventy():
    assert SEPARATION_THRESHOLD == 70.0
    # ... which is 50*sqrt(2), the paper's own derivation
    assert SEPARATION_THRESHOLD == pytest.approx(50 * 2 ** 0.5, rel=0.02)


# ------------------------------------------------------------- flow control
def _blobs(sizes, centres, spread=1.0, seed=0):
    rng = np.random.default_rng(seed)
    parts = [rng.normal(c, spread, size=(n, 2)) for n, c in zip(sizes, centres)]
    return np.vstack(parts)


def test_stops_after_one_round_when_clusters_overlap():
    """Separation below 70 must stop -- but still contribute that round's SS.

    The paper's s13207_C6_Tj68_FS case: separation 16.85 and "the list of
    suspicious signals is determined in only one round", yet SS is non-empty.
    """
    X = _blobs([300, 30, 30], [(1, 1), (10, 10), (12, 8)], spread=1.0)
    res = improved_cotd(X, seed=0)
    assert res.n_rounds == 1
    assert res.separations[0] < SEPARATION_THRESHOLD
    assert 0 < len(res.ss) < len(X)


def test_continues_while_clusters_are_well_separated():
    X = np.vstack([_blobs([400, 60], [(1, 1), (6, 6)], spread=1.0),
                   _blobs([40, 40], [(200, 10), (10, 200)], spread=2.0)])
    res = improved_cotd(X, seed=0)
    assert res.n_rounds >= 2
    assert res.separations[0] >= SEPARATION_THRESHOLD
    assert res.separations[-1] < SEPARATION_THRESHOLD


def test_keeps_the_cluster_closest_to_the_origin():
    X = np.vstack([_blobs([500], [(1, 1)], 0.5),
                   _blobs([40], [(150, 5)], 2.0),
                   _blobs([40], [(5, 150)], 2.0)])
    res = improved_cotd(X, seed=0)
    r0 = res.rounds[0]
    # the retained cluster's centre is the nearest to <0,0>
    assert r0.center_norms[r0.closest] == r0.center_norms.min()
    # and the two taken clusters are the far ones
    assert set(r0.taken) == set(range(3)) - {r0.closest}
    # the far points, and only those, end up suspicious
    far = np.hypot(X[:, 0], X[:, 1]) > 100
    assert set(np.flatnonzero(far)) <= set(res.ss.tolist())


def test_ss_is_sorted_unique_and_accumulated():
    X = np.vstack([_blobs([500], [(1, 1)], 0.5),
                   _blobs([80], [(30, 30)], 3.0),
                   _blobs([40], [(250, 20)], 2.0)])
    res = improved_cotd(X, seed=0)
    assert list(res.ss) == sorted(set(res.ss.tolist()))
    assert len(res.ss) == sum(r.n_taken for r in res.rounds)


def test_deterministic_under_a_fixed_seed():
    X = _blobs([400, 50, 50], [(1, 1), (120, 5), (5, 120)], 2.0)
    a = improved_cotd(X, seed=3)
    b = improved_cotd(X, seed=3)
    assert np.array_equal(a.ss, b.ss)
    assert a.separations == b.separations


def test_original_cotd_is_a_single_round():
    X = _blobs([400, 50, 50], [(1, 1), (120, 5), (5, 120)], 2.0)
    assert original_cotd(X, seed=0).n_rounds == 1


def test_degenerate_input_does_not_hang():
    assert improved_cotd(np.ones((2, 2)), seed=0).n_rounds == 0
    res = improved_cotd(np.zeros((50, 2)), seed=0)
    assert res.n_rounds == 1 and res.separations[0] == 0.0


# ----------------------------------------------------------------- metrics
def test_fpr_reproduces_the_papers_own_numbers():
    """Reverse-engineered formula, checked against Table 3 of the paper.

    s13207_C7_Tj153Seq-FS: SS-COTD 1017 signals reported at 97.1% FPR, and a
    last-round Top cluster of 151 at 14.4%.  Both fall out of
    FPR(S) = (|S| - |S and HT|) / |SS_COTD| with ~29 HT signals.
    """
    ss = set(range(1017))
    ht = set(range(29))                     # 29 HT signals, all inside SS
    assert fpr(ss, ht, 1017) == pytest.approx(0.971, abs=0.001)
    top = set(range(5)) | set(range(100, 246))     # 151 signals, 5 of them HT
    assert len(top) == 151
    assert fpr(top, ht, 1017) == pytest.approx(0.1436, abs=0.001)


def test_gnj_table2_average_reproduces_the_abstract():
    """The abstracts' 3.4% / 3.89% are the mean of the five cluster FPRs."""
    improved = [4.04, 4.23, 4.32, 2.83, 1.6]
    gnj = [2.76, 5.22, 5.97, 3.22, 2.3]
    assert sum(improved) / 5 == pytest.approx(3.4, abs=0.01)
    assert sum(gnj) / 5 == pytest.approx(3.89, abs=0.01)


def test_score_fields():
    s = score(reported={1, 2, 3, 4}, ht_signals={3, 4, 5}, total_signals=100,
              ss_cotd_size=10)
    assert s.n_reported == 4 and s.n_ht_found == 2 and s.n_false == 2
    assert s.paper_fpr == pytest.approx(0.2)
    assert s.recall == pytest.approx(2 / 3)
    assert s.precision == pytest.approx(0.5)
    assert s.classic_fpr == pytest.approx(2 / 97)
    assert s.detected and not s.complete


# ------------------------------------------------------ on the real circuits
@needs_suite
@pytest.mark.parametrize("ht,scan", CONFIGS)
def test_every_ht_signal_lands_in_the_suspicious_set(ht, scan):
    """The paper's headline claim: improved COTD does not miss an HT."""
    cfg = load_config(ht, scan)
    res = improved_cotd(cfg.X, seed=0)
    missing = cfg.ht_idx - set(res.ss.tolist())
    assert not missing, "%s-%s: %d HT signals outside SS" % (ht, scan, len(missing))


@needs_suite
@pytest.mark.parametrize("ht,scan", CONFIGS)
def test_suspicious_set_is_a_proper_subset(ht, scan):
    cfg = load_config(ht, scan)
    res = improved_cotd(cfg.X, seed=0)
    assert 0 < len(res.ss) < cfg.n_signals
    assert res.n_rounds >= 1
    # the flow must have terminated on the separation test, not the round cap
    assert res.separations[-1] < SEPARATION_THRESHOLD


@needs_suite
@pytest.mark.parametrize("ht,scan", CONFIGS)
def test_ht_signals_are_hard_to_control_and_observe(ht, scan):
    """COTD's premise: HT signals sit far from <0,0> compared with genuine ones."""
    cfg = load_config(ht, scan)
    mag = np.hypot(cfg.X[:, 0], cfg.X[:, 1])
    idx = np.fromiter(cfg.ht_idx, dtype=int)
    mask = np.ones(len(mag), bool)
    mask[idx] = False
    assert np.median(mag[idx]) > 4 * np.median(mag[mask])


@needs_suite
def test_initial_fpr_matches_the_paper():
    """Mean SS-COTD FPR should land near the paper's 98.43%."""
    vals = []
    for ht, scan in CONFIGS:
        cfg = load_config(ht, scan)
        res = improved_cotd(cfg.X, seed=0)
        vals.append(score(res.ss, cfg.ht_idx, cfg.n_signals, len(res.ss)).paper_fpr)
    assert 0.94 <= float(np.mean(vals)) <= 0.999
