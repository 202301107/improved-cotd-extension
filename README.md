# Improved COTD Extension

**From Suspicion to Exposure: simulation-free ranked test generation for hardware Trojans**

A reference-free, simulation-free pipeline that takes a gate-level netlist to a confirmed exposing test vector:
COP/SCOAP rarity analysis -> rare-signal shortlist -> F2 ranking of merge-gate candidates -> aligned SAT query -> simulation confirm.
No golden circuit and no Trojan labels are read by the pipeline; labels are used only afterwards to score results.

**Authors:** Shambhavi Singh (202301107), Prasham Shah (202301252). **Supervisor:** Prof. Sreeja Rajendran.
Dhirubhai Ambani University, Gandhinagar. Course: B.Tech Minor Project 2.

Copyright (c) 2026 the authors. Submitted as coursework. All rights reserved. Third-party components retain their own licences, see [THIRD_PARTY.md](THIRD_PARTY.md).

## Deliverables

| Item | File |
|---|---|
| Final presentation | [presentation/Final_Presentation.pptx](presentation/Final_Presentation.pptx) |
| Demo video (4:20) | [demo_video/Pipeline_Demo.mp4](demo_video/Pipeline_Demo.mp4), captions [demo_video/Pipeline_Demo.srt](demo_video/Pipeline_Demo.srt) |
| Paper (8 pages, IEEE format) | [paper/Paper_IEEE.pdf](paper/Paper_IEEE.pdf), sources in [paper/source/](paper/source/) |

## Quickstart

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest                                    # shipped tests need no external data
```

**Run the pipeline (CLI demo)** on our own 64-gate circuit with an inserted combinational Trojan:

```bash
python -m src.trojanatpg.scan netlists/small/illustrative_trojan.v --front-end cop --budget 10
```

Real output (abridged; it ranks 46 candidate sites, tries 10, and every one of the 10 yields a confirmed vector):

```
=== PLAN19 scan report: illustrative_trojan ===
front end: cop   budget: 10   candidates ranked: 46   tried: 10
CONFIRMED exposing vector(s): 10
  rank 1    gate=66      trigger_net=HT0_Trg2    suspected_victim_net=HT0_OldOrg3    score=1.0000
  rank 2    gate=33      trigger_net=r2_c15      suspected_victim_net=r2_in17        score=0.9778
  ...
```

Options: `--front-end {gsim,cop,union}`, `--budget N`, `--top K`, `--json`. Timings vary by machine.
A clean report is not a proof of absence.

Other tasks:
- Regenerate the video data: `python demo_video/source/common/make_illustrative_circuit.py` then `python demo_video/source/common/run_pipeline_for_video.py`; the video itself is built by `demo_video/source/v2/build_video_v2.py` (see [demo_video/source/README.md](demo_video/source/README.md)).
- Rebuild the numbers and paper: `python paper/source/analysis/make_numbers.py`, then `python paper/source/build_paper.py` (needs `pip install -r requirements-build.txt`).

## Repository map

| Directory | Contents |
|---|---|
| `src/` | The pipeline library (parsers, simulator, SCOAP, COP, features, ranking, SAT bridge, evaluation, CLI `src/trojanatpg/scan.py`) |
| `vendor/smartatpg/` | Vendored PODEM ATPG engine, used as the unranked baseline; see THIRD_PARTY.md |
| `scripts/` | The 20 evaluation/helper scripts imported by name by the final evaluation ([scripts/README.md](scripts/README.md)) |
| `results/` | Result CSVs the paper numbers are computed from |
| `netlists/small/` | Tiny circuits (ours + ISCAS-85 c17); external benchmarks are not shipped ([netlists/README.md](netlists/README.md)) |
| `tests/` | Self-contained tests |
| `presentation/`, `demo_video/`, `paper/` | Deliverables (deck; video and paper with build sources) | |
| `docs/reports/` | Final method reports L, M, O, P, Q ([docs/reports/README.md](docs/reports/README.md)) |
| (root) | [HISTORY.md](HISTORY.md): how the project developed, stage by stage |

## Provenance of numbers

`results/*.csv` -> `paper/source/analysis/make_numbers.py` -> `paper/source/data/paper_numbers.json` -> `make_tables.py` -> `paper/source/data/paper_values.json` (+ `gen.typ`). The paper and the presentation read these values.

## Honest limits

- Combinational triggers only, under the full-scan test model; sequential Trojans are a known failure and are not covered.
- A clean run is not a proof of absence; many external Trojans cannot be exposed by any vector (unsatisfiable trigger).
- Trust-Hub, TRIT and ISCAS-89 benchmark netlists are not shipped; the large evaluation scripts need them (see netlists/README.md). Only the shipped tests and the CLI demo run out of the box.
- The shipped tests that depended on those netlists were removed; 5 test files remain.

## History

This repository is a clean, independent copy of only the submission files. The development work was done in a separate repository across many branches; [HISTORY.md](HISTORY.md) describes each stage and where its code is here. The COTD/GNJ library code is included as `src/cotd`, `src/gnj`, `src/scoap`; the reproduction drivers and their data are not part of this repository.
