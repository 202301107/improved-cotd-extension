"""Phase 5: Gradual-N-Justification (Algorithm 1 of the GNJ paper)."""
import os

os.environ.setdefault("OMP_NUM_THREADS", "4")

import numpy as np
import pytest
from sklearn.cluster import KMeans

from src.cotd.cotd import improved_cotd
from src.eval.metrics import score
from src.eval.pipeline import load_config
from src.gnj.gnj import (CLUSTER_NAMES, G_DEFAULT, N_CLUSTERS, N_DEFAULT,
                         R_DEFAULT, gnj, inertia, order_clusters,
                         rare_reference, ratios_for_nets, signal_targets, trend)
from src.sim.justify import CubeCounter, Justifier, justification_sources
from src.trojan.campaign import suite_names

needs_suite = pytest.mark.skipif(not suite_names(),
                                 reason="requires the tampered-circuit suite, which is not shipped")


# ----------------------------------------------------------------- features
def test_trend_matches_hand_regression():
    """[mean, slope, intercept] of y against its index."""
    y = np.array([[1.0, 2.0, 3.0, 4.0]])
    t = trend(y)[0]
    assert t[0] == pytest.approx(2.5)
    assert t[1] == pytest.approx(1.0)          # perfectly linear, unit step
    assert t[2] == pytest.approx(1.0)          # value at x = 0
    flat = trend(np.array([[0.7, 0.7, 0.7, 0.7]]))[0]
    assert flat[0] == pytest.approx(0.7) and flat[1] == pytest.approx(0.0)


def test_rare_reference_is_one_over_effort():
    """RareSig = [1/N, 1/(N+G), ..., 1/(N+(R-1)G)] with N=G=R=4."""
    seq = np.array([1 / 4, 1 / 8, 1 / 12, 1 / 16])
    ref = rare_reference(N_DEFAULT, G_DEFAULT, R_DEFAULT)
    assert ref == pytest.approx(trend(seq)[0])
    assert ref[0] == pytest.approx(0.13021, abs=1e-4)   # mean
    assert ref[1] < 0, "a rare signal's ratio must fall with effort"


def test_inertia_equals_single_cluster_kmeans():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(200, 3))
    km = KMeans(n_clusters=1, n_init=1, random_state=0).fit(X)
    assert inertia(X) == pytest.approx(km.inertia_, rel=1e-9)
    assert inertia(np.zeros((10, 3))) == 0.0
    assert inertia(np.empty((0, 3))) == 0.0


def test_order_clusters_ranks_by_distance_to_reference():
    ref = np.array([0.13, -0.06, 0.22])
    cent = np.array([[1.0, 0.0, 1.0], [0.13, -0.06, 0.22], [0.5, 0.0, 0.5]])
    order, d = order_clusters(np.zeros(3, int), cent, ref)
    assert order == [1, 2, 0]
    assert d[1] == pytest.approx(0.0)


def test_effort_ladder_is_the_papers():
    """N=G=R=4 gives {4,8,12,16}, then {20,24,28,32}, then {36,40,44,48}."""
    n = N_DEFAULT
    ladders = []
    for _ in range(3):
        ladders.append([n + i * G_DEFAULT for i in range(R_DEFAULT)])
        n = n + R_DEFAULT * G_DEFAULT
    assert ladders == [[4, 8, 12, 16], [20, 24, 28, 32], [36, 40, 44, 48]]


# ------------------------------------------------------------------- ratios
class _FakeCounter:
    """Counts straight from a table, to test the ratio arithmetic alone."""

    def __init__(self, table):
        self.table = table

    def counts(self, net, value, m):
        return min(m, self.table[net][value])


def test_ratio_is_the_symmetric_imbalance():
    # net 0: one cube for '1', unlimited for '0'  -> exactly RareSig
    # net 1: plenty either way                    -> ratio 1 at every effort
    # net 2: nothing justifies '1'                -> maximally imbalanced
    tab = {0: {0: 10 ** 6, 1: 1}, 1: {0: 10 ** 6, 1: 10 ** 6}, 2: {0: 10 ** 6, 1: 0}}
    r, n, empty = ratios_for_nets(_FakeCounter(tab), [0, 1, 2], [4, 8, 12, 16])
    assert r[0] == pytest.approx([1 / 4, 1 / 8, 1 / 12, 1 / 16])
    assert r[1] == pytest.approx([1, 1, 1, 1])
    assert r[2] == pytest.approx([0, 0, 0, 0])
    assert n == 2 * (4 + 8 + 12 + 16) * 3
    assert list(empty) == [False, False, True]
    # ... and net 0's trend is the reference itself
    assert trend(r[0:1])[0] == pytest.approx(rare_reference(4, 4, 4))


def test_empty_polarity_policies():
    """The three ways to score a polarity that cannot be justified (T12)."""
    tab = {0: {0: 10 ** 6, 1: 0}}
    efforts = [4, 8, 12, 16]
    z, _, m = ratios_for_nets(_FakeCounter(tab), [0], efforts, empty="zero")
    assert list(z[0]) == [0, 0, 0, 0] and m[0]
    rc, _, _ = ratios_for_nets(_FakeCounter(tab), [0], efforts, empty="reciprocal")
    assert rc[0] == pytest.approx([1 / 5, 1 / 9, 1 / 13, 1 / 17])


