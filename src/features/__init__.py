"""Label-free structural/SCOAP features for trigger localization (PLAN12).

Two independent features, both pre-declared in DECISIONS.md ID-80 before this
module's diagnostic (`scripts/plan12_ws1_diagnostic.py`) was written or run:

* :mod:`~src.features.f1` -- fan-in neighborhood rarity: how rare, on average,
  are the signals a net's driving logic depends on;
* :mod:`~src.features.f2` -- depth-normalised controllability: how much more
  controllable a net's driving signal is than *typical* nets at the same
  logic depth.

Neither module may read a Trojan label or name a cell type / this platform's
payload tags; both prohibitions are asserted by `tests/test_plan12_wall.py`.
"""
from .f1 import fanin_neighborhood, fanout_neighborhood, neighborhood_stats
from .f2 import expected_cc_by_level, f2_residual, hop_distance_to_po, levels

__all__ = ["fanin_neighborhood", "fanout_neighborhood", "neighborhood_stats",
           "expected_cc_by_level", "f2_residual", "hop_distance_to_po", "levels"]
