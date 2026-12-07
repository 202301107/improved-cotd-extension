"""COP (src/cop/analysis.py): the analytic signal-probability front end
PLAN16's bake-off compares against SCOAP and g-sim. Hand-checked against
independently-computed probabilities on tiny circuits, including the one
property that defines COP's known limitation: it ignores reconvergent
fanout correlation (a net ANDed with its own complement is always 0, but
COP -- assuming independence -- reports 0.25).
"""
import pytest

from src.circuit import Circuit
from src.cop.analysis import controllability, rarity


def _circuit(gtype, n_ins=2):
    c = Circuit(name="toy")
    ins = [c.add_net(n) for n in "ab"[:n_ins]]
    out = c.add_net("y")
    c.pis = list(ins)
    c.add_gate(gtype, "g1", ins, out)
    c.pos = [out]
    return c.index(), out


@pytest.mark.parametrize("gtype,expected", [
    ("AND", 0.25), ("NAND", 0.75), ("OR", 0.75), ("NOR", 0.25),
    ("XOR", 0.5), ("XNOR", 0.5), ("ANDNOT", 0.25), ("ORNOT", 0.75),
])
def test_two_input_gates_from_independent_pis(gtype, expected):
    c, out = _circuit(gtype)
    p1 = controllability(c)
    assert p1[out] == pytest.approx(expected)


def test_not_of_a_pi():
    c = Circuit(name="toy")
    a = c.add_net("a")
    y = c.add_net("y")
    c.pis = [a]
    c.add_gate("NOT", "g1", [a], y)
    c.pos = [y]
    c = c.index()
    p1 = controllability(c)
    assert p1[y] == pytest.approx(0.5)


def test_constants_are_deterministic():
    from src.circuit import CONST0, CONST1
    c = Circuit(name="toy")
    a = c.add_net("a")
    z, o = c.add_net(CONST0), c.add_net(CONST1)
    y0, y1 = c.add_net("y0"), c.add_net("y1")
    c.pis = [a]
    c.add_gate("AND", "g0", [a, z], y0)
    c.add_gate("OR", "g1", [a, o], y1)
    c.pos = [y0, y1]
    c = c.index()
    p1 = controllability(c)
    assert p1[c.const0] == pytest.approx(0.0)
    assert p1[c.const1] == pytest.approx(1.0)
    assert p1[y0] == pytest.approx(0.0)   # a AND 0 = 0, always
    assert p1[y1] == pytest.approx(1.0)   # a OR 1 = 1, always


def test_reconvergent_fanout_is_the_known_limitation():
    """a AND (NOT a) is identically 0 -- but COP assumes the two reads of
    `a` are independent, so it reports 0.25, not 0. This is not a bug; it
    is exactly the property the WS-3 correlation diagnostic exists to
    locate against real (simulated) probabilities."""
    c = Circuit(name="toy")
    a = c.add_net("a")
    na = c.add_net("na")
    y = c.add_net("y")
    c.pis = [a]
    c.add_gate("NOT", "g1", [a], na)
    c.add_gate("AND", "g2", [a, na], y)
    c.pos = [y]
    c = c.index()
    p1 = controllability(c)
    # a AND (NOT a) is 0 for both a=0 and a=1 -- the true probability is 0.
    # COP reports 0.25 because it treats the two reads of `a` as independent.
    assert p1[y] == pytest.approx(0.25)


def test_flip_flop_q_is_a_pseudo_pi_at_half():
    c = Circuit(name="toy")
    d = c.add_net("d")
    clk = c.add_net("clk")
    q = c.add_net("q")
    y = c.add_net("y")
    a = c.add_net("a")
    c.pis = [a]
    c.clocks = [clk]
    c.add_gate("DFF", "ff1", [clk, d], q)
    c.add_gate("AND", "g1", [a, q], y)
    c.pos = [y]
    c = c.index()
    p1 = controllability(c)
    assert p1[q] == pytest.approx(0.5)
    assert p1[y] == pytest.approx(0.25)   # 0.5 * 0.5, treated as independent


def test_rarity_is_symmetric_around_half():
    import numpy as np
    p1 = np.array([0.0, 0.1, 0.5, 0.9, 1.0])
    r = rarity(p1)
    assert list(r) == pytest.approx([0.0, 0.1, 0.5, 0.1, 0.0])


def test_a_deep_and_tree_gets_rarer_with_each_level():
    """Sanity check against the qualitative behaviour SCOAP/g-sim both
    predict: an AND-tree over independent rare-ish signals gets rarer with
    depth, not just deep."""
    c = Circuit(name="toy")
    ins = [c.add_net("i%d" % i) for i in range(4)]
    n1, n2, y = c.add_net("n1"), c.add_net("n2"), c.add_net("y")
    c.pis = list(ins)
    c.add_gate("AND", "g1", [ins[0], ins[1]], n1)
    c.add_gate("AND", "g2", [ins[2], ins[3]], n2)
    c.add_gate("AND", "g3", [n1, n2], y)
    c.pos = [y]
    c = c.index()
    p1 = controllability(c)
    assert p1[n1] == pytest.approx(0.25)
    assert p1[y] == pytest.approx(0.0625)
