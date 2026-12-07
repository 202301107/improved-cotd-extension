# Scripts

These 20 scripts are imported by name by the final evaluation (library helpers such as `THETA` and the population loaders live in them). Names are frozen; do not rename. Most need external benchmarks (see `netlists/README.md`) and are provided as the record of the evaluation, not as an out-of-the-box demo.

| Script | Role |
|---|---|
| plan9_armg.py | arm (g): rare-net baseline |
| plan9_populations.py | loader for every evaluation population |
| int_phase8_sweep.py | guided-vs-random sweep helpers |
| plan10_methodv2.py | method-v2 definition |
| plan11_ws2_accuracy.py | localisation accuracy helpers |
| plan12_ws1_diagnostic.py | F1/F2 feature diagnostic |
| plan13_ws0_diagnostic.py | GNJ survival diagnostic |
| plan13_ws1_dev.py | development budget curves; confirmation callback |
| plan13_ws2_heldout.py | held-out evaluation; TRIT population sampler |
| plan15_ws2_trusthub.py | Trust-Hub run |
| plan15_ws3_ablation.py | ranking vs objective ablation |
| plan16_seal_heldout2.py, plan16_ws6_heldout2.py | held-out-2 sealing and evaluation |
| plan16_ws4_alignment.py | aligned objective experiment |
| plan17_seal_heldout3.py, plan17_ws2_heldout3.py | held-out-3 sealing and evaluation |
| plan19_seal_trit4.py, plan19_ws3_eval.py | TRIT-4 sealing and deployment evaluation |
| plan20_ws1_ss_pool.py, plan20_ws1_extend.py | suspicious-set pool and larger-budget extension |
