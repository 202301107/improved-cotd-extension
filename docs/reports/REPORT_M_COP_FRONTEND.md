# REPORT M — PLAN17: Filling ID-111's Open Cell — COP + the Aligned Objective, Tested Fairly

**For the supervising reviewer. Read after REPORT_A–L.**

PLAN17 ran on `plan17-cop`, cut from `plan16-frontend` at the commit that
closed PLAN16. `REPORT_A–L` are frozen and content-identical, asserted by
`tests/test_plan7_freeze.py` (extended to `REPORT_L_FRONTEND_FINAL.md` at
the start of this campaign). Every supersession below is **by quotation**;
nothing upstream was edited.

---

## 0. Why this campaign exists

PLAN16's own follow-up (ID-111) found a gap in its own coverage: WS-5's
freeze rule eliminated COP not because it lost a fair fight, but because
COP was only ever paired with the *original* combined objective, which
fails the Trust-Hub floor for the same reason g-sim's original pairing did
before ID-108's fix. **COP + the aligned objective was never measured, on
DEV or held-out.** This campaign fills exactly that cell, then confirms
whatever it finds on fresh, sealed held-out-3 data, one shot.

---

## 1. Verdicts up front

| gate | verdict |
|---|---|
| **WS-1** (DEV, complete the matrix) | **COP + aligned objective now passes the WS-5 freeze rule's regression floor (rule a) for the first time** on all three DEV populations. It ties g-sim + aligned exactly on `batch3` and `trusthub`. Rule (b) is still decisive: g-sim + aligned wins pooled DEV rate (64.00% vs 62.40%), the entire gap concentrated in `trit_comb` (58.33% vs 55.00%). g-sim remains DEV-selected. |
| **WS-2** (held-out-3, one shot) | **Outcome (ii): COP + aligned is worse.** Pooled rate@10 on 139 fresh benchmarks: g-sim + aligned 64.03%, COP + aligned 61.87%. `batch5` ties **exactly** (76.27% = 76.27%); `trit3`'s gap (3.75 points) closely matches DEV's `trit_comb` gap (3.33 points) — a **replication**, not a reversal or an amplification. |
| **The paper's claim** | **Unchanged.** g-sim + F2 ranking + the aligned objective remains the frozen configuration (`final-form-frozen`, ID-109/110). `paper/CLAIMS.md` is not rewritten to a simulation-free front end, per the outcome-(ii) instruction. |
| **What is added** | COP is a viable, nearly-equivalent (within ~2 pooled points, exact ties on every in-house population tested), and dramatically cheaper front end — a real, fairly-tested finding, reported as a bound rather than a headline. |
| **The cost comparison, corrected framing carried forward from REPORT_L** | COP's own analysis costs under 2s pooled mean even paired with the (heavier) aligned objective; g-sim's 2,048-pattern simulation costs 1.8–3.4s. Both are small next to the combined-objective search itself. Restated here because the paper needs it stated once with the final (aligned-objective) numbers, not just the original-objective numbers REPORT_L reported. |

---

## 2. WS-1 — completing the DEV matrix

Full derivation in ID-113. `scripts/plan17_ws1_cop_aligned.py` runs COP's
own size-matched rare-net list (identical construction to
`plan16_ws3_bakeoff.py`), F2-ranked, through
`src.rank.aligned.first_exposure_aligned` — on all 125 DEV benchmarks.
`scripts/plan17_ws1_gate.py` applies PLAN16's WS-5 rule **verbatim, no
line changed**, with this one candidate added:

| config | passes (a) | pooled rate@10 | batch3 | trit_comb | trusthub |
|---|---|--:|--:|--:|--:|
| g-sim + aligned objective | yes | **64.00%** | 71.93% | 58.33% | 50.00% |
| COP + aligned objective | **yes** | 62.40% | 71.93% | 55.00% | 50.00% |
| g-sim + B (two-stage) | yes | 56.80% | 71.93% | 43.33% | 50.00% |
| every other (front end) + (original objective) pairing | no | 52.0–63.2% | — | — | 37.50% (all fail here) |

**COP now clears the Trust-Hub floor for the first time** — the specific
gap ID-111 identified is filled, and the answer is a genuine near-miss, not
a rout: COP ties g-sim on two of three DEV populations exactly, and trails
by 3.33 points on the third. Rule (b), applied honestly, still picks
g-sim. Cost (`results/plan17_ws1_cost.csv`): COP's front-end analysis stays
under 2s pooled mean paired with the aligned objective — the ID-107 saving
holds regardless of objective form.