def test_trend_regressor_can_be_the_raw_efforts():
    """The Phase 11 ablation: regress against N, N+G, ... instead of 0..R-1."""
    y = np.array([[0.25, 0.125, 1 / 12, 1 / 16]])
    by_index = trend(y)[0]
    by_effort = trend(y, [4, 8, 12, 16])[0]
    assert by_index[0] == pytest.approx(by_effort[0])          # same mean
    # slope rescales by exactly the effort step G
    assert by_index[1] == pytest.approx(by_effort[1] * 4)
    assert rare_reference(4, 4, 4, [4, 8, 12, 16])[1] == pytest.approx(by_effort[1])


def test_signal_targets_maps_pins_to_their_driving_net():
    from src.benchmarks import load_small
    c = load_small("c17")
    keys = c.signals()
    idx = [i for i, k in enumerate(keys) if k[0] == "pin"][:5]
    tg = signal_targets(c, keys, idx)
    for j, i in enumerate(idx):
        _, gi, p = keys[i]
        assert tg[j] == c.gates[gi].ins[p]
    net_idx = [i for i, k in enumerate(keys) if k[0] == "net"][:5]
    assert list(signal_targets(c, keys, net_idx)) == [keys[i][1] for i in net_idx]


# ------------------------------------------------------------- the algorithm
@needs_suite
def test_gnj_isolates_a_planted_rare_signal():
    """End-to-end on s35932, where the HT cone has a single 1-justification."""
    cfg = load_config("s35932_C7_Tj1025Seq", "FS")
    res = improved_cotd(cfg.X, seed=0)
    g = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    top = set(g.clusters[0].tolist())
    assert top & cfg.ht_idx, "HT signals must reach the Top cluster"
    # and the Top cluster is essentially pure
    s = score(g.clusters[0], cfg.ht_idx, cfg.n_signals, len(res.ss))
    assert s.precision > 0.5


@needs_suite
@pytest.mark.parametrize("scan", ["FS", "PS"])
def test_ht_survives_into_top_or_high_cluster(scan):
    """The plan's Phase 5 acceptance check, on one FS and one PS circuit."""
    cfg = load_config("s35932_C7_Tj1025Seq", scan)
    res = improved_cotd(cfg.X, seed=0)
    g = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    top_high = set(g.clusters[0].tolist()) | set(g.clusters[1].tolist())
    assert top_high & cfg.ht_idx


@needs_suite
@pytest.mark.parametrize("ht,scan", [("s35932_C7_Tj1025Seq", "FS"),
                                     ("s13207_C7_Tj582Seq", "FS"),
                                     ("wb_uart_C7_Tj2387Seq", "PS")])
def test_fpr_drops_by_an_order_of_magnitude(ht, scan):
    """The plan's acceptance criterion for GNJ."""
    cfg = load_config(ht, scan)
    res = improved_cotd(cfg.X, seed=0)
    ss0 = len(res.ss)
    before = score(res.ss, cfg.ht_idx, cfg.n_signals, ss0).paper_fpr
    g = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    after = np.mean([score(c, cfg.ht_idx, cfg.n_signals, ss0).paper_fpr
                     for c in g.clusters])
    assert before > 0.9
    assert after < before / 10, "%s-%s: %.3f -> %.3f" % (ht, scan, before, after)


@needs_suite
@pytest.mark.parametrize("ht,scan", [("s13207_C7_Tj582Seq", "FS"),
                                     ("s35932_C6_Tj1739Seq", "PS")])
def test_last_round_clusters_partition_the_previous_set(ht, scan):
    """Table 3's five cluster sizes sum to SS of the last round (GNJ Fig. 3)."""
    cfg = load_config(ht, scan)
    res = improved_cotd(cfg.X, seed=0)
    g = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    union = np.concatenate(g.clusters) if any(len(c) for c in g.clusters) \
        else np.array([], dtype=int)
    last = g.ss_history[-1]
    assert len(union) == len(last)
    assert set(union.tolist()) == set(last.tolist())
    assert len(g.clusters) == N_CLUSTERS
    assert len(CLUSTER_NAMES) == N_CLUSTERS


@needs_suite
@pytest.mark.parametrize("ht,scan", [("s13207_C6_Tj882Seq", "FS"),
                                     ("s38417_C6_Tj4039Seq", "FS")])
def test_rounds_shrink_the_suspicious_set(ht, scan):
    cfg = load_config(ht, scan)
    res = improved_cotd(cfg.X, seed=0)
    g = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    sizes = [len(h) for h in g.ss_history]
    assert sizes == sorted(sizes, reverse=True), sizes
    assert sizes[-1] < sizes[0] / 2
    assert 2 <= g.n_rounds <= 8, "paper observes 2-5 rounds"
    # the effort grows by R*G between rounds
    for a, b in zip(g.rounds, g.rounds[1:]):
        assert b.N == a.N + R_DEFAULT * G_DEFAULT


@needs_suite
def test_gnj_is_deterministic():
    cfg = load_config("s13207_C6_Tj882Seq", "FS")
    res = improved_cotd(cfg.X, seed=0)
    a = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    b = gnj(cfg.circuit, res.ss, cfg.keys, seed=0)
    assert [len(c) for c in a.clusters] == [len(c) for c in b.clusters]
    assert all(np.array_equal(x, y) for x, y in zip(a.clusters, b.clusters))


@needs_suite
def test_cube_counter_reuses_work_across_rounds():
    cfg = load_config("s13207_C6_Tj882Seq", "FS")
    res = improved_cotd(cfg.X, seed=0)
    cc = CubeCounter(Justifier(cfg.circuit,
                               justification_sources(cfg.circuit), seed=0))
    g = gnj(cfg.circuit, res.ss, cfg.keys, seed=0, cache=cc)
    total_asked = sum(len(r.efforts) * 2 * r.n_ss for r in g.rounds)
    assert cc.n_enumerations < total_asked, "caching must save work"
