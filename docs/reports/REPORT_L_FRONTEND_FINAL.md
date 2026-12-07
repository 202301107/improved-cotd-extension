# REPORT L — PLAN16: Metric Unification, the Front-End Bake-Off, and the Final Method Form

**For the supervising reviewer. Read after REPORT_A–K.**

PLAN16 ran on `plan16-frontend`, cut from `plan13-rank` at the commit that
closed PLAN15. `REPORT_A–K` are frozen and content-identical, asserted by
`tests/test_plan7_freeze.py` (extended to `REPORT_K_TRUSTHUB_ABLATION.md` at
the start of this campaign). Every supersession below is **by quotation**;
nothing upstream was edited.

---

## 0. Why this campaign exists

Four open items from PLAN15's close, resolved in one campaign, in order:

1. **We optimize one exposure definition and are graded by another.**
   Trust-Hub's stricter polarity-aware/quiescent-forcing definition rejected
   vectors the generic objective considered exposures (ID-103). Until one
   definition is used everywhere, no cross-population comparison is sound.
2. **B vs D is unresolved.** Ranking-only (B) tied D on batch3, lost on
   `trit_comb`, won on Trust-Hub — pooled numbers conflated three different
   stories and no significance test had been run.
3. **We may have been screening on the wrong static measure.** SCOAP
   measures test-generation *effort*; the rare-net paradigm's own front end
   measures *probability*, empirically. COP (Brglez 1984) computes
   probability *analytically*. The 2.5x aiming gap this project has
   attributed to "static vs. simulation" (ID-74) might be a wrong-measure
   artifact, not evidence against static analysis as such.
4. **The front-end cost argument in prior reports was weak** and needed
   either confirming or correcting.

---

## 1. Verdicts up front

| gate | verdict |
|---|---|
| **GATE M1** (WS-1, the exposure-definition re-score) | **Passes vacuously.** For all 117 in-house/TRIT-comb benchmarks, the generic and strict definitions are *provably* the same computation (an XOR-payload algebra fact, not an approximation) — there was never an "old" number to re-score. Trust-Hub's 8 rows already used the strict definition (ID-100). |
| **WS-2** (paired significance, no new compute) | Mixed, reported plainly: REPORT_K's sharpest single number (Trust-Hub "B beats D") had **zero statistical power** (1 discordant pair, p=1.0). PLAN13's own headline screen comparison (fairness beats the raw-SS pool) is **confirmed for the first time**, pooled p=0.000977. |
| **The front-end bake-off** (WS-3) | **COP matches g-sim's exposure rate to the decimal on every population**, at ~1% of g-sim's cost. SCOAP-SS — this project's own screen — captures the true trigger on only 83.2% of benchmarks; g-sim and COP both reach 100.0%, zero exceptions. |
| **GATE M2** (WS-4, objective alignment) | **ADOPTED.** A label-free objective variant that tries the ranked candidate itself as its own victim closes the Trust-Hub gap exactly (37.5% → 50.0%, tying B) and strictly improves `trit_comb` (53.3% → 58.3%), without regressing batch3 or any case the original objective already solved. |
| **WS-5** (the freeze) | **g-sim + F2 ranking + the aligned objective.** Every combined-objective configuration that was not aligned — regardless of front end, including the pooled-runner-up `intersect(COP,g-sim)` — fails the pre-registered per-population floor on Trust-Hub alone. |
| **GATE M3** (WS-6, held-out-2, one shot) | **Outcome (i): confirmed.** 158 fresh benchmarks, none touched by WS-1–5. Pooled rate@10: plain g-sim 9.5%, runner-up 39.9%, frozen configuration **40.5%** — beats plain g-sim by a wide margin and matches-or-beats the runner-up everywhere, zero exceptions. |
| **The cost claim** | Corrected. COP's own analysis is 60–100x faster than g-sim's simulation in isolation, but that saving is under 1% of total flow time, which the SAT search dominates. "Static is cheaper, therefore better" is retracted as a load-bearing claim. |

---

## 2. WS-1 — the exposure-definition re-score: GATE M1 passes because there was nothing to re-score

Full detail in ID-105. The short version: this project's own combinational
Trojans and TRIT's own generator both build the payload as a **single XOR
gate**, `victim = trigger XOR orig`, with the trigger net fanning out to
**exactly that one gate** — checked on all 117 in-house/TRIT-comb
benchmarks, zero exceptions, by walking `circuit.fanout()` directly, not by
sampling. That structure makes `trigger=0 => victim=orig` an algebraic
identity, not an empirical fact that could have come out otherwise —
verified anyway, on all 117, zero mismatches. Combined with confirmed
rare=1 polarity (`P(trigger=1) < 1%` under random simulation, every sampled
benchmark) and an empty HT-flop exclusion set (no combinational Trojan has
one), the "generic" (force-trigger) and "strict" (force-injection-to-
quiescent) exposure definitions compute the **identical boolean** on every
vector, on every one of these 117 benchmarks. Trust-Hub's 8 rows were never
scored under the generic definition to begin with (ID-100).

