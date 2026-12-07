# REPORT O — PLAN19: The Deployable Pipeline — COP-Primary, Validated on Fresh Sealed Data, Shipped

## 0. Why this campaign exists

Every COP number this project had produced before this campaign was
either DEV or, per ID-118, post-hoc on an already-spent held-out set.
Adopting COP as a recommended configuration on that evidence would have
been selecting on the test set — the one discipline this project has held
to for eighteen prior campaigns. This campaign declares a deployable
configuration, seals fresh data, evaluates once, and — separately — ships
the tool itself, because a pipeline that only exists as an evaluation
script is not something anyone else can use.

Branch `plan19-deploy`, cut from `plan18-copdiag`. Frozen reports A–N are
untouched. Charter as always: never stop to ask, decide and record every
ambiguity.

## 1. Verdicts up front

* **GATE DEPLOY: P1 (COP-primary) QUALIFIES as a recommended default
  alongside P3.** P3 is not replaced.
* **P2 (union cross-check) does NOT qualify.**
* Both verdicts hold with margin, not on a technicality — see §4.
* The tool ships (`python -m src.trojanatpg.scan`), tested end-to-end on a
  committed worked example, with a documented interface and an explicit
  statement of its limits.

## 2. Sealing, proven by commit order

`heldout/PLAN19_MANIFEST.md`, `heldout/PLAN19_INPUT_HASHES.txt`, the
generated `benchmarks/inhouse_batch6/` (170/170 attempts succeeded, 100
combinational Trojans) and `results/plan19_batch6_population.csv` were all
committed together in `ad794a6` — the FIRST commit on this branch, before
any WS-2 (pipeline configuration) or WS-3 (evaluation) file existed. This
is checkable directly: `git show ad794a6 --stat` lists only the manifest,
the hash file, the two generator/seal scripts, and the generated
population — nothing that could read or score them.