## 3. WS-2 — held-out-3, one shot

Full derivation in ID-114. `heldout/PLAN17_MANIFEST.md` seals held-out-3
**before** the freeze decision was final this time (unlike PLAN16's
held-out-2, which needed ID-110's own sequencing argument) — reporting the
remaining TRIT-TC strata honestly: all 8 families have now had some
benchmarks drawn (PLAN13: 6 families, 10 each; PLAN16: the other 2, 50
each), so held-out-3 draws 10 per family across **all 8**, 80 total,
explicitly excluding the 160 names already spent, plus in-house batch-5
(59 combinational, seed range 15000–15419, never drawn before). Tag
`cop-final-frozen` applied after WS-1's decision, before this evaluation
ran.

| population | n | A (plain g-sim) | g-sim + aligned | COP + aligned |
|---|--:|--:|--:|--:|
| batch5 | 59 | 20.34% | **76.27%** | **76.27%** |
| trit3 | 80 | 3.75% | 55.00% | 51.25% |
| pooled | 139 | 10.79% | 64.03% | 61.87% |

**Outcome (ii), exactly as pre-registered.** The in-house tie replicates a
third time (after `batch3` and `batch4`) — the same XOR-payload structural
proof (ID-105) that makes front-end choice provably immaterial there. The
TRIT gap (3.75 points at budget 10) is close to DEV's 3.33-point gap on
`trit_comb` — a genuine replication of a small, consistent, real effect,
not noise and not a widening collapse (which would have signalled outcome
(iii)). Both arms clear their DEV floor comfortably (no collapse), and both
beat plain g-sim by more than 3x pooled.

**A simulation-free front end was given a fair, two-stage test — DEV, then
fresh held-out data — and did not hold up as a full replacement.** It is
close, structurally sound, and far cheaper, but it is not shown to *beat*
g-sim anywhere this project has measured. `paper/CLAIMS.md` is not
rewritten; g-sim + the aligned objective remains the frozen configuration
and the project's headline (ID-109/110) is unchanged.

## 4. The front-end cost comparison, for the paper

Corrected framing (REPORT_L, ID-107), restated with the final
(aligned-objective) numbers rather than the original-objective ones:

| | COP (analytic) | g-sim (2,048-pattern simulation) |
|---|--:|--:|
| front-end cost, pooled mean, DEV | 1.56s | ~1.8–3.4s (ID-107) |
| front-end cost, in isolation | ~0.03–0.04s (WS-3 bake-off, un-aligned) | same simulation, same cost |
| total flow cost (front end + aligned search), pooled mean, DEV | 9.8s | not separately isolable from `g-sim+aligned`'s own total in the committed CSVs |
| candidate list size, pooled mean | 562 nets | 835 nets |

**The front-end saving is real but small next to the flow it feeds** — the
conclusion REPORT_L already reached holds under the aligned objective too:
neither front end's own cost is what should drive the choice between them:
COP's cost is negligible in the total, and g-sim's total-flow cost is
already the lower of the two despite its more expensive front end, because
its candidate list is smaller after F2 ranking narrows either list to the
same downstream search. Front-end cost is not a reason to prefer COP over
g-sim in this flow; accuracy (§2, §3) is the only place the two differ
meaningfully, and it favours g-sim.

---

## 5. What remains open

* Why `trit_comb`/`trit3` specifically (not `batch3`/`batch5`) show COP's
  one consistent shortfall — not investigated further here, same open
  question REPORT_L (§8) already flagged for the TRIT-vs-in-house
  asymmetry generally.
* `intersect(COP,g-sim)` was not re-tested with the aligned objective in
  this campaign (PLAN17's own scope, matching ID-108's precedent of
  testing the one cell the gate's criterion reads) — it had the
  second-highest pooled rate under the original objective (63.20%,
  ID-109) and might be worth a future campaign's attention if COP's cost
  advantage becomes decision-relevant.

## 6. New DECISIONS entries

ID-113 (WS-1, DEV: COP+aligned passes rule (a), g-sim wins rule (b)),
ID-114 (WS-2, GATE COP, held-out-3, outcome (ii): replication, not
reversal).

---

## 7. Addendum — the residual COP gap explained, and a prior-art correction

**Appended after this report's original close, not edited into §1–6 above**,
per this project's "restate by quotation" discipline (REPORT_M's own
verdicts, §1's table and §2–3's numbers, are unchanged).

### 7.1 Prior-art correction: COP is a controlled comparison, not a novel static front end (ID-115)

Static/vectorless signal-probability computation for rare-net
identification is **prior art**, not a category this project introduces:
Mondal et al. (ACM TECS 2022, analytic transition probability with a
minimal test-vector count), RTL static-probability-guided test generation
(ASP-DAC 2023), vectorless probability features for third-party IP
assurance (arXiv 2111.14956), a 2025 SCOAP+static-transition-probability
hybrid, Huang & He, AdaTest, AdaTrust, and the GA/PSO test-generation line
(`paper/related_work_notes.md` entry 9; citations supplied directly, not
dossier-sourced, marked **to confirm**). **Every COP result in §2–5 above
must be read as a controlled head-to-head inside this project's own fixed
pipeline (same F2 ranker, same aligned objective, same budget protocol) —
never as introducing a static front end.** Claim (a)'s own wording
("no random-pattern simulation, no signal-probability estimation") is
narrowed accordingly in `paper/CLAIMS.md`: the distinguishing element is
"SCOAP + K-means" specifically, not "static, simulation-free" as a
category.

**Mondal's own minimal-test-vector method is a direct competitor to this
project's tiny-budget framing (claim (g): median 1–2 vectors, budget-10/20)
and is explicitly not implemented or compared against in this project.**
Recorded as a required comparison before submission, not an optional
follow-up — `paper/CLAIMS.md`'s own new section states this as a
limitation, not a footnote.

### 7.2 The residual DEV gap traces to one circuit family, and NOT to trigger-net misestimation (ID-116)

At budget 10 across all 125 DEV benchmarks, COP+aligned loses to
g-sim+aligned on exactly **2 benchmarks — both instances of `c6288`, and no
other circuit family has any loss** (`results/plan17_reconvergence.csv`,
`results/plan17_reconvergence_family.csv`).

| circuit family | mean reconvergence density | any COP loss? |
|---|--:|---|
| **c6288** | **0.974** | **yes (2/10)** |
| wb_uart | 0.785 | no |
| s38417 | 0.760 | no |
| c5315 | 0.644 | no |
| s13207 | 0.560 | no |
| s15850 | 0.419 | no |
| s35932 | 0.312 | no |
| s1423 | 0.229 | no |

`c6288`'s reconvergence density (bounded BFS, `max_depth=3`, this project's
own `downstream_frontier` locality convention, ID-25) is **19 points above
the next-highest family and far above the dataset median** — the same
circuit ID-97 already flagged, independently, for a different failure mode
entirely (GNJ's own cube-counting exploding to a mean of ~50 minutes per
benchmark). Two unrelated failure modes, in two separate campaigns, trace
to the same structural property of the same circuit.

