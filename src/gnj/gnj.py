"""Gradual-N-Justification, Algorithm 1 of the GNJ paper (TVLSI 30(4), 2022).

GNJ is a post-processor for any technique that reports a list of suspicious
signals.  It re-examines each one by *justification*: how many distinct input
patterns set it to 0, and how many set it to 1, at a growing effort ``M``.  An HT
trigger is highly imbalanced -- almost every input combination drives it to its
inactive state and very few to its active one -- so its ratio
``min(|P0|/|P1|, |P1|/|P0|)`` stays low and *falls* as the effort grows, while a
genuine signal's ratio sits at 1 and stays there.

Algorithm 1, verbatim::

     1  Set N, G, R
     2  while True
     3    for sig in SS
     4      M <- N
     5      for i := 0 to R
     6        P0 <- Perform M 0-Justification
     7        P1 <- Perform M 1-Justification
     8        ratio <- min(|P0|/|P1|, |P1|/|P0|)
     9        Signal{sig}.append(ratio)
    10        M <- M+G
    13    for sig in SS
    14      Trend{sig} <- [Mean, Slope, Intercept] of Signal{sig}
    19    TotalInertia <- K-Means(Trend, n_cluster=1)
    20    RareSig <- [1/N, 1/(N+G), ..., 1/(N+(R-1)G)]
    24    Ref <- [Mean, Slope, Intercept] of RareSig
    25    (Clusters, Centroids) <- K-Means(Trend, n_cluster=5)
    26    OC <- OrderedCluster(Clusters, Centroids, Ref)
    27    if TotalInertia > 1
    28      SS <- Pop(OC)
    29      Inertia <- K-Means(SS, n_cluster=1)
    30      while Inertia < 1
    31        SS <- SS + Pop(OC)
    34      N <- N + R*G
    36    else
    37      (T, H, M, F, L) <- OC;  break
    41  return (T, H, M, F, L)

With ``N = G = R = 4`` the effort ladder is {4,8,12,16}, then {20,24,28,32},
then {36,40,44,48} -- the sweeps the GNJ paper's Figures 4-5 plot.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
from sklearn.cluster import KMeans

from ..sim.justify import CubeCounter, Justifier, justification_sources

N_DEFAULT = G_DEFAULT = R_DEFAULT = 4
N_CLUSTERS = 5
INERTIA_THRESHOLD = 1.0
CLUSTER_NAMES = ("Top", "High", "Moderate", "Fair", "Low")


def trend(y: np.ndarray, x=None) -> np.ndarray:
    """``[mean, slope, intercept]`` of each row of ``y`` regressed against ``x``.

    ``x`` defaults to the *index* 0..R-1 rather than the raw effort values,
    which keeps the feature comparable across rounds where N changes from 4 to
    20 to 36; the reference sequence is regressed the same way, so the
    comparison in `order_clusters` stays consistent (DECISIONS.md T11).
    Passing the efforts themselves is the alternative ablated in Phase 11.
    """
    y = np.atleast_2d(np.asarray(y, dtype=float))
    n = y.shape[1]
    x = np.arange(n, dtype=float) if x is None else np.asarray(x, dtype=float)
    xm, ym = x.mean(), y.mean(axis=1)
    sxx = ((x - xm) ** 2).sum()
    sxy = ((x - xm) * (y - ym[:, None])).sum(axis=1)
    slope = sxy / sxx if sxx else np.zeros(len(y))
    return np.column_stack([ym, slope, ym - slope * xm])


def inertia(X: np.ndarray) -> float:
    """K-means inertia with one cluster: the sum of squared distances to the mean.

    Identical to ``KMeans(n_clusters=1).fit(X).inertia_`` and much cheaper.
    """
    X = np.asarray(X, dtype=float)
    if len(X) == 0:
        return 0.0
    return float(((X - X.mean(axis=0)) ** 2).sum())


def rare_reference(n: int, g: int, r: int, x=None) -> np.ndarray:
    """``Ref`` -- the trend of a maximally rare signal (Algorithm 1 lines 20-24).

    ``RareSig = [1/N, 1/(N+G), ...]``: one lone pattern drives the signal to its
    active value while every one of the M attempts finds a different pattern for
    the inactive value.
    """
    seq = np.array([1.0 / (n + i * g) for i in range(r)])
    return trend(seq, x)[0]


def order_clusters(labels: np.ndarray, centroids: np.ndarray, ref: np.ndarray):
    """Cluster labels ordered by centroid distance to the rare-signal reference."""
    d = np.linalg.norm(centroids - ref[None, :], axis=1)
    return [int(i) for i in np.argsort(d)], d


@dataclass
class GnjRound:
    index: int
    n_ss: int
    N: int
    efforts: list
    total_inertia: float
    ref: np.ndarray
    centroids: np.ndarray = None
    order: list = None
    cluster_sizes: list = None
    next_ss: np.ndarray = None
    next_inertia: float = 0.0
    n_popped: int = 0
    final: bool = False
    seconds: float = 0.0
    justify_seconds: float = 0.0
    t0_seconds: float = 0.0        # time spent on 0-justification
    t1_seconds: float = 0.0        # ... and on 1-justification
    per_effort: list = field(default_factory=list)   # (M, t0, t1) per effort step
    n_justifications: int = 0


@dataclass
class GnjResult:
    clusters: list = field(default_factory=list)     # 5 arrays, Top..Low
    rounds: list = field(default_factory=list)
    seconds: float = 0.0
    ss_history: list = field(default_factory=list)   # SS at the start of each round

    @property
    def n_rounds(self):
        return len(self.rounds)

    def named(self):
        return dict(zip(CLUSTER_NAMES, self.clusters))


def signal_targets(circuit, keys, indices):
    """Net whose justification characterises each signal.

    A net stands for itself; a cell input pin stands for the net driving it, so
    the two share a justification profile -- which is also what a per-pin
    testability report would show.
    """
    out = np.empty(len(indices), dtype=np.int64)
    for j, i in enumerate(indices):
        k = keys[i]
        out[j] = k[1] if k[0] == "net" else circuit.gates[k[1]].ins[k[2]]
    return out


EMPTY_POLICIES = ("zero", "reciprocal", "exclude")


def ratios_for_nets(cache: CubeCounter, nets, efforts, timing=None,
                    empty="zero"):
    """``ratio[net, effort] = min(|P0|/|P1|, |P1|/|P0|)``.

    Algorithm 1 line 8 divides by ``|P1|`` and tacitly assumes both counts are
    non-zero.  ``empty`` selects what to do when one is 0 (DECISIONS.md T12):

    * ``"zero"`` (default) -- ratio 0, the maximally imbalanced value;
    * ``"reciprocal"`` -- ``1/(M+1)``, i.e. "rarer than one pattern in M",
      which keeps such a signal on the same decaying curve as ``RareSig``;
    * ``"exclude"`` -- flag the signal so the caller can drop it.

    Returns ``(ratios, n_justifications, empty_mask)``.
    """
    out = np.zeros((len(nets), len(efforts)))
    empty_mask = np.zeros(len(nets), dtype=bool)
    n_just = 0
    for e, m in enumerate(efforts):
        t0 = time.time()
        c0 = [cache.counts(int(n), 0, m) for n in nets]
        t_zero = time.time() - t0
        t0 = time.time()
        c1 = [cache.counts(int(n), 1, m) for n in nets]
        t_one = time.time() - t0
        for i, (a, b) in enumerate(zip(c0, c1)):
            if a == 0 or b == 0:
                empty_mask[i] = True
                out[i, e] = 0.0 if empty == "zero" else 1.0 / (m + 1)
            else:
                out[i, e] = min(a / b, b / a)
        n_just += 2 * m * len(nets)
        if timing is not None:
            timing.append((m, t_zero, t_one))
    return out, n_just, empty_mask


def gnj(circuit, ss_indices, keys, n: int = N_DEFAULT, g: int = G_DEFAULT,
        r: int = R_DEFAULT, seed: int = 0, max_rounds: int = 8,
        inertia_threshold: float = INERTIA_THRESHOLD, n_clusters: int = N_CLUSTERS,
        cache: CubeCounter = None, verbose: bool = False,
        regressor: str = "index", scale: str = "none",
        empty: str = "zero") -> GnjResult:
    """Run GNJ over a suspicious set, returning the Top..Low clusters.

    ``regressor``, ``scale`` and ``empty`` are the three interpretation choices
    Algorithm 1 leaves open; the defaults are the ones argued for in
    DECISIONS.md T11, T12 and V23, and the alternatives are ablated in Phase 11.

    * ``regressor``: ``"index"`` regresses the ratio sequence against 0..R-1,
      ``"effort"`` against the raw efforts N, N+G, ...
    * ``scale``: ``"none"`` clusters the raw ``[mean, slope, intercept]``;
      ``"cluster"`` standardises them for the K-means and the distance-to-Ref
      ordering only.  The termination test stays on raw inertia either way --
      standardising it too would make the threshold of 1 vacuous, since
      standardised inertia is ~3*|SS| by construction.
    * ``empty``: what an unjustifiable polarity contributes (see
      `ratios_for_nets`).
    """
    if regressor not in ("index", "effort"):
        raise ValueError("regressor must be 'index' or 'effort'")
    if scale not in ("none", "cluster"):
        raise ValueError("scale must be 'none' or 'cluster'")
    if empty not in EMPTY_POLICIES:
        raise ValueError("empty must be one of %s" % (EMPTY_POLICIES,))
    justifier = Justifier(circuit, justification_sources(circuit), seed=seed)
    cache = cache or CubeCounter(justifier)
    ss = np.asarray(sorted(ss_indices), dtype=int)
    res = GnjResult()
    t_all = time.time()

    for rd in range(max_rounds):
        t_round = time.time()
        res.ss_history.append(ss.copy())
        efforts = [n + i * g for i in range(r)]

        # Signals sharing a net share a justification profile; compute once.
        targets = signal_targets(circuit, keys, ss)
        uniq, inv = np.unique(targets, return_inverse=True)
        timing = []
        t_j = time.time()
        rat_u, n_just, empty_u = ratios_for_nets(cache, uniq, efforts, timing,
                                                 empty=empty)
        t_just = time.time() - t_j
        ratios = rat_u[inv]
        is_empty = empty_u[inv]

        xs = None if regressor == "index" else efforts
        T = trend(ratios, xs)
        tot = inertia(T)
        ref = rare_reference(n, g, r, xs)

        if empty == "exclude" and is_empty.any() and (~is_empty).sum() > n_clusters:
            keep = ~is_empty
            ss, T, ratios = ss[keep], T[keep], ratios[keep]
            tot = inertia(T)
        rec = GnjRound(index=rd + 1, n_ss=len(ss), N=n, efforts=list(efforts),
                       total_inertia=tot, ref=ref, justify_seconds=t_just,
                       t0_seconds=sum(t[1] for t in timing),
                       t1_seconds=sum(t[2] for t in timing),
                       per_effort=timing, n_justifications=n_just)

        k = min(n_clusters, len(np.unique(T, axis=0)))
        if k < 2 or len(ss) <= n_clusters:
            rec.final = True
            rec.seconds = time.time() - t_round
            res.rounds.append(rec)
            res.clusters = _pad([ss], n_clusters)
            break

        if scale == "cluster":
            mu, sd = T.mean(axis=0), T.std(axis=0)
            sd[sd == 0] = 1.0
            Tc, refc = (T - mu) / sd, (ref - mu) / sd
        else:
            Tc, refc = T, ref
        km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(Tc)
        order, _ = order_clusters(km.labels_, km.cluster_centers_, refc)
        groups = [ss[km.labels_ == lbl] for lbl in order]
        rec.centroids = km.cluster_centers_
        rec.order = order
        rec.cluster_sizes = [len(x) for x in groups]

        if tot > inertia_threshold:
            # Take the cohort nearest the rare-signal reference, growing it
            # until it is itself heterogeneous enough (Algorithm 1, lines 28-33).
            pos, taken = 0, []
            while pos < len(groups):
                taken.append(groups[pos])
                pos += 1
                cur = np.concatenate(taken)
                if inertia(T[np.isin(ss, cur)]) >= inertia_threshold:
                    break
            nxt = np.sort(np.concatenate(taken))
            rec.n_popped = pos
            rec.next_ss = nxt
            rec.next_inertia = inertia(T[np.isin(ss, nxt)])
            rec.seconds = time.time() - t_round
            res.rounds.append(rec)
            if verbose:
                print("   GNJ round %d: |SS|=%d inertia=%.2f -> %d (%.2f), N=%d"
                      % (rd + 1, len(ss), tot, len(nxt), rec.next_inertia, n))
            if len(nxt) == len(ss):
                res.clusters = _pad(groups, n_clusters)   # no progress; stop
                break
            ss = nxt
            n = n + r * g
        else:
            rec.final = True
            rec.seconds = time.time() - t_round
            res.rounds.append(rec)
            res.clusters = _pad(groups, n_clusters)
            if verbose:
                print("   GNJ round %d: |SS|=%d inertia=%.2f <= %.1f -> final %s"
                      % (rd + 1, len(ss), tot, inertia_threshold,
                         [len(x) for x in groups]))
            break
    else:
        res.clusters = _pad([ss], n_clusters)

    res.seconds = time.time() - t_all
    return res


def _pad(groups, k):
    groups = list(groups)[:k]
    while len(groups) < k:
        groups.append(np.array([], dtype=int))
    return groups
