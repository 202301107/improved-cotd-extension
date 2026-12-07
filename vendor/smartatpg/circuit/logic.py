"""Five-valued (Roth D-algebra) logic used by every stage of the pipeline.

Values are small integers so that gate evaluation is a table lookup rather than
a chain of comparisons; this is on the hot path of PODEM and fault simulation.

===== ======= ============= ==============
value symbol  good machine  faulty machine
===== ======= ============= ==============
0     ``0``   0             0
1     ``1``   1             1
2     ``X``   unknown       unknown
3     ``D``   1             0
4     ``D'``  0             1
===== ======= ============= ==============

The three identities that make the algebra non-trivial::

    D  AND D' = 0        D  OR D' = 1        X  <op> v = X   (unless v controls)
"""

from __future__ import annotations

from enum import IntEnum

import numpy as np

# --------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------
ZERO, ONE, X, D, DBAR = 0, 1, 2, 3, 4
VALUES = (ZERO, ONE, X, D, DBAR)
VALUE_SYMBOL = {ZERO: "0", ONE: "1", X: "X", D: "D", DBAR: "D'"}
SYMBOL_VALUE = {"0": ZERO, "1": ONE, "X": X, "x": X, "D": D, "D'": DBAR, "Dbar": DBAR}


def symbol(value: int) -> str:
    """Human-readable symbol for a five-valued logic value."""
    return VALUE_SYMBOL[int(value)]


def is_faulty(value: int) -> bool:
    """True for the two values on which good and faulty machines disagree."""
    return value == D or value == DBAR


def good_value(value: int) -> int:
    """The good-machine projection: ``D -> 1``, ``D' -> 0``, others unchanged."""
    if value == D:
        return ONE
    if value == DBAR:
        return ZERO
    return value


def faulty_value(value: int) -> int:
    """The faulty-machine projection: ``D -> 0``, ``D' -> 1``, others unchanged."""
    if value == D:
        return ZERO
    if value == DBAR:
        return ONE
    return value


# --------------------------------------------------------------------------
# Gate types
# --------------------------------------------------------------------------
class GateType(IntEnum):
    """Every primitive the ISCAS'85 Verilog and ISCAS'89 .bench files use."""

    INPUT = 0
    AND = 1
    NAND = 2
    OR = 3
    NOR = 4
    XOR = 5
    XNOR = 6
    NOT = 7
    BUF = 8


#: Number of distinct gate types — the width of the one-hot feature in Phase 3.
N_GATE_TYPES = len(GateType)

GATE_NAME_ALIASES = {
    "input": GateType.INPUT, "and": GateType.AND, "nand": GateType.NAND,
    "or": GateType.OR, "nor": GateType.NOR, "xor": GateType.XOR,
    "xnor": GateType.XNOR, "not": GateType.NOT, "inv": GateType.NOT,
    "buf": GateType.BUF, "buff": GateType.BUF, "buffer": GateType.BUF,
}


def gate_type_from_name(name: str) -> GateType:
    """Map a netlist primitive name (any case, either format) to a GateType."""
    key = name.strip().lower()
    if key not in GATE_NAME_ALIASES:
        raise ValueError(f"unsupported gate primitive {name!r}")
    return GATE_NAME_ALIASES[key]


#: Gates whose output is the complement of the underlying AND/OR/XOR/BUF.
INVERTING = frozenset({GateType.NAND, GateType.NOR, GateType.XNOR, GateType.NOT})

#: Controlling input value, i.e. the value on any one input that alone
#: determines the output.  ``None`` for gates that have no controlling value.
CONTROLLING: dict[GateType, int | None] = {
    GateType.AND: ZERO, GateType.NAND: ZERO,
    GateType.OR: ONE, GateType.NOR: ONE,
    GateType.XOR: None, GateType.XNOR: None,
    GateType.NOT: None, GateType.BUF: None,
    GateType.INPUT: None,
}

#: Non-controlling input value: what the *other* inputs must carry for a fault
#: effect on one input to reach the output (the propagation D-cube rule).
NON_CONTROLLING: dict[GateType, int | None] = {
    GateType.AND: ONE, GateType.NAND: ONE,
    GateType.OR: ZERO, GateType.NOR: ZERO,
    # XOR/XNOR have no controlling value: any fixed 0/1 on the other inputs
    # propagates a D (possibly inverted).  ZERO is the conventional pick.
    GateType.XOR: ZERO, GateType.XNOR: ZERO,
    GateType.NOT: None, GateType.BUF: None,
    GateType.INPUT: None,
}

