# REPORT Q — PLAN21: Decomposing the Ceiling — Activation vs. Observability, and the Test-Point Recommendation

## 0. Why this campaign exists, and what it corrects

PLAN20's ceiling analysis (REPORT_P) classified 572 external not-exposed
cells with ONE joint SAT query per cell: "force the target to its rare
value AND make a difference visible at a realistic observation point."
That conflates two genuinely different questions — can the trigger fire
at all, and can its effect be seen — into a single UNSAT/SAT verdict.
This campaign separates them, and corrects a real error PLAN20's own
prose (and REPORT_P's own language) made along the way: **stating "the
trigger fires" for cells where the joint query actually succeeded via a
different, incidental net, not the real trigger.**

Branch `plan21-ceiling`, cut from `plan20-saturation`. Frozen reports A–P
untouched. External only, combinational only, no pipeline configuration
change. Ground-truth labels are read only by this campaign's own
analyst-side diagnostic scripts (`plan21_ws1_activation.py`,
`plan21_ws2_trace.py`, `plan21_ws3_testpoints.py`) — never fed back into
`src.trojanatpg.pipeline` or any of the label-firewalled modules.

## 1. Verdicts up front

* **The plan's own prediction ("much of bin 3a is observability-limited")
  is refuted, not confirmed.** Of 502 bin-3a cells: **412 (82.1%) are
  genuinely un-activatable** (3a_dead); only **90 (17.9%)** are
  observability-limited (3a_obs).
* **A second, more significant correction: 27 of PLAN20's bin-2 cells (43%
  of that bin) never had their real trigger activate at all.** PLAN20's
  own joint query succeeded through a reversed, incidental target; the
  real ground-truth trigger for those 9 benchmarks is dead. Bin 2 splits
  into 2a (36, genuine activation-succeeds-propagation-fails) and 2b (27,
  really belongs with the dead ceiling).
* **The corrected headline: of 572 not-exposed cells, 126 (22.0%) are
  genuinely rescuable by better observability; 439 (76.8%) are a hard
  ceiling no test point could ever fix.**
* Two more bugs were self-caught while building the corruption trace
  (WS-2) — an active-low polarity error and a payload-gate masking case —
  both fixed with unit-test regressions before any population number was
  trusted.
* The test-point ranking and DFT curve (WS-3) both check out exactly:
  adding every last-alive net rescues 100% of the genuinely rescuable set,
  by construction.

## 2. WS-1 — activation-only decomposition, and the self-caught target error