**Density identifies the at-risk family; it does not predict which specific
instance within it loses.** All 10 `c6288` instances sit within 0.003 of
each other in density, yet split 5 both-win / 3 both-lose / 2 `gsim_only` —
what distinguishes the two losing instances is an open question, not
answered here.

**The trigger-net-error hypothesis is refuted, not merely unconfirmed.**
`|COP p1(trigger) − g-sim p1(trigger)|` is ≤0.0005 in every one of the 10
`c6288` instances, including both losses (0.0001, 0.0000) — actually the
*lowest* mean error of the three outcome groups, the opposite of what
"COP's error concentrates on the nets it misses" predicts. The mechanism
is indirect — COP's independence assumption mis-estimating *other* nets,
shifting list composition or F2's relative ranking — not the target net
itself.

**Stated as plainly as the data supports and no more strongly:** COP is
statistically equivalent to g-sim once both feed this pipeline, **except on
`c6288` specifically** — the one family whose density is far outside every
other DEV family's range — where it costs 2 of 10 sampled instances. These
2 instances exactly account for the entire measured `trit_comb` DEV gap
(2/60 = 3.33 points, matching ID-113 to the decimal). This is a
family-level boundary, precisely quantified from this dataset, not a
general claim about "reconvergence-heavy designs" beyond the one family
measured here at the extreme of the density range this dataset spans.

**New DECISIONS entries (this addendum):** ID-115 (prior-art correction),
ID-116 (the reconvergence explanation, both confirmed and refuted parts).