#: Output value produced when one input sits at the controlling value.
CONTROLLED_OUTPUT: dict[GateType, int | None] = {
    GateType.AND: ZERO, GateType.NAND: ONE,
    GateType.OR: ONE, GateType.NOR: ZERO,
    GateType.XOR: None, GateType.XNOR: None,
    GateType.NOT: None, GateType.BUF: None,
    GateType.INPUT: None,
}


# --------------------------------------------------------------------------
# Two-input truth tables (5x5), built once at import
# --------------------------------------------------------------------------
def _build_tables() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    not_t = np.array([ONE, ZERO, X, DBAR, D], dtype=np.int8)

    and_t = np.full((5, 5), X, dtype=np.int8)
    or_t = np.full((5, 5), X, dtype=np.int8)
    xor_t = np.full((5, 5), X, dtype=np.int8)

    # (good, faulty) projection of each value; X has no projection.
    proj = {ZERO: (0, 0), ONE: (1, 1), D: (1, 0), DBAR: (0, 1)}

    for a in VALUES:
        for b in VALUES:
            # AND / OR: a controlling input forces the output even through X.
            if a == ZERO or b == ZERO:
                and_t[a, b] = ZERO
            if a == ONE or b == ONE:
                or_t[a, b] = ONE
            if a == X or b == X:
                continue  # remaining entries stay X

            ag, af = proj[a]
            bg, bf = proj[b]
            for table, op in ((and_t, lambda p, q: p & q),
                              (or_t, lambda p, q: p | q),
                              (xor_t, lambda p, q: p ^ q)):
                g, f = op(ag, bg), op(af, bf)
                table[a, b] = (ONE if g else ZERO) if g == f else (D if g else DBAR)

    return and_t, or_t, xor_t, not_t


AND_TABLE, OR_TABLE, XOR_TABLE, NOT_TABLE = _build_tables()


def eval_gate(gate_type: int, inputs) -> int:
    """Evaluate one gate under five-valued logic.

    ``inputs`` is any sequence of values; gates are folded left, which is
    correct because AND/OR/XOR are associative in the D-algebra.
    """
    gt = GateType(gate_type)
    if gt is GateType.INPUT:
        raise ValueError("primary inputs are assigned, not evaluated")
    if gt is GateType.NOT:
        return int(NOT_TABLE[inputs[0]])
    if gt is GateType.BUF:
        return int(inputs[0])

    if gt in (GateType.AND, GateType.NAND):
        table = AND_TABLE
    elif gt in (GateType.OR, GateType.NOR):
        table = OR_TABLE
    else:
        table = XOR_TABLE

    acc = inputs[0]
    for v in inputs[1:]:
        acc = table[acc, v]
    return int(NOT_TABLE[acc]) if gt in INVERTING else int(acc)


# --------------------------------------------------------------------------
# Pure-Python mirrors of the tables
# --------------------------------------------------------------------------
# PODEM evaluates gates tens of millions of times per benchmark.  Indexing a
# NumPy array with Python ints costs ~100 ns per lookup because every result is
# boxed into a NumPy scalar; nested lists of plain ints are several times
# faster and give identical values.  The NumPy tables above stay as the
# readable, testable definition; these are the hot-path copies.
AND_L: list[list[int]] = AND_TABLE.tolist()
OR_L: list[list[int]] = OR_TABLE.tolist()
XOR_L: list[list[int]] = XOR_TABLE.tolist()
NOT_L: list[int] = NOT_TABLE.tolist()
#: Good-machine projection as a list lookup: ``D -> 1``, ``D' -> 0``.
GOOD_L: list[int] = [ZERO, ONE, X, ONE, ZERO]
#: Faulty-machine projection as a list lookup: ``D -> 0``, ``D' -> 1``.
FAULTY_L: list[int] = [ZERO, ONE, X, ZERO, ONE]

#: Per gate type: (two-input table or None, inverts output).
GATE_TABLE: dict[int, tuple[list[list[int]] | None, bool]] = {
    int(GateType.AND): (AND_L, False),
    int(GateType.NAND): (AND_L, True),
    int(GateType.OR): (OR_L, False),
    int(GateType.NOR): (OR_L, True),
    int(GateType.XOR): (XOR_L, False),
    int(GateType.XNOR): (XOR_L, True),
    int(GateType.NOT): (None, True),
    int(GateType.BUF): (None, False),
}

#: Whether a gate type complements its underlying AND/OR/XOR/BUF function.
#: Indexed by ``int(GateType)`` so PODEM's backtrace can flip the target value
#: with a single list lookup.
INVERSION: list[int] = [1 if GateType(g) in INVERTING else 0 for g in range(N_GATE_TYPES)]