**What was tested.** `src.sim.justify.SatOracle.conjunction_model` (the
same oracle this project's own HT-validity check and
`int_phase13b_certificates.py`'s dead-trigger certificates already use)
asked, for every one of PLAN20's 502 bin-3a cells and 63 bin-2 cells: "is
`target = value` satisfiable at all, with no observation requirement?"

**The correction, found before trusting any number.** PLAN21's own
instruction says "the ground-truth trigger," unconditionally. The first
implementation instead reused PLAN20's own `target` resolution
(`trigger_id` when `direction_ok and true_formed`, else the REVERSED
`victim_id`). Checked directly: 27 of 150 activatable-unexposed cells
(18%) used the reversed target. Corrected to always target the real
`trigger_id`.

**The corrected split:**

| | count | % |
|---|--:|--:|
| bin 3a → **3a_dead** (genuinely un-activatable) | 412 | 82.1% of 502 |
| bin 3a → **3a_obs** (activatable; joint failure was pure observability) | 90 | 17.9% of 502 |
| bin 2 → **2a_assembled_not_exposed** (real activation confirmed) | 36 | 57.1% of 63 |
| bin 2 → **2b_real_trigger_dead** (joint query succeeded via the reversed pairing; real trigger dead) | 27 | 42.9% of 63 |

2b spans exactly **9 distinct benchmarks** (each appearing under 3 arms).
For these, PLAN20's own "assembled" label was never true of the real
Trojan — an ordinary, unrelated net happened to satisfy the joint query's
generic observability condition, the same incidental-exposure mechanism
ID-119's WS-1 already found on the exposure side (`c6288_T087`/`T072`).

Dead triggers carry a certificate (`minimal_witness`, reused verbatim
from `int_phase13b_certificates.py`) wherever the bounded search finds
one; not every dead trigger yields one, reported honestly rather than
forced.

**The corrected headline, out of PLAN20's 572 not-exposed cells:**

| | count | % of 572 |
|---|--:|--:|
| **Rescuable by observability** (2a + 3a_obs) | **126** | 22.0% |
| **Hard ceiling** (2b + 3a_dead) | **439** | 76.8% |
| Untouched by this workstream (beyond-budget=2, recall=5, mismatch=0) | 7 | 1.2% |

## 3. WS-2 — corruption-death tracing, and two more self-caught bugs

For each of the 126 rescuable cells, `evaluate_many` runs the natural
machine (v1, the activation vector as found) and the good machine (v0,
the SAME vector with the trigger forced to its own inactive value) —
exactly the comparison `_per_vector_exposed`/`_per_vector_exposed_trusthub`
already use project-wide, applied here to trace nets rather than only a
boolean hit.

**Bug 1: the good machine must force the trigger's OWN inactive polarity,
not a hardcoded 0.** The first version copied `_per_vector_exposed`'s own
`force={trigger: 0}`, safe there only because this project's own
in-house/TRIT platform always activates at 1. Two Trust-Hub benchmarks in
THIS population (`rs232t1200`, `rs232t1400`) activate at **0** (ID-100)
— forcing the same value the vector already set made v0 == v1
everywhere, silently reporting zero alive nets. Caught by exactly that
anomaly, fixed to force `1 - trigger_active_value`, pinned with a unit
test on a hand-built active-low circuit before re-running anything.

**Bug 2 (a real outcome, not a bug, once found): the corruption can be
masked AT THE PAYLOAD GATE ITSELF.** After the polarity fix, the SAME two
benchmarks still showed zero alive nets. Traced by hand: their payload
gate is `OR(trigger, victim)`, and the found activation vector happens to
set `victim = 1` — `OR(x, 1) = 1` regardless of the trigger, so no
difference exists even one hop from the payload gate's own output, for
THIS ONE vector. Recorded explicitly (`blocked_at_payload_gate`, with the
masking gate's type and the masking input's value), pinned with two more
unit tests on a hand-built OR-payload circuit. A different activation
vector (or the same trigger activated a different way) might not be
masked — outside this single-vector trace's own scope, stated as such.

**Final trace, deduplicated to 42 distinct Trojans** (all 3 arms trace to
IDENTICAL last-alive nets per benchmark, checked: 0/42 disagree —
counting all 126 rows would triple-count every Trojan):

| | count |
|---|--:|
| Masked at the payload gate itself (unrescuable, this vector) | 2 |
| Has ≥1 last-alive net, reachable observation point exists | 40 |

All 40 rescuable Trojans have a **finite** hop-distance to some realistic
observation point (0/40 unreachable).

## 4. WS-3 — the test-point recommendation

Test points are ranked **per circuit family** (a hardware property of the
circuit, not of any one population draw) by greedy maximum coverage: at
each step, the net rescuing the most still-unrescued Trojans on that
circuit is added.

**Correctness check: PASSES.** Adding every last-alive net that ever
appears rescues exactly **40/40** (100%) of the rescuable set — by
construction, checked rather than assumed.

**The DFT curve, pooled over all 42 Trojans** (the 2 masked cases cap the
theoretical ceiling at 40/42 = 95.24%):

| K | rescued | rate |
|--:|--:|--:|
| 0 | 0 | 0.00% |
| 1 | 8 | 19.05% |
| 3 | 18 | 42.86% |
| 5 | 27 | 64.29% |
| 10 | 38 | 90.48% |

At only 10 test points, pooled exposure of the rescuable set is within 5
points of its own theoretical ceiling.

**Per-circuit K needed for 80%/95% rescue:**

| circuit | Trojans | K for 80% | K for 95% | distinct nets |
|---|--:|--:|--:|--:|
| c2670 | 12 | 10 | 12 | 12 |
| c3540 | 7 | 6 | 7 | 7 |
| c5315 | 8 | 6 | 7 | 7 |
| s13207 | 4 | 4 | 4 | 4 |
| s1423 | 7 | 6 | 7 | 7 |
| s35932 | 1 | 1 | 1 | 1 |
| s38417 | 1 | 1 | 1 | 1 |

**Cost, stated plainly.** Every test point in this ranking is a real
hardware addition — an observation tap or a scan cell — not a free gain.
This is a cost/benefit curve a designer trades against area and routing,
not a claim that observability should simply be maximized, and not a
recommendation to insert all of them.

## 5. The corrected language, replacing the earlier conflation

**REPORT_P's own bin-3a framing ("87.8% is a hard ceiling... structurally
impossible") was correct in its bottom line but did not distinguish
activation from observability — this report supplies exactly that
distinction and finds the earlier number's SPIRIT confirmed, with a more
precise breakdown**: what REPORT_P called "structurally impossible" (bin
3a, the joint query's own UNSAT) is now known to be 82.1% genuinely
un-activatable and 17.9% activation-succeeds-but-unobservable — both
still "not exposed by this method," but for different reasons, one fixable
by hardware, one not fixable at all. Separately, and independent of
REPORT_P: **the earlier language calling PLAN20's bin 2 "activation
succeeds, propagation fails" was WRONG for 27 of its 63 cells** — those
9 benchmarks' real triggers never activate; what actually happened is an
unrelated net's own rare value coincidentally satisfying a generic joint
query. This report states plainly, everywhere it applies: *the trigger
activating* and *the joint query finding a satisfying assignment* are not
the same claim, and this campaign is the first to have actually tested
the former directly rather than inferred it from the latter.

## 6. New DECISIONS entries

**ID-126** (WS-1: the 3a_dead/3a_obs split; the self-caught reversed-
target correction splitting bin 2 into 2a/2b). **ID-127** (WS-2/WS-3: the
active-low polarity bug and the payload-gate-masking case, both
self-caught with unit-test regressions; the corruption trace; the
test-point ranking and DFT curve).

## 7. `paper/CLAIMS.md` update

The ceiling is now known to be **predominantly an activation ceiling**
(82% of the joint-query failures, plus the reclassified 2b cells), **not
predominantly an observability ceiling** — the opposite of what this
plan's own pre-registered prediction expected. The test-point
recommendation (§4) is added as a genuine, quantified design-for-trust
contribution: a DFT curve and a per-circuit test-point ranking that no
prior paper in this project's dossier produces. See `paper/CLAIMS.md`'s
"PLAN21 addition."

## 8. Evidence

`results/plan21_ws1_activation.csv` (565 rows), `results/
plan21_activation_vectors.json`. `results/plan21_ws2_trace.csv` (126
rows). `results/plan21_testpoint_ranking.csv`, `results/
plan21_dft_curve.csv`, `results/plan21_testpoint_thresholds.csv`,
`results/plan21_ws3_correctness_check.csv`. `scripts/
plan21_ws1_activation.py`, `scripts/plan21_ws2_trace.py`, `scripts/
plan21_ws3_testpoints.py`. `tests/test_plan21_ws1.py` (8 tests), `tests/
test_plan21_ws2.py` (9 tests, including 2 hand-built-circuit bug
regressions), `tests/test_plan21_ws3.py` (12 tests). DECISIONS ID-126,
ID-127.
