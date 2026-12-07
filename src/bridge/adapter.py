"""Adapter: this repo's ``Circuit`` <-> the vendored smartatpg PODEM engine.

There is deliberately **no object conversion** between the two codebases
(PLAN3_INTEGRATION.md).  Instead:

* :func:`export_bench` writes the circuit as an ISCAS ``.bench`` netlist using
  only the nine gate primitives the vendored engine models, **preserving every
  original net name**.  Complex Yosys cells (ANDNOT/ORNOT/MUX/NMUX/AOI/OAI) are
  decomposed into 2-input primitives through helper nets carrying a reserved
  ``__atpg`` prefix; every original net keeps its name and its logic function.
* the vendored parser reads that file with its built-in full-scan transform
  (every flop's Q becomes a pseudo-PI, its D a pseudo-PO), which is exactly this
  repo's *justification view* (DECISIONS.md V15): all flop outputs drivable,
  clock and reset pins outside every justification cone;
* the correspondence between the two worlds is **by net name** —
  ``vendored.id(name)`` on one side, ``circuit.net_id[name]`` on the other
  (DECISIONS.md ID-1).

:func:`evaluate` is the cross-simulator half of Gate 0: a single-pattern
good-machine evaluator over THIS repo's circuit with optional stuck-at
injection, so a vendored PODEM detection can be confirmed by an engine that
shares none of its code.
"""
from __future__ import annotations

import os
import sys

from ..circuit import COMB_CELLS, Circuit, is_seq, seq_port

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VENDOR = os.path.join(ROOT, "vendor")
if VENDOR not in sys.path:                       # make `import smartatpg` work
    sys.path.insert(0, VENDOR)

HELPER = "__atpg"          # reserved prefix for decomposition helper nets
BAD_NAME_CHARS = set(" \t#=,()")

# Each complex cell becomes a list of (suffix, kind, operands); operands are
# input pin indices (int) or the suffix of an earlier helper in the same list.
# The final entry's suffix is "" — it keeps the original output net name, so
# the cell's function on its original nets is unchanged.
DECOMP = {
    "ANDNOT": [("_n", "NOT", [1]), ("", "AND", [0, "_n"])],
    "ORNOT":  [("_n", "NOT", [1]), ("", "OR", [0, "_n"])],
    "MUX":    [("_s", "NOT", [2]), ("_a", "AND", [0, "_s"]),
               ("_b", "AND", [1, 2]), ("", "OR", ["_a", "_b"])],
    "NMUX":   [("_s", "NOT", [2]), ("_a", "AND", [0, "_s"]),
               ("_b", "AND", [1, 2]), ("", "NOR", ["_a", "_b"])],
    "AOI3":   [("_x", "AND", [0, 1]), ("", "NOR", ["_x", 2])],
    "OAI3":   [("_x", "OR", [0, 1]), ("", "NAND", ["_x", 2])],
    "AOI4":   [("_x", "AND", [0, 1]), ("_y", "AND", [2, 3]),
               ("", "NOR", ["_x", "_y"])],
    "OAI4":   [("_x", "OR", [0, 1]), ("_y", "OR", [2, 3]),
               ("", "NAND", ["_x", "_y"])],
}
PASSTHROUGH = {"AND", "NAND", "OR", "NOR", "XOR", "XNOR", "NOT", "BUF"}


def real_pos(circuit: Circuit) -> list:
    """Primary-output net ids that are actual circuit nets.

    wb_uart's PO list carries seven fragments of a Yosys debug-cell
    instantiation that this repo's Verilog reader mis-swallowed years of phases
    ago -- undriven, unconsumed pseudo-outputs excluded from ``active_nets()``
    and harmless to the main project, but not exportable and not observable
    (DECISIONS.md ID-14).  A PO is real when something drives it or it is a
    source; anything else must be verifiably dangling, or we refuse rather
    than silently drop.
    """
    src = set(circuit.pis) | set(circuit.clocks)
    out = []
    for n in circuit.pos:
        if circuit.driver.get(n) is not None or n in src:
            out.append(n)
        elif circuit.fanout(n):
            raise ValueError("PO %r is undriven yet consumed -- refusing"
                             % circuit.nets[n])
    return out


def _check_name(name: str) -> str:
    if BAD_NAME_CHARS & set(name):
        raise ValueError("net name %r cannot survive the .bench format" % name)
    if name.startswith(HELPER):
        raise ValueError("net name %r collides with the helper prefix" % name)
    return name


