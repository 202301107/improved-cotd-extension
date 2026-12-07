"""PLAN12 WS-2: the boundary localizer, redefined with F1/F2 (ID-86).

PLAN11's boundary localizer (`~src.localize.boundary`) required a merge gate's
*other* input to be **out** of SS. ID-78 found that clause is the one that
kills reachability (55.6% -> 19.0%), because the payload lifts the genuine
side's own SCOAP values into SS too. This module drops exactly that clause and
replaces "which side is trigger" with a feature contrast, exactly as ID-86
declares -- nothing here is tuned against any WS-2 result, because it was
written before WS-2 had one.

Three variants (`"f1"`, `"f2"`, `"both"`) share one candidacy rule and differ
only in the feature(s) used to orient and score each candidate. A fourth,
`base`, is not implemented here at all -- it is
`~src.localize.boundary.localize_boundary`, run unmodified, so "base" in every
WS-2 comparison table is provably the same code PLAN11 already measured.
"""
from dataclasses import dataclass

from ..circuit import is_seq
from .boundary import _percentiles


@dataclass
class FeatureCandidate:
    """One ``(trigger-side, genuine-side, merge gate)`` hypothesis, feature-scored."""
    t: int
    v: int
    gate: int
    t_name: str = ""
    v_name: str = ""
    f1_t: float = None
    f1_v: float = None
    f2_t: float = None
    f2_v: float = None
    score: float = 0.0

    def as_row(self):
        return dict(t=self.t, v=self.v, gate=self.gate, t_name=self.t_name,
                    v_name=self.v_name, f1_t=self.f1_t, f1_v=self.f1_v,
                    f2_t=self.f2_t, f2_v=self.f2_v, score=round(self.score, 6))


def _continues_into_genuine_logic(circuit, net):
    """Not a dead end -- ID-76's fix, reused as-is (a primary output, or it
    drives at least one gate)."""
    return net in circuit.pos or bool(circuit.fanout(net))


def _candidate_gates(circuit, ss):
    """Every gate with >=1 SS input and a non-dead-end output (ID-86 clauses 1-2)."""
    for gi, g in enumerate(circuit.gates):
        ins = list(dict.fromkeys(g.data_ins))
        if len(ins) < 2:
            continue
        if not any(n in ss for n in ins):
            continue
        if not _continues_into_genuine_logic(circuit, g.out):
            continue
        yield gi, g, ins


def localize_feature_boundary(circuit, ss, f1_of, f2_of, variant="f1", k=None):
    """Rank every SS-touching merge by F1 and/or F2 contrast (ID-86).

    ``f1_of``/``f2_of`` are callables ``net -> float | None`` (typically
    `functools.partial` over `src.features.f1.f1_primary` /
    `src.features.f2.f2_residual` with the circuit's SCOAP/level/expected
    already bound, so this function stays feature-agnostic and only orders
    what it is given). ``variant`` is ``"f1"``, ``"f2"`` or ``"both"``.

    Nets where the relevant feature is ``None`` (an empty neighbourhood, or a
    level with no fitted expected value) cannot be compared and are skipped --
    exactly the same "not comparable" treatment WS-1 gave the diagnostic.
    """
    if variant not in ("f1", "f2", "both"):
        raise ValueError("variant must be 'f1', 'f2' or 'both'")

    raw = []
    for gi, g, ins in _candidate_gates(circuit, ss):
        f1v = {n: f1_of(n) for n in ins} if variant in ("f1", "both") else {}
        f2v = {n: f2_of(n) for n in ins} if variant in ("f2", "both") else {}
        for a in ins:
            for b in ins:
                if a == b:
                    continue
                if variant == "f1":
                    fa, fb = f1v[a], f1v[b]
                    if fa is None or fb is None or fa <= fb:
                        continue
                    contrast = fa - fb
                elif variant == "f2":
                    fa, fb = f2v[a], f2v[b]
                    if fa is None or fb is None or fa <= fb:
                        continue
                    contrast = fa - fb
                else:
                    fa1, fb1 = f1v[a], f1v[b]
                    fa2, fb2 = f2v[a], f2v[b]
                    if None in (fa1, fb1, fa2, fb2):
                        continue
                    if not (fa1 > fb1 and fa2 > fb2):
                        continue
                    contrast = None       # combined below, needs the pool
                raw.append(dict(gate=gi, t=a, v=b,
                                f1_t=f1v.get(a), f1_v=f1v.get(b),
                                f2_t=f2v.get(a), f2_v=f2v.get(b),
                                contrast=contrast))

    if not raw:
        return []

    if variant == "both":
        c1 = [r["f1_t"] - r["f1_v"] for r in raw]
        c2 = [r["f2_t"] - r["f2_v"] for r in raw]
        p1, p2 = _percentiles(c1), _percentiles(c2)
        scores = [(p1[i] + p2[i]) / 2.0 for i in range(len(raw))]
    else:
        contrasts = [r["contrast"] for r in raw]
        scores = _percentiles(contrasts)

    cands = [FeatureCandidate(t=r["t"], v=r["v"], gate=r["gate"],
                              t_name=circuit.nets[r["t"]],
                              v_name=circuit.nets[r["v"]],
                              f1_t=r["f1_t"], f1_v=r["f1_v"],
                              f2_t=r["f2_t"], f2_v=r["f2_v"], score=s)
             for r, s in zip(raw, scores)]
    cands.sort(key=lambda c: (-c.score, c.t, c.v, c.gate))
    return cands[:k] if k else cands
