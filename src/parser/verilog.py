"""Structural gate-level Verilog / .bench front-end.

Reads the flat, Yosys-written netlists produced by the Yosys synthesis flow (cells
from ``src.circuit.YOSYS_MAP``, named port connections, escaped identifiers) and
also the ISCAS ``.bench`` format, which is handy for small hand-checked tests.
"""
from __future__ import annotations

import re

from ..circuit import COMB_CELLS, CONST0, CONST1, Circuit, SEQ_CELLS, YOSYS_MAP, is_seq

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
# A Verilog identifier: either an escaped one (backslash .. whitespace) or plain.
_IDENT = r"(?:\\\S+|[A-Za-z_][A-Za-z0-9_$.]*)"
_CELLTYPE = r"\\?\$_[A-Z0-9_]+_"

DEFAULT_CLOCK_NAMES = ("CK", "CLK", "clk", "clock", "wb_clk_i", "clk_i",
                       "blif_clk_net")


def _strip(src: str) -> str:
    return _COMMENT.sub(" ", src)


def _clean_id(tok: str) -> str:
    tok = tok.strip()
    if tok.startswith("\\"):
        tok = tok[1:]
    return tok.strip()


def _norm_const(tok: str):
    t = tok.replace(" ", "").lower()
    if t in ("1'b0", "1'h0", "1'd0", "0"):
        return CONST0
    if t in ("1'b1", "1'h1", "1'd1", "1"):
        return CONST1
    return None


def parse_verilog(path: str, name: str = None,
                  clock_names=DEFAULT_CLOCK_NAMES) -> Circuit:
    src = _strip(open(path, errors="ignore").read())
    m = re.search(r"\bmodule\s+(" + _IDENT + r")\s*\((.*?)\)\s*;(.*?)\bendmodule",
                  src, re.S)
    if not m:
        raise ValueError("no module found in %s" % path)
    modname, body = _clean_id(m.group(1)), m.group(3)

    c = Circuit(name=name or modname)
    c.add_net(CONST0)
    c.add_net(CONST1)

    # --- port / wire declarations ---
    ins, outs = [], []
    for d in re.finditer(r"\b(input|output|inout|wire|reg)\b([^;]*);", body):
        kind = d.group(1)
        for tok in d.group(2).split(","):
            n = _clean_id(tok)
            if not n or n.startswith("["):
                continue
            c.add_net(n)
            if kind == "input":
                ins.append(n)
            elif kind in ("output", "inout"):
                outs.append(n)

    # --- cell instantiations ---
    conn = re.compile(r"\.\s*(" + _IDENT + r")\s*\(\s*([^)]*?)\s*\)")
    unknown = {}
    for i in re.finditer(r"(" + _CELLTYPE + r")\s+(" + _IDENT + r")\s*\(([^;]*)\)\s*;",
                         body, re.S):
        ctype = i.group(1).lstrip("\\")
        gname = _clean_id(i.group(2))
        t = YOSYS_MAP.get(ctype)
        if t is None:
            unknown[ctype] = unknown.get(ctype, 0) + 1
            continue
        ports = {}
        for cm in conn.finditer(i.group(3)):
            val = cm.group(2).strip()
            k = _norm_const(val)
            ports[_clean_id(cm.group(1))] = k if k else _clean_id(val)
        order = SEQ_CELLS[t] if is_seq(t) else COMB_CELLS[t][0]
        out = c.add_net(ports["Q" if is_seq(t) else "Y"])
        c.add_gate(t, gname, [c.add_net(ports[p]) for p in order], out)
    if unknown:
        raise ValueError("unsupported cells in %s: %s" % (path, unknown))

    # --- continuous assignments become buffers ---
    for a in re.finditer(r"\bassign\s+(" + _IDENT + r")\s*=\s*([^;]+);", body):
        lhs, rhs = _clean_id(a.group(1)), a.group(2).strip()
        k = _norm_const(rhs)
        c.add_gate("BUF", "assign$" + lhs, [c.add_net(k or _clean_id(rhs))],
                   c.add_net(lhs))

    # --- classify ports ---
    clk = set(n for n in ins if n in clock_names)
    # Anything actually wired to a flip-flop clock pin is a clock as well.
    for g in c.gates:
        if is_seq(g.type):
            clk.add(c.nets[g.ins[0]])
    c.clocks = sorted(c.net_id[n] for n in clk if n in c.net_id)
    c.pis = [c.net_id[n] for n in ins if n not in clk]
    c.pos = [c.net_id[n] for n in outs]
    c.index()
    return c


def parse_bench(path: str, name: str = None) -> Circuit:
    """ISCAS .bench reader (used for the small hand-checked unit tests)."""
    c = Circuit(name=name or "bench")
    c.add_net(CONST0)
    c.add_net(CONST1)
    ins, outs, lines = [], [], []
    for raw in open(path, errors="ignore"):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        m = re.match(r"(?i)INPUT\s*\(\s*(\S+?)\s*\)", line)
        if m:
            ins.append(m.group(1)); c.add_net(m.group(1)); continue
        m = re.match(r"(?i)OUTPUT\s*\(\s*(\S+?)\s*\)", line)
        if m:
            outs.append(m.group(1)); c.add_net(m.group(1)); continue
        m = re.match(r"(\S+)\s*=\s*([A-Za-z_]+)\s*\((.*)\)", line)
        if m:
            lines.append((m.group(1), m.group(2).upper(),
                          [t.strip() for t in m.group(3).split(",")]))
    alias = {"BUFF": "BUF", "INV": "NOT"}
    for out, op, args in lines:
        op = alias.get(op, op)
        o = c.add_net(out)
        a = [c.add_net(x) for x in args]
        if op == "DFF":
            c.add_gate("DFF", out, [c.add_net("__bench_clk__"), a[0]], o)
        elif op in ("AND", "OR", "NAND", "NOR", "XOR", "XNOR") and len(a) > 2:
            # Decompose wide bench gates into a tree of 2-input cells.
            base = {"NAND": "AND", "NOR": "OR", "XNOR": "XOR"}.get(op, op)
            cur = a[0]
            for k, nxt in enumerate(a[1:]):
                last = k == len(a) - 2
                tgt = o if (last and base == op) else c.add_net("%s_t%d" % (out, k))
                c.add_gate(base, "%s_t%d" % (out, k), [cur, nxt], tgt)
                cur = tgt
            if base != op:
                c.add_gate("NOT", out, [cur], o)
        else:
            c.add_gate(op, out, a, o)
    c.clocks = [c.net_id[n] for n in ("__bench_clk__",) if n in c.net_id]
    c.pis = [c.net_id[n] for n in ins]
    c.pos = [c.net_id[n] for n in outs]
    c.index()
    return c


def load(path: str, name: str = None) -> Circuit:
    if path.endswith(".bench"):
        return parse_bench(path, name)
    return parse_verilog(path, name)