def export_bench(circuit: Circuit) -> str:
    """The circuit as ``.bench`` text over the vendored engine's 9 primitives.

    Sequential cells of every variant are emitted as ``Q = DFF(D)``: the clock,
    reset and enable pins are dropped, because the vendored full-scan transform
    cuts the flop anyway and this repo's own justifier never places those pins
    in a cone (V15).  Constants become ``__atpg_const0 = XOR(p, p)`` /
    ``__atpg_const1 = XNOR(p, p)`` over the first primary input, since .bench
    has no constant literal (DECISIONS.md ID-3).
    """
    names = circuit.nets
    lines = ["# exported for smartatpg by src/bridge/adapter.py",
             "# circuit: %s" % circuit.name]

    for n in list(circuit.clocks) + list(circuit.pis):
        lines.append("INPUT(%s)" % _check_name(names[n]))
    for n in real_pos(circuit):
        lines.append("OUTPUT(%s)" % _check_name(names[n]))

    const_used = {n for n in (circuit.const0, circuit.const1)
                  if n is not None and circuit.fanout(n)}
    const_name = {}
    if const_used:
        if not circuit.pis:
            raise ValueError("cannot model constants without a primary input")
        p = _check_name(names[circuit.pis[0]])
        for n in const_used:
            kind = "XOR" if n == circuit.const0 else "XNOR"
            cn = "%s_const%d" % (HELPER, 0 if n == circuit.const0 else 1)
            lines.append("%s = %s(%s, %s)" % (cn, kind, p, p))
            const_name[n] = cn

    def ref(n: int) -> str:
        return const_name.get(n, _check_name(names[n]))

    for gi, g in enumerate(circuit.gates):
        if is_seq(g.type):
            d = g.ins[seq_port(g.type, "D")]
            lines.append("%s = DFF(%s)" % (_check_name(names[g.out]), ref(d)))
        elif g.type in PASSTHROUGH:
            lines.append("%s = %s(%s)" % (_check_name(names[g.out]), g.type,
                                          ", ".join(ref(n) for n in g.ins)))
        elif g.type in DECOMP:
            base = "%s_g%d" % (HELPER, gi)
            local = {}
            for suffix, kind, ops in DECOMP[g.type]:
                out = _check_name(names[g.out]) if suffix == "" else base + suffix
                args = [local[o] if isinstance(o, str) else ref(g.ins[o])
                        for o in ops]
                lines.append("%s = %s(%s)" % (out, kind, ", ".join(args)))
                local[suffix] = out
        else:
            raise ValueError("no .bench decomposition for cell %s" % g.type)
    return "\n".join(lines) + "\n"


def write_bench(circuit: Circuit, path: str) -> str:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(export_bench(circuit))
    return path


def load_vendored(circuit: Circuit):
    """Parse the exported view with the vendored engine's own front end."""
    from smartatpg import parse_bench
    return parse_bench(export_bench(circuit), name=circuit.name)


# ---------------------------------------------------------------------------
# The cross-simulator half: apply a vendored pattern to THIS repo's circuit.
# ---------------------------------------------------------------------------
def pattern_to_sources(vendored, pattern: str, fill: int = 0) -> dict:
    """A vendored ``PodemResult.pattern()`` as ``{net name: 0/1}``.

    The pattern is good-machine values over ``vendored.pis`` in order,
    pseudo-PIs included.  ``X`` positions are don't-cares of a complete PODEM
    test — any concrete fill preserves detection — and are filled with ``fill``
    so the check is deterministic.
    """
    out = {}
    for node, ch in zip(vendored.pis, pattern):
        out[vendored.node_names[node]] = fill if ch == "X" else int(ch)
    return out