**GATE M1 therefore passes vacuously**: no benchmark this project has ever
reported was scored under a definition that later turned out to be wrong.
The opening worry — comparing across populations under inconsistent scoring
— was real in principle and stays correctly closed off going forward: any
future front end or objective is checked against this same equivalence
argument before its numbers are trusted, never assumed clean by analogy.

## 3. WS-2 — paired significance: one prior claim didn't survive, one long-standing one now does

Exact McNemar (`scipy.stats.binomtest` on discordant pairs) on three
comparisons, read entirely from committed CSVs (ID-106). The uncomfortable
result, stated as plainly as the favourable ones: **REPORT_K's own
headline number — "on Trust-Hub, B beats D, 50.0% vs 37.5%" — rests on
exactly one discordant pair out of 8 benchmarks, p=1.0.** Not wrong as a
description of those 8 benchmarks; not evidence of a general pattern
either. `batch3`'s B/D tie has zero discordant pairs (the same equivalence
§2 proves), so its own p=1.0 is the absence of a comparison, not a null
result. Pooled B-vs-D is not significant at either budget.

What *is* solid: **ranked (raw-SS pool) vs plain arm(g)** is the
best-powered comparison in the project (p<0.001 on batch3, trit_comb,
pooled — even Trust-Hub's tiny sample is one-sided, 3 discordant pairs, all
favouring the ranker). And **PLAN13's own headline screen comparison — arm
(g)+ranker beating the raw-SS pool — is statistically confirmed for the
first time**: pooled p=0.000977 at budget 10, with **every discordant pair
across all 125 benchmarks favouring the fairness arm, none favouring the
raw-SS pool.**

## 4. The front-end bake-off — COP closes the gap this project attributed to the wrong cause

Full table and the correlation diagnostic in ID-107.
`src/cop/analysis.py` implements COP (Brglez 1984) in one forward
topological pass, reusing this project's own `Circuit.comb_order()` and
`COMB_CELLS` truth tables — no simulation. `θ_COP` is set by matching
g-sim's own list SIZE on each circuit, declared before any benchmark's
outcome was read; verified exact (zero size mismatch) on all 125
benchmarks.

Fed through the identical ranker and (pre-alignment) combined objective as
PLAN15's own arm D, pooled rate@10:

| front end | list size | trigger capture | rate@10 |
|---|--:|--:|--:|
| SCOAP-SS (improved-COTD) | 2839 | — | 52.0% |
| g-sim | 835 | 100.0% | 60.8% |
| **COP** | 562 | 100.0% | **60.8%** |
| intersect(COP, g-sim) | 509 | 100.0% | 63.2% |
| union(COP, g-sim) | 615 | 100.0% | 60.8% |

**COP matches g-sim's rate to the reported decimal, on every population,
not just pooled.** The 2.5x aiming gap this project attributed to
"static analysis vs. simulation" (ID-74) is a **SCOAP-vs-probability** gap,
not a static-vs-dynamic one. **Trigger capture is the sharpest single
number**: g-sim and COP both reach 100.0% on all 125 benchmarks, zero
exceptions; SCOAP-based improved-COTD's own suspicious set reaches only
83.2% — misses the true trigger outright on roughly one benchmark in six,
something neither probability-based measure ever does in this data. The
Spearman correlation between COP's analytic probability and g-sim's
empirical one is high everywhere (pooled mean 0.93, never below 0.84 on any
single benchmark) — COP's textbook limitation (it does not track
reconvergent-fanout correlation, demonstrated directly on a toy circuit in
`tests/test_plan16_cop.py`) costs little on these circuits' actual rare-net
rankings.

**The cost claim, corrected.** COP's own analysis costs a mean of 0.032s
versus g-sim's 1.8–3.4s — a genuine 60–100x speedup in isolation. But the
combined-objective search that follows costs 4.7–8.9s per benchmark across
front ends, so the front-end saving is under 1% of total flow time.
**"Static analysis is cheaper, therefore better" is retracted as a
load-bearing claim** — true in isolation, irrelevant to the flow this
project measures. What genuinely does cost more: SCOAP-SS's candidate list
is 1.5–4x larger than g-sim's or COP's on every population, which is why
its SAT-call count and flow time are the highest of the five front ends.

## 5. GATE M2 — the aligned objective, adopted

