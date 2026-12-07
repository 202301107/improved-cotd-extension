"""PLAN13: rank-based activation at tiny budgets.

The one piece of new pipeline logic this campaign needs: given a ranked
candidate list (from `src.localize.feature_boundary.localize_feature_boundary`,
unmodified) and the existing stage-3 combined objective
(`src.trojanatpg.stage3.combined_objective`), try candidates in rank order and
stop at the first one whose activation is confirmed by simulation.

Label-free and style-firewalled exactly like `src.localize`/`src.features`:
`sources` and `observation` are supplied by the caller (the same arm-agnostic
contract `combined_objective` already uses), so this module never learns which
net is the Trojan's.
"""
from .activate import first_exposure

__all__ = ["first_exposure"]
