"""Detection metrics, defined exactly as the papers report them.

The papers never write the FPR formula down; it was reverse-engineered from
Table 3 of the improved-COTD paper and Table II of the GNJ paper and verified
against their own headline numbers (DECISIONS.md V8):

    FPR(S) = ( |S| - |S and HT| ) / |SS_COTD|

i.e. the share of the *initial* suspicious set that is still a false positive
after a reported set ``S`` has been produced.  With ``S = SS_COTD`` this gives
the ~98% the papers quote for plain COTD; with ``S`` a last-round GNJ cluster it
gives the few-percent numbers of their final columns.  The average of the five
last-round cluster FPRs reproduces the abstracts' "3.4%" and "3.89%" exactly.

Standard classification rates are computed alongside, since the paper's FPR is
not the textbook one.
"""
from __future__ import annotations

from dataclasses import dataclass


def fpr(reported, ht_signals, ss_cotd_size: int) -> float:
    """The paper's FPR for a reported set, as a fraction."""
    if not ss_cotd_size:
        return 0.0
    rep = set(reported)
    return (len(rep) - len(rep & set(ht_signals))) / float(ss_cotd_size)


@dataclass
class Score:
    n_reported: int
    n_ht: int                 # ground-truth HT signals in the whole circuit
    n_ht_found: int           # ... how many are in the reported set
    n_false: int
    paper_fpr: float          # (|S| - |S and HT|) / |SS_COTD|
    recall: float             # |S and HT| / |HT|          (true positive rate)
    precision: float          # |S and HT| / |S|
    classic_fpr: float        # |S \ HT| / |non-HT signals|
    detected: bool            # at least one HT signal reported
    complete: bool            # every HT signal reported

    def as_row(self):
        return dict(reported=self.n_reported, ht_found=self.n_ht_found,
                    ht_total=self.n_ht, false_pos=self.n_false,
                    fpr=round(100 * self.paper_fpr, 2),
                    recall=round(100 * self.recall, 2),
                    precision=round(100 * self.precision, 2),
                    classic_fpr=round(100 * self.classic_fpr, 4),
                    detected=self.detected, complete=self.complete)


def score(reported, ht_signals, total_signals: int, ss_cotd_size: int) -> Score:
    rep, ht = set(reported), set(ht_signals)
    hit = rep & ht
    n_neg = max(1, total_signals - len(ht))
    return Score(
        n_reported=len(rep), n_ht=len(ht), n_ht_found=len(hit),
        n_false=len(rep) - len(hit),
        paper_fpr=fpr(rep, ht, ss_cotd_size),
        recall=len(hit) / len(ht) if ht else 0.0,
        precision=len(hit) / len(rep) if rep else 0.0,
        classic_fpr=(len(rep) - len(hit)) / n_neg,
        detected=bool(hit), complete=bool(ht) and hit == ht,
    )