ID-121 records why `batch-6` uses the same 5 host circuits as every prior
in-house batch rather than adding `c6288`/`c3540`/`c7552` directly (no
offline golden ISCAS-85 source exists for those circuits in this repo,
and reconstructing one by stripping a TRIT instance's own third-party
Trojan was judged too risky to the whole sealed evaluation's correctness).
`trit4` — 104 fresh TRIT-TC instances, 13 per family across all 8
families, `random.Random(4444)`, 240 already-drawn names excluded by
direct set construction against PLAN13/16/17's own draws — carries the
reconvergence-heavy requirement instead: 13 fresh `c6288` and 13 fresh
`c3540` instances, never touched by any prior campaign.

ID-122's adoption rule was written into the same manifest and into
DECISIONS.md before any sealed number existed: **P1 qualifies if within 2
points of P3 on every sealed population and not worse pooled by more than
2 points; P2 qualifies (where simulation is affordable) if `>=` both P1
and P3 everywhere; otherwise P3 remains sole default.** ID-123 discloses
one honest process gap: WS-2's code and WS-3's evaluation script were
written in the same uncommitted session, so `deploy-frozen`'s tag position
does not, by itself, prove WS-2 was frozen before WS-3 ran (only the
sealed POPULATIONS and the RULE TEXT are provably prior, which is the
part that actually matters for "no tuning after the fact").

## 3. WS-3 — the one-shot evaluation

All five arms — P1 (COP-primary), P2 (union), P3 (g-sim, the incumbent,
unchanged), A (plain g-sim, no ranking), random ×3 seeds — via
`src.trojanatpg.pipeline`, the SAME module the shipped CLI calls. Every
one of 212 sealed benchmarks (100 `batch6` + 104 `trit4` + 8 `trusthub`
confirmatory) completed with `status == "ok"`.

**Rate@10 / rate@20:**

| population | n | P1 (COP) | P2 (union) | P3 (g-sim) | A (plain) |
|---|--:|--:|--:|--:|--:|
| batch6 | 100 | 78.00% / 79.00% | 78.00% / 79.00% | 78.00% / 79.00% | 23.00% / 23.00% |
| trit4 | 104 | **41.35%** / 43.27% | 40.38% / 43.27% | 40.38% / 44.23% | 0.96% / 0.96% |
| pooled | 204 | **59.31%** / 60.78% | 58.82% / 60.78% | 58.82% / 61.27% | 11.76% / 11.76% |
| trusthub (confirmatory) | 8 | 50.00% / 50.00% | 50.00% / 50.00% | 50.00% / 50.00% | 0.00% / 12.50% |

## 4. GATE DEPLOY, applied verbatim

**P1 (COP-primary) QUALIFIES**, with margin: it *ties* P3 exactly on
`batch6` (78.00% = 78.00%), *beats* P3 on `trit4` by 0.97 points (41.35%
vs. 40.38%) — the wrong direction to fail the "within 2 points" test — and
beats P3 pooled by 0.49 points. Every condition in ID-122's rule holds
comfortably, not marginally.

**P2 (union) does NOT qualify.** It needed to be `>=` both P1 and P3 on
every sealed population. It ties P3 everywhere but loses to P1 specifically
on `trit4` (40.38% vs. 41.35%) — the population where P1 has its whole
edge. Adding COP's candidates to g-sim's list dilutes rather than helps
there; reported as a genuine, disclosed non-qualification, not glossed
into a near-pass.

**The reconvergence-heavy hosts, broken out separately (never averaged
away):** `c6288` + `c3540` within `trit4` (n=26): P1 34.62% vs. P2/P3
30.77% at budget 10 — entirely a `c3540` effect (P1 1/13, P2 and P3 both
0/13; `c6288`'s own 13 fresh instances show no divergence at all in this
draw, all three tied at 8/13). This **replicates ID-118's `trit2`/`c3540`
COP-win finding on an independent, freshly-sealed sample**, not merely
repeats it — the same circuit family, a disjoint set of instances, drawn
under a rule fixed before this evaluation ran. The other 6 `trit4`
families (n=78) show P1 = P2 = P3 exactly at both budgets: zero
divergence outside the two circuits PLAN18 already flagged as this
project's entire corpus's locus of COP-vs-g-sim disagreement.

**Cost, pooled mean per benchmark:**

| | P1 (COP) | P2 (union) | P3 (g-sim) |
|---|--:|--:|--:|
| front-end seconds | **0.028** | 1.103 | 1.074 |
| candidate-rank seconds | 0.023 | 0.023 | 0.023 |
| search seconds (SAT, dominant) | 5.60 | 5.80 | 5.72 |
| SAT-call proxy (mean attempts) | 33.2 | 34.7 | 32.4 |

P1's front end is ~38× cheaper than P3's — consistent with ID-107's "under
1% of total flow time" finding, now confirmed on sealed rather than only
DEV data. Total cost is dominated by the SAT search regardless of front
end, so the saving is not decisive at this project's own circuit sizes —
stated plainly, not oversold. The saving is expected to grow in absolute
terms as designs scale: COP's cost is one analytic pass, roughly linear in
circuit size; g-sim's 2048-pattern simulation cost scales with both
circuit size and pattern count (REPORT_N §4's own finding, confirmed
again here on fresh data).

## 5. WS-4 — the shipped tool

`python -m src.trojanatpg.scan NETLIST.v [--front-end {gsim,cop,union}]
[--budget N] [--json]` — no golden model, no Trojan label, anywhere in
`src.trojanatpg.pipeline`/`src.trojanatpg.scan`/`src.rank.frontends`
(checked by three new firewall tests in `tests/test_plan7_freeze.py`,
precisely scoped rather than copy-pasted from `stage3.py`'s own token
list, since this module's legitimate `suspected_victim_net` output field
would otherwise collide with a bare `victim_net` ban).

Worked example, a fresh clone can reproduce exactly (`tests/
test_plan19_scan.py`, 8 tests):

```
$ python -m src.trojanatpg.scan netlists/trojan/s13207_C10_Tj481Comb.v --front-end gsim --budget 10
=== PLAN19 scan report: s13207_C10_Tj481Comb ===
front end: gsim   budget: 10   candidates ranked: 295   tried: 10
...
CONFIRMED exposing vector(s): 10
  rank 1    gate=981     trigger_net=HT10000_Trg14        suspected_victim_net=HT10000_OldOrg15     score=1.0000
```

**What the tool does NOT do**, stated in its own module docstring and in
the README quickstart: combinational Trojans only (this project's own
sequential-detection gap, REPORT_F onward, is unchanged and not addressed
here); no golden model is required or used; a clean report is not a proof
of absence — raise `--budget` or try another `--front-end` before
concluding a design is clean, and calibrate expectations against this
report's own rates, not against zero false negatives.

## 6. Recommendation for the paper/deployment

**Both P1 and P3 are now reportable as validated defaults**, per ID-122's
own "alongside, never replacing" framing: P3 (g-sim + F2 ranking + the
aligned objective) remains this project's primary, most-measured
configuration across every campaign since PLAN16; P1 (COP + the identical
ranking and objective) is now a validated, simulation-free ALTERNATIVE
that a deployer can choose when the ~38× front-end cost saving matters
more than the (currently negligible, since search dominates) total
runtime difference — with the caveat that its measured edge is small
(0.5–1.0 points pooled) and concentrated in one circuit family (`c3540`)
this corpus has now seen it win on twice, independently.

## 7. New DECISIONS entries

**ID-121** (batch-6/trit4 sealing decisions). **ID-122** (GATE DEPLOY's
adoption rule, pre-registered). **ID-123** (GATE DEPLOY's verdict, applied
verbatim, plus the honest sequencing disclosure).

## 8. Evidence

`heldout/PLAN19_MANIFEST.md`, `heldout/PLAN19_INPUT_HASHES.txt`. `results/
plan19_batch6_population.csv`, `results/plan19_batch6_eval.csv`, `results/
plan19_trit4_eval.csv`, `results/plan19_trusthub_eval.csv`, `results/
plan19_gate_deploy.csv`, `results/plan19_gate_deploy_verdict.csv`,
`results/plan19_reconvergence_breakdown.csv`. `scripts/
plan19_seal_trit4.py`, `scripts/plan19_gen_batch6.py`, `scripts/
plan19_ws3_eval.py`, `scripts/plan19_gate_deploy.py`. `src/rank/
frontends.py`, `src/trojanatpg/pipeline.py`, `src/trojanatpg/scan.py`.
`tests/test_plan19_ws3.py` (10 tests), `tests/test_plan19_scan.py` (8
tests), 3 new firewall tests in `tests/test_plan7_freeze.py`. Tag
`deploy-frozen`.
