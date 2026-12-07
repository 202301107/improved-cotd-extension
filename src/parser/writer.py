"""Structural Verilog writer.

Round-trips a :class:`~src.circuit.Circuit` back to the same flat cell-level
Verilog that the Yosys synthesis flow produces, so tampered netlists can be
inspected, diffed and re-parsed.  Cells belonging to an inserted hardware Trojan
keep their ``HT..`` name prefix, which is what lets ``ht`` survive a re-parse.
"""
from __future__ import annotations

import re

from ..circuit import CONST0, CONST1, COMB_CELLS, SEQ_CELLS, YOSYS_MAP, is_seq

_REV = {v: k for k, v in YOSYS_MAP.items()}
_PLAIN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

HT_PREFIX = "HT"


def esc(name: str) -> str:
    """Verilog identifier, escaped when it is not a plain one."""
    if name == CONST0:
        return "1'b0"
    if name == CONST1:
        return "1'b1"
    return name if _PLAIN.match(name) else "\\%s " % name


def write_verilog(circuit, path: str, module: str = None):
    module = module or circuit.name
    ports = [circuit.nets[n] for n in circuit.clocks]
    ports += [circuit.nets[n] for n in circuit.pis]
    ports += [circuit.nets[n] for n in circuit.pos]
    seen, ordered = set(), []
    for p in ports:
        if p not in seen:
            seen.add(p)
            ordered.append(p)
    pos = {circuit.nets[n] for n in circuit.pos}

    with open(path, "w") as f:
        f.write("/* gate-level netlist written by src/parser/writer.py */\n\n")
        f.write("module %s(%s);\n" % (module, ", ".join(esc(p) for p in ordered)))
        for p in ordered:
            f.write("  %s %s;\n" % ("output" if p in pos else "input", esc(p)))
        for n in circuit.active_nets():
            name = circuit.nets[n]
            if name in (CONST0, CONST1):
                continue
            f.write("  wire %s;\n" % esc(name))
        for g in circuit.gates:
            ptypes = SEQ_CELLS[g.type] if is_seq(g.type) else COMB_CELLS[g.type][0]
            conns = ["    .%s(%s)" % (p, esc(circuit.nets[n]))
                     for p, n in zip(ptypes, g.ins)]
            conns.append("    .%s(%s)" % ("Q" if is_seq(g.type) else "Y",
                                          esc(circuit.nets[g.out])))
            f.write("  \\%s  %s (\n%s\n  );\n"
                    % (_REV[g.type], esc(g.name), ",\n".join(conns)))
        f.write("endmodule\n")
    return path


def mark_ht_by_name(circuit, prefix: str = HT_PREFIX):
    """Re-establish the ``ht`` flag after a round-trip through Verilog."""
    n = 0
    for g in circuit.gates:
        if g.name.startswith(prefix):
            g.ht = True
            n += 1
    return n