Full derivation in ID-108. `combined_objective` never tries inverting the
ranked candidate itself — its search starts one gate downstream by
construction (`downstream_frontier`'s own BFS). §2's equivalence proof
implies that, for an XOR-payload Trojan, testing the candidate's own bit
against its complement computes the strict-equivalent condition directly.
`src/rank/aligned.py` adds `combined_objective_aligned` — tries the
candidate first, then the same downstream frontier the original searches —
without editing `src.trojanatpg.stage3` at all, so every prior campaign's
exact reproducibility is untouched.

| population | B | D (original) | D′ (aligned) |
|---|--:|--:|--:|
| batch3 | 71.93% | 71.93% | 71.93% |
| trit_comb | 43.33% | 53.33% | **58.33%** |
| trusthub | 50.00% | 37.50% | **50.00%** |
| pooled | 56.80% | 60.80% | **64.00%** |

D′ ≥ B on every population and D′ > B strictly on trit_comb and pooled —
PLAN16's own pre-registered criterion, met exactly. **GATE M2: ADOPTED.**
D′ is never worse than the original D anywhere this campaign measured — a
pure improvement, not a trade-off. (Scope note, recorded in ID-108: this
campaign tests the alignment on g-sim's own candidate population only, the
one comparison GATE M2's criterion reads, not a full 5-front-end × 4-arm
sweep — disclosed, not silently narrowed.)

## 6. WS-5 — the freeze

Full table in ID-109. PLAN16's own selection rule, mechanically applied:
(a) no regression below `g-sim+B` on any DEV population at budget 10; (b)
highest DEV pooled rate@10 among survivors; (c) tie-break toward
simpler/cheaper. **Rule (a) does the real work**: every combined-objective
configuration that was not aligned caps at 37.5% on Trust-Hub, below the
50.0% floor — this eliminates five of seven candidates on one population
alone, including `intersect(COP,g-sim)`, which had the second-highest
*pooled* rate (63.2%) and would have been chosen under a pooled-only rule.
SCOAP-SS fails rule (a) on all three populations, not only Trust-Hub.

**FROZEN: g-sim + F2 ranking (`rank-frozen`) + the aligned combined
objective.** Runner-up: the same front end and ranking with the two-stage
objective (no SAT query at all) — simpler, cheaper, 7.2 points lower
pooled. Tagged `final-form-frozen`.

## 7. GATE M3 — held-out-2, confirmed

Full table in ID-110. `heldout/PLAN16_MANIFEST.md` declares held-out-2
before either component existed on disk: in-house batch-4 (ID-51 policy,
seed range 13000–13419, never drawn before) and a stratified TRIT-comb draw
from `c2670`/`c3540` — the two TRIT-TC families PLAN13's own sample never
touched at all, zero overlap by construction. 158 benchmarks, run once,
`status == "ok"` throughout.

| population | n | A (plain g-sim) | B (runner-up) | frozen |
|---|--:|--:|--:|--:|
| batch4 | 58 | 25.86% | 82.76% | 82.76% |
| trit2 | 100 | 0.00% | 15.00% | **16.00%** |
| pooled | 158 | 9.49% | 39.87% | **40.51%** |

**Outcome (i): confirmed.** The frozen configuration beats plain g-sim by a
wide margin on every population and matches-or-beats the runner-up
everywhere, at both budgets 10 and 20, with zero exceptions. batch-4
reproduces §2's own equivalence exactly (B ties the aligned objective at
82.76%, the identical structure found on batch-3, now shown on a disjoint
fresh population). `trit2` — drawn from families never sampled before — is
where the aligned objective's own contribution shows on fresh data (16.0%
vs. B's 15.0% at budget 10). No re-run, no reselection: the frozen
configuration was not revisited regardless of how this landed.

---

## 8. What remains open

* Why `combined_objective_aligned` still fails two of the three original
  Trust-Hub near-misses (`s38417t100`, `rs232t1200`) even trying the
  candidate itself — not chased past ID-108's own diagnosis. A future
  campaign could test relaxed `max_depth` or SAT model resampling.
* A full front-end × objective cross-product (COP+aligned,
  `intersect(COP,g-sim)`+aligned, etc.) was not run — ID-108's disclosed
  scope decision. Given COP already tracks g-sim almost exactly as a front
  end (§4), the marginal value is expected to be low, but this is an
  expectation, not a measurement.
* `trit_comb`/`trit2`'s smaller aligned-objective margin relative to
  batch3/batch4's exact ties suggests TRIT's own generator introduces some
  structural variation this project's platform does not — not investigated
  further here.

## 9. New DECISIONS entries

ID-105 (the exposure-definition equivalence proof, GATE M1), ID-106 (paired
significance, including the unsupported Trust-Hub claim and the newly-
confirmed screen comparison), ID-107 (the front-end bake-off, COP, the
corrected cost claim), ID-108 (the aligned objective and GATE M2), ID-109
(the freeze, WS-5), ID-110 (GATE M3, held-out-2, outcome (i)).
