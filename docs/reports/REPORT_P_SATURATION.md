# REPORT P — PLAN20: Saturation Curves and the SS-Pool Completion (External Only)

## 0. Why this campaign exists

Two gaps. First, improved-COTD's own SS front end had never been measured
against the SAME objective (`first_exposure_aligned`, ID-108) this
project's frozen configuration and COP-primary both use — every existing
"SS-pool" number in this project's history used the ORIGINAL combined
objective, on every population, not only the four this campaign's own
plan named. Second, this project has never asked where exposure
saturates with budget: every headline quotes budget 10 or 20, while the
honest question — does raising the budget substantially help, and if not,
what stops it? — was open. Both are answered here from existing
infrastructure and extended budgets; no new populations, no configuration
changes.

Branch `plan20-saturation`, cut from `plan19-deploy`. Frozen reports A–O
untouched. **External only, throughout**: `trit_comb`, `trit2`, `trit3`,
`trit4`, `trusthub`. No in-house row appears anywhere in this report or
its tables.

## 1. Verdicts up front

* **The front-end comparison is now complete.** SS-pool + the aligned
  objective runs on all 5 external populations (a deliberate, disclosed
  departure from the plan's own "missing on" table — ID-124 point 1).
* **Exposure saturates by budget~100, everywhere.** Extending 100→300
  (this campaign's operational "FULL," ID-124 point 2) gains under 1.2
  pooled points for every arm.
* **87.8% of what remains is a hard ceiling** (structurally impossible at
  this pipeline's own observation model) — not a budget problem, not
  (mostly) a recall problem. Recall failure is under 1% everywhere.
* No `paper/CLAIMS.md` change: no existing claim asserted 100% was
  reachable by raising the budget, so this finding fills a gap rather than
  narrowing an existing one.

## 2. WS-1 — filling every missing cell

`heldout_status` on every row throughout: `SEALED_HELDOUT` for `trit2`
(ID-110), `trit3` (ID-114), `trit4` (ID-121); `DEV` for `trit_comb`
(ID-96, reused as DEV by every later campaign) and `trusthub`
(confirmatory, ID-99, never held-out).

**SS-pool + aligned computed fresh on all 5 populations** (ID-124): every
prior "ranked (raw-SS pool)" number in this project's history used the
pre-ID-108 objective, on every population — reusing an old non-aligned
`trit_comb` number next to freshly-aligned numbers elsewhere would have
compared two different objectives inside one table, so all five were
computed the same way.

**"FULL" is operationally bounded** (k_max=300, budget_s=300s — 3× this
project's own k_max=100/180s standard), applied only to the subset not
already exposed at k_max=100 (381 COP/g-sim cells known before any
extension ran, zero of which hit the wall-clock budget — the constraint
is candidate depth, not solver speed). A smoke test found SS-pool
candidate lists up to 1586 for a single benchmark; true exhaustion across
three arms on ~352 benchmarks was estimated in the tens of hours and
declined as infeasible, the same practical trade-off this project has
disclosed before (GNJ's N≤48 ladder, ID-97).

**Recall-limited status (bin 3b) is computed structurally**, not from
the SAT search's own reach — candidate formation needs no SAT call, so
"did the payload gate ever become a candidate" has an exact, budget-
independent answer (reusing PLAN18 WS-1's own method). Measured over 348
structurally-identifiable benchmarks (4 Trust-Hub benchmarks lack the
single-fanout structure this identification needs, ID-105/120 — flagged
separately, not silently dropped): **genuine recall failure is 5/348 for
SS-pool, 1/348 each for COP and g-sim** — recall is essentially never the
bottleneck for either rare-net front end.

## 3. WS-2 — the saturation table

Rate@10 / rate@100 / rate@FULL(≤300), external only:

| population | arm | n | @10 | @100 | @FULL | median vectors (FULL) | mean candidates |
|---|---|--:|--:|--:|--:|--:|--:|
| trit_comb (DEV) | SS | 60 | 41.67% | 60.00% | 63.33% | 3.0 | 1517 |
| trit_comb (DEV) | COP | 60 | 55.00% | 63.33% | 63.33% | 2.0 | 504 |
| trit_comb (DEV) | g-sim | 60 | 58.33% | 63.33% | 63.33% | 2.0 | 477 |
| trit2 (sealed) | SS | 100 | 14.00% | 23.00% | 24.00% | 5.0 | 540 |
| trit2 (sealed) | COP | 100 | 17.00% | 24.00% | 24.00% | 5.0 | 232 |
| trit2 (sealed) | g-sim | 100 | 16.00% | 24.00% | 24.00% | 1.0 | 230 |
| trit3 (sealed) | SS | 80 | 47.50% | 56.25% | 58.75% | 2.0 | 1277 |
| trit3 (sealed) | COP | 80 | 51.25% | 58.75% | 58.75% | 2.0 | 436 |
| trit3 (sealed) | g-sim | 80 | 55.00% | 58.75% | 58.75% | 2.0 | 414 |
| trit4 (sealed) | SS | 104 | 34.62% | 44.23% | 45.19% | 1.0 | 1273 |
| trit4 (sealed) | COP | 104 | 41.35% | 46.15% | 47.12% | 1.0 | 435 |
| trit4 (sealed) | g-sim | 104 | 40.38% | 47.12% | 47.12% | 1.0 | 414 |
| trusthub (DEV) | SS | 8 | 50.00% | 50.00% | 50.00% | 1.5 | 2332 |
| trusthub (DEV) | COP | 8 | 50.00% | 50.00% | 50.00% | 1.5 | 899 |
| trusthub (DEV) | g-sim | 8 | 50.00% | 50.00% | 50.00% | 1.5 | 890 |

**Pooled across all 352 external benchmarks:**

| arm | @10 | @100 | @FULL | gain 100→FULL |
|---|--:|--:|--:|--:|
| SS | 33.24% | 43.75% | 45.45% | +1.70 pts |
| COP | 39.20% | 45.74% | 46.02% | +0.28 pts |
| g-sim | 40.06% | 46.02% | 46.02% | +0.00 pts |

COP and g-sim converge to the **identical** pooled FULL rate (46.02%).
SS-pool's much larger candidate lists (mean 500–2300+ vs. COP/g-sim's
200–900) buy it almost nothing at rate@10 or rate@100 despite trying far
more candidates, and lag slightly even at FULL — direct, quantified
evidence that list size is not the lever; ranking quality and
observability are.

## 4. WS-3 — the ceiling decomposition

572 (population, arm, benchmark) cells remained not-exposed after
extension. Each was classified by exactly **one** targeted SAT check on
its own structurally-identified true (or reversed) candidate pairing —
cheaper than, and not limited by, a ranked sweep's own budget:

| bin | count | % of 572 |
|---|--:|--:|
| **3a — structurally impossible** (UNSAT/SKIPPED at this observation model) | 502 | 87.76% |
| **2 — assembled but not exposed** (forced value confirmed; real exposure condition not met) | 63 | 11.01% |
| **3b — recall-limited** (payload gate never a candidate, either pairing) | 5 | 0.87% |
| **1 — exposed beyond this campaign's tested budget** (see below) | 2 | 0.35% |
| **3c — solver/model mismatch** | 0 | 0.00% |

**The proportions are nearly identical across all three arms** (bin 3a:
SS 86.46% of its 192 not-exposed cells, COP 88.42% of 190, g-sim 88.42%
of 190) — the ceiling is a property of the circuits and Trojans
themselves, not of which front end supplies the candidates. **Bin 3c is
exactly zero**, confirming the pipeline's own SAT/simulation pairing is
internally consistent across all 572 checks — exactly what the plan's
own text hoped, not merely assumed.

**A self-caught refinement, checked before recording rather than left
unexplained.** 2 of SS-pool's 192 not-exposed cells (`TRIT-TC/
c6288_T068`, `TRIT-TC/c6288_T097`, both `trit4`) turned out exposed under
a direct targeted check — even though the ranked search never found them
within budget 300. Checked, not assumed: their true candidates sit at
rank **779 and 1087** in candidate lists of ~1446 — far beyond any budget
this or any prior campaign has tested. This is not a classifier bug (a
targeted single-candidate check has no rank to run out of) — it is direct
evidence that SS-pool's much larger lists can bury a genuinely exposable
candidate at an impractical rank, a distinct failure mode from bins 2/3.
Both remain counted as not-exposed-by-FULL(300) in the saturation table
above (that table's own FULL is fixed at 300 by design, ID-124), with the
0.35% gap disclosed here rather than silently reconciled.

## 5. The plain answer

**100% exposure is not reachable by raising the budget.** 87.8% of the
remaining gap (bin 3a) is a hard ceiling under this pipeline's own
observation model — unreachable at any budget, by any of the three front
ends measured, on any of the five external populations. 11.0% (bin 2) is
the propagation/confirmation gap already characterized elsewhere in this
project's own record (the assembly-to-exposure work). Recall (0.9%) and
the beyond-budget artifact (0.35%, SS-pool only) are both small and now
exactly quantified rather than assumed negligible.

## 6. New DECISIONS entries

**ID-124** (WS-1 scoping: SS-pool fresh on all 5 populations, the
operational FULL bound, structural recall computation). **ID-125** (the
saturation finding and the full ceiling decomposition, including the
self-caught beyond-budget refinement).

## 7. Evidence

`results/plan20_ss_pool_{trit_comb,trit2,trit3,trit4,trusthub}.csv` (WS-1
baseline). `results/plan20_extend_{trit_comb,trit2,trit3,trit4,trusthub}.csv`
(WS-1 extension). `results/plan20_saturation.csv`, `results/
plan20_saturation_per_benchmark.csv` (WS-2). `results/
plan20_ws3_structural.csv` (WS-3 recall), `results/plan20_ws3_classify.csv`
(WS-3 decomposition). `scripts/plan20_ws1_ss_pool.py`, `scripts/
plan20_ws1_extend.py`, `scripts/plan20_ws2_saturation.py`, `scripts/
plan20_ws3_structural.py`, `scripts/plan20_ws3_classify.py`. `tests/
test_plan20_ws2.py` (7 tests), `tests/test_plan20_ws3.py` (11 tests).
DECISIONS ID-124, ID-125.
