"""Structural localization of a Trojan's trigger and payload (PLAN11).

Two independent localizers, both **structure-only and label-free**:

* :mod:`~src.localize.recovery` -- a faithful reproduction of the recovery flow
  of COTD (Salmani, IEEE TIFS 2017, §V, Fig. 11), the half of that paper this
  project's original reproduction never implemented;
* :mod:`~src.localize.boundary` -- a generic "where does a suspicious signal
  merge into a genuine wire" localizer, which unlike the paper's flow produces a
  *ranked* candidate list.

Neither module may read a Trojan label or encode this platform's payload style;
both prohibitions are asserted by ``tests/test_plan11_wall.py`` rather than
trusted, because a localizer that peeks would score perfectly and mean nothing.
"""
from .boundary import Candidate, localize_boundary
from .recovery import Recovered, recover, trojan_gates

__all__ = ["Candidate", "localize_boundary", "Recovered", "recover",
           "trojan_gates"]
