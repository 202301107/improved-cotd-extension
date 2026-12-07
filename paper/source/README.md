# Paper sources

IEEE-format paper typeset with Typst (`ieee.typ` is the `charged-ieee` template, MIT-0). Rebuild: `pip install -r requirements-build.txt`, then `python paper/source/build_paper.py` (writes `../Paper_IEEE.pdf`).
Numbers: `analysis/make_numbers.py` reads `results/*.csv` and `data/*.csv`, writes `data/paper_numbers.json`; `analysis/make_tables.py` writes `gen.typ` and `data/paper_values.json`.
`experiments/cop_native.py` and `experiments/timing_budget10.py` produced the post hoc CSVs in `data/`; they need the external benchmarks listed in `netlists/README.md`.
