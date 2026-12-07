# Development history

**This repository is a clean, independent copy of only the submission files.** All the development work (reproduction of the Improved COTD paper, the test-generation method, its evaluations, and the final paper, presentation and video) was done by Shambhavi Singh and Prasham Shah in a **separate development repository**, spread over many branches, one per stage of the work. That repository was large and unorganised (about 2,300 files, 1,400 of them generated benchmark data, plus plan documents and intermediate results), so it is not part of the submission. Everything needed to run, read and check the final pipeline is in this repository, which does not depend on the development repository in any way.

## Stages and the development branches they came from

Branches formed one chain, each starting from the previous one:

```
reproduction (separate line)
atpg-integration -> refinements -> finalization -> method -> localize -> features -> rank
   -> frontend -> cop -> cop-diagnostics -> deploy -> saturation -> ceiling -> final deliverables
(one further branch, a budget-accounting study, was paused and is not included)
```

| Development branch | Purpose | Key outcome | Where in this repository |
|---|---|---|---|
| reproduction | Reproduce Salmani's Improved COTD (K-means on SCOAP, then GNJ) | SS-COTD false-positive rate 98.29% (paper 98.43%); GNJ rate 2.03% (paper 3.40%); Trojan detected in 15 of 20 configurations | `src/cotd`, `src/gnj`, `src/scoap` (library only) |
| atpg-integration | Add a PODEM test generator, Trust-Hub and TRIT importers, evaluation arms | Guided test generation beats random 25/25 in-house; 52 third-party Trojans for validation | `vendor/smartatpg`, `src/bridge`, `src/parser` |
| refinements, finalization | Scale-up and campaign deliverables | Activation advantage survives scale | `scripts/plan9_*` |
| method | Prioritised candidate ordering behind a sealed development/held-out split | Parity with the rare-net baseline at matched budget; ordering fixes truncation loss | `scripts/plan10_methodv2.py` |
| localize | Locate the trigger structurally | Negative result (recall 10.8% against a 50% bar) | `src/localize` |
| features | F1 (fan-in rarity), F2 (depth-normalised controllability) | F2 adopted for ranking | `src/features` |
| rank | Rank candidates, then query SAT; Trust-Hub run and ablation | Ranking, not the SAT objective, is the main gain | `src/rank`, `scripts/plan13_*`, `plan15_*` |
| frontend, cop, cop-diagnostics | COP (analytic) against simulation and SCOAP; aligned objective; frozen final form | COP matches simulation at about 1% of its cost; aligned objective adopted | `src/cop`, `src/rank/aligned.py`, `scripts/plan16_*`, `plan17_*` |
| deploy | One-command scan tool and sealed evaluation | COP-primary qualifies as a default | `src/trojanatpg/scan.py`, `scripts/plan19_*` |
| saturation, ceiling | Why exposure flattens | Ceiling is mostly unsatisfiable trigger conditions | `scripts/plan20_*`, `results/plan20_*`, `results/plan21_*` |
| final deliverables | Paper, presentation, demo video | This repository | `paper/`, `presentation/`, `demo_video/` |

The development repository also marked seven configurations as frozen with tags (adversarial policy, held-out manifest, method v2, ranking, final form, COP final, deploy) so that later work could not change them; the corresponding scripts are included here unchanged.

Script and result names carry their stage ("plan16", "plan19", ...); see [scripts/README.md](scripts/README.md). Detailed write-ups of the last stages are in [docs/reports/](docs/reports/). The sealed evaluations need external benchmarks listed in [netlists/README.md](netlists/README.md); the `*seal*` scripts record how the held-out sets were fixed before any result was seen.