def evaluate(circuit: Circuit, sources: dict, force: dict | None = None) -> dict:
    """Single-pattern good-machine evaluation of the combinational view.

    ``sources`` maps net *names* to 0/1 for primary inputs, clocks and flop Q
    nets; missing sources default to 0 (an inactive reset / clock, per V10).
    ``force`` maps net names to a stuck value: the net's computed value is
    overridden before any consumer reads it, which is stuck-at injection.
    Returns ``{net name: value}`` for every evaluated net.
    """
    force = force or {}
    val = {}
    if circuit.const0 is not None:
        val[circuit.const0] = 0
    if circuit.const1 is not None:
        val[circuit.const1] = 1
    src_ids = set(circuit.pis) | set(circuit.clocks)
    for gi in circuit.dffs:
        src_ids.add(circuit.gates[gi].out)
    for n in src_ids:
        val[n] = sources.get(circuit.nets[n], 0)
    for n in list(val):
        if circuit.nets[n] in force:
            val[n] = force[circuit.nets[n]]

    for gi in circuit.comb_order():
        g = circuit.gates[gi]
        fn = COMB_CELLS[g.type][1]
        v = int(fn(*(val[n] for n in g.ins)))
        name = circuit.nets[g.out]
        val[g.out] = force.get(name, v)
    return {circuit.nets[n]: v for n, v in val.items()}


def evaluate_many(circuit: Circuit, source_rows: "list[dict]",
                  force: dict | None = None) -> dict:
    """Vectorised :func:`evaluate` over many source assignments at once.

    ``source_rows`` is a list of ``{net name: 0/1}`` dicts; the return maps net
    name -> uint8 array with one entry per row.  Missing sources default to 0,
    exactly as in :func:`evaluate`.  ``force`` maps net names to a stuck value
    applied to every row (same semantics as :func:`evaluate`).  MUX/NMUX are
    special-cased because their truth lambdas branch on the select; everything
    else evaluates through the ``COMB_CELLS`` function directly, which is
    bitwise-safe on uint8 arrays.
    """
    import numpy as np
    force = force or {}
    m = len(source_rows)
    val = {}
    if circuit.const0 is not None:
        val[circuit.const0] = np.zeros(m, dtype=np.uint8)
    if circuit.const1 is not None:
        val[circuit.const1] = np.ones(m, dtype=np.uint8)
    src_ids = set(circuit.pis) | set(circuit.clocks)
    for gi in circuit.dffs:
        src_ids.add(circuit.gates[gi].out)
    for n in src_ids:
        name = circuit.nets[n]
        if name in force:
            val[n] = np.full(m, force[name], dtype=np.uint8)
        else:
            val[n] = np.fromiter((row.get(name, 0) for row in source_rows),
                                 dtype=np.uint8, count=m)
    for gi in circuit.comb_order():
        g = circuit.gates[gi]
        ins = [val[n] for n in g.ins]
        if g.type in ("MUX", "NMUX"):
            a, b, s = ins
            v = (b & s) | (a & (1 - s))
            if g.type == "NMUX":
                v = 1 - v
        else:
            v = COMB_CELLS[g.type][1](*ins)
        name = circuit.nets[g.out]
        if name in force:
            v = np.full(m, force[name], dtype=np.uint8)
        val[g.out] = v.astype(np.uint8)
    return {circuit.nets[n]: v for n, v in val.items()}


def observation_points(circuit: Circuit, exclude=()) -> list:
    """Net names observable in the full-scan test view: POs plus every flop D.

    This matches the vendored export, where every flop is scanned.  ``exclude``
    removes named capture points -- a *generic* filter with no label semantics
    here; the evaluation side passes the Trojan flops' D nets to build the
    realistic view (DECISIONS.md ID-2, ID-12).  A net in ``exclude`` that is
    also a true primary output stays observable: excluding scan capture cannot
    un-wire a package pin.
    """
    pos = {circuit.nets[n] for n in real_pos(circuit)}
    obs = list(dict.fromkeys(pos))
    exclude = set(exclude)
    for gi in circuit.dffs:
        g = circuit.gates[gi]
        d = circuit.nets[g.ins[seq_port(g.type, "D")]]
        if d not in exclude and d not in pos:
            obs.append(d)
    return obs


def confirm_detection(circuit: Circuit, vendored, pattern: str,
                      site_name: str, stuck: int) -> tuple:
    """Re-check a vendored stem-fault detection with this repo's evaluator.

    Returns ``(activated, detected)``: the good machine drives the site to the
    opposite of ``stuck``, and forcing the site to ``stuck`` changes at least
    one observation point.
    """
    sources = pattern_to_sources(vendored, pattern)
    good = evaluate(circuit, sources)
    faulty = evaluate(circuit, sources, force={site_name: stuck})
    activated = good[site_name] == 1 - stuck
    detected = any(good[o] != faulty[o] for o in observation_points(circuit))
    return activated, detected
