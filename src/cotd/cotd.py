"""The improved COTD flow (Figure 1 of the improved-COTD paper).

Original COTD ran K-means once over all signals' ``<CC, CO>`` and called the two
clusters furthest from ``<0,0>`` the Trojan signals.  The improved version keeps
clustering:

    Signals = all circuit signals;  SS = {}
    repeat
        Clusters = KMeans(Signals, K=3)
        SS += the two clusters furthest from <0,0>
        Separation = (|c0-c1| + |c0-c2| + |c1-c2|) / 3
        if Separation < 70: stop
        Signals = the cluster closest to <0,0>
    SS is the suspicious set, handed to GNJ

The threshold of 70 comes from the paper's own derivation: COTD 2017 finds that
signals with ``CC + CO < 50`` are highly detectable, and the largest distance
between two such points is ``50 * sqrt(2) ~= 70``.  A separation above that means
the clusters are genuinely apart; below it they overlap, so further splitting
would just carve up the genuine population.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from sklearn.cluster import KMeans

SEPARATION_THRESHOLD = 70.0
K = 3
ORIGIN = np.zeros(2)


@dataclass
class Round:
    """One clustering round: what was split, how far apart, what was taken."""
    index: int
    n_signals: int
    labels: np.ndarray            # cluster label per input row of this round
    centers: np.ndarray           # (K, 2)
    center_norms: np.ndarray      # distance of each centre from <0,0>
    separation: float
    closest: int                  # label of the cluster nearest <0,0>
    taken: list                   # labels appended to SS this round
    n_taken: int
    n_kept: int
    row_index: np.ndarray         # global signal indices clustered this round
    seconds: float


@dataclass
class CotdResult:
    ss: np.ndarray                # global indices of suspicious signals
    rounds: list = field(default_factory=list)
    seconds: float = 0.0

    @property
    def n_rounds(self):
        return len(self.rounds)

    @property
    def separations(self):
        return [r.separation for r in self.rounds]


def separation(centers: np.ndarray) -> float:
    """Mean pairwise distance between cluster centroids (paper, Section 2)."""
    k = len(centers)
    tot, n = 0.0, 0
    for i in range(k):
        for j in range(i + 1, k):
            tot += float(np.linalg.norm(centers[i] - centers[j]))
            n += 1
    return tot / n if n else 0.0


def improved_cotd(X: np.ndarray, threshold: float = SEPARATION_THRESHOLD,
                  k: int = K, seed: int = 0, max_rounds: int = 25,
                  n_init: int = 10) -> CotdResult:
    """Run the improved COTD flow over an ``(n, 2)`` matrix of ``<CC, CO>``.

    Returns the suspicious-signal indices (into ``X``) and a per-round trace.
    """
    X = np.asarray(X, dtype=float)
    idx = np.arange(len(X))
    ss_parts = []
    res = CotdResult(ss=np.array([], dtype=int))
    t_all = time.time()

    for r in range(max_rounds):
        if len(idx) <= k:
            break
        t0 = time.time()
        sub = X[idx]
        km = KMeans(n_clusters=k, n_init=n_init, random_state=seed).fit(sub)
        centers = km.cluster_centers_
        norms = np.linalg.norm(centers - ORIGIN, axis=1)
        order = np.argsort(norms)              # ascending distance from <0,0>
        closest, furthest = int(order[0]), [int(v) for v in order[1:]]
        sep = separation(centers)
        take = np.isin(km.labels_, furthest)
        ss_parts.append(idx[take])
        keep = idx[~take]
        res.rounds.append(Round(
            index=r + 1, n_signals=len(idx), labels=km.labels_, centers=centers,
            center_norms=norms, separation=sep, closest=closest, taken=furthest,
            n_taken=int(take.sum()), n_kept=int(len(keep)), row_index=idx,
            seconds=time.time() - t0))
        if sep < threshold:
            break
        idx = keep

    res.ss = np.sort(np.concatenate(ss_parts)) if ss_parts \
        else np.array([], dtype=int)
    res.seconds = time.time() - t_all
    return res


def original_cotd(X: np.ndarray, k: int = K, seed: int = 0, n_init: int = 10):
    """Single-round COTD (the 2017 technique), for comparison."""
    return improved_cotd(X, threshold=float("inf"), k=k, seed=seed,
                         max_rounds=1, n_init=n_init)
