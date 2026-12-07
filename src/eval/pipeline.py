"""Shared plumbing for running the full flow on one HT-inserted configuration."""
from __future__ import annotations

import os

os.environ.setdefault("OMP_NUM_THREADS", "4")   # silence sklearn's MKL warning

from dataclasses import dataclass

import numpy as np

from ..cotd.cotd import improved_cotd
from ..scoap.analysis import analyze
from ..sim.scan import make_scan
from ..trojan.campaign import load_tampered, suite_names
from ..trojan.platform import ht_signal_set
from ..trojan.platform import load as load_tj


@dataclass
class Config:
    """One row of the paper's Table 3: an HT-inserted circuit in one scan style."""
    ht: str
    scan: str
    circuit: object
    trojan: object
    keys: list                    # signal keys, in Circuit.signals() order
    X: np.ndarray                 # (n, 2) of <CC, CO>
    ht_idx: set                   # indices of ground-truth HT signals
    ht_net_idx: set               # ... restricted to HT *nets* (paper-like)
    scoap: object

    @property
    def label(self):
        return "%s-%s" % (self.ht, self.scan)

    @property
    def n_signals(self):
        return len(self.keys)


def load_config(ht_name: str, scan: str = "FS", ratio: float = 0.5,
                seed: int = 0) -> Config:
    tj = load_tj(ht_name)
    c = load_tampered(ht_name)
    sc = analyze(c, make_scan(c, scan, ratio, seed))
    keys, X = sc.signal_values()
    pos = {k: i for i, k in enumerate(keys)}
    gt = ht_signal_set(c)
    ht_idx = {pos[k] for k in gt if k in pos}
    ht_net_idx = {pos[k] for k in gt if k[0] == "net" and k in pos}
    return Config(ht=ht_name, scan=scan, circuit=c, trojan=tj, keys=keys, X=X,
                  ht_idx=ht_idx, ht_net_idx=ht_net_idx, scoap=sc)


def all_configs(scans=("FS", "PS"), kind="Seq"):
    for name in suite_names(kind):
        for s in scans:
            yield name, s


def run_cotd(cfg: Config, seed: int = 0):
    return improved_cotd(cfg.X, seed=seed)
