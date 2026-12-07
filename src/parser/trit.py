"""TRIT benchmark importer (LEDA 250 nm cell library).

Reads the TRIT-TC / TRIT-TS Trojan benchmarks in ``netlists/trit/`` into this
repo's :class:`Circuit`.  These come from a *different research group's*
insertion framework (Cruz et al., DATE 2018) and a *different* cell library
from both this project's Yosys cells and the SAED cells of the Trust-Hub set,
so the importer shares nothing with ``trusthub.py`` beyond the helper-net idea.

The LEDA vocabulary is systematic -- ``<function><arity>s<strength>``:

    and2s1 and3s3 and4s2 | or2s1 .. or5s3 | nnd2s1 .. nnd5s3 | nor2s1 .. nor6s3
    xor2s1 xor2s3        | xnr2s3         | i1s1 i1s3 i1s12   | aoi21s3 oai21s3
    oai211s2 oai221s2 oai1112s2           | mxi21s3           | dffs2 dffles2 sdffs1

so a regex decodes most of it and only the complex/ambiguous cells need a
table.  ``assign`` statements (constant ties and net aliases) are handled --
the Trust-Hub files had none, these have dozens.

**Two cells whose polarity is not decidable from the name** -- ``ib1`` and
``hi1``, both ``(.DIN, .Q)`` -- are *parameters* (:data:`AMBIGUOUS`) rather
than guesses.  ``scripts/int_phase13c_trit.py`` picks between the conventions
empirically, using the benchmark suite's own ``log.txt`` ground truth as the
oracle: the correct convention is the one under which the generator's declared
trigger conditions actually come out rare (DECISIONS.md ID-30).

Ground truth comes from ``<name>.log.txt``, in which the generator names the
payload victim and the exact trigger signal list, so nothing has to be
inferred.  Labels are read only by evaluation code (the ID-5/ID-18 firewall);
this module *writes* ``ht`` on the gates of ``troj``/``trig``-named instances,
exactly as the platform and the Trust-Hub importer do.
"""
from __future__ import annotations

import os
import re

from ..circuit import Circuit

TRIT_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "netlists", "trit")

HELPER = "__trit"

#: Polarity of the two cells the naming does not settle.  Values are
#: ``"BUF"`` or ``"NOT"``; chosen empirically, see ID-30.
AMBIGUOUS = {"ib": "BUF", "hi": "BUF", "nb": "BUF"}   # keyed by cell FAMILY, not full name

#: <function><arity>s<strength>
# Longest-first: plain alternation would let "i" match the "ib"/"hi" cells and
# leave an unparseable tail.
_CELL = re.compile(r"^(nnd|nor|xnr|xor|and|aoai|aoi|oai|mxi|mx|nb|or|ib|hi|i)"
                   r"(\d+)s(\d+)$")
_FUNC = {"and": "AND", "or": "OR", "nnd": "AND", "nor": "OR",
         "xor": "XOR", "xnr": "XOR"}
_INVERTED = {"nnd", "nor", "xnr"}

_INST = re.compile(r"([a-zA-Z_][a-zA-Z0-9_]*)\s+([\\]?[A-Za-z_][^\s(]*)\s*"
                   r"\(([^;]*)\)\s*;", re.S)
_PORT = re.compile(r"\.([A-Za-z0-9]+)\s*\(\s*([^\s)]*)\s*\)")
_DECL = re.compile(r"\b(input|output|wire)\b\s+([^;]+);", re.S)
_BUS = re.compile(r"^\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*(\S+)$")
_ASSIGN = re.compile(r"^\s*assign\s+(\S+)\s*=\s*(\S+?)\s*;", re.M)

SEQ_TRIT = {"dffs", "dffles", "sdffs", "dffrs", "dffles2"}


def _is_seq_cell(cell: str) -> bool:
    return cell.startswith(("dff", "sdff"))


def _tree_steps(kind, ports, invert):
    """Balanced 2-input tree over ``ports``; ``""`` suffix drives the output."""
    steps, cur, idx = [], list(ports), 0
    while len(cur) > 1:
        nxt = []
        for i in range(0, len(cur) - 1, 2):
            sfx = "_t%d" % idx
            idx += 1
            steps.append((sfx, kind, [cur[i], cur[i + 1]]))
            nxt.append("@" + sfx)
        if len(cur) % 2:
            nxt.append(cur[-1])
        cur = nxt
    if invert:
        steps.append(("", "NOT", [cur[0]]))
    elif steps:
        last = steps.pop()
        steps.append(("", last[1], last[2]))
    else:
        steps.append(("", "BUF", [cur[0]]))
    return steps


def _complex_steps(cell, arity_digits):
    """aoi/oai families: the digits give the group sizes, e.g. oai211 =
    OR(a,b) AND c AND d, inverted."""
    groups, i = [], 1
    for d in arity_digits:
        n = int(d)
        groups.append(["DIN%d" % j for j in range(i, i + n)])
        i += n
    inner = "OR" if cell.startswith("oai") else "AND"
    outer = "AND" if cell.startswith("oai") else "OR"
    steps, terms = [], []
    for gi, grp in enumerate(groups):
        if len(grp) == 1:
            terms.append(grp[0])
            continue
        sub = _tree_steps(inner, grp, False)
        for sfx, kind, ops in sub[:-1]:
            steps.append(("_g%d%s" % (gi, sfx), kind,
                          [("@_g%d%s" % (gi, o[1:])) if o.startswith("@") else o
                           for o in ops]))
        last = sub[-1]
        steps.append(("_g%dout" % gi, last[1],
                      [("@_g%d%s" % (gi, o[1:])) if o.startswith("@") else o
                       for o in last[2]]))
        terms.append("@_g%dout" % gi)
    steps += _tree_steps(outer, terms, True)      # aoi/oai are inverting
    return steps


def cell_recipe(cell: str):
    """(output pin, recipe) for a LEDA cell, or None if unmodelled."""
    m = _CELL.match(cell)
    if not m:
        return None
    fam, arity, _strength = m.group(1), m.group(2), m.group(3)
    if fam in ("i",):
        return "Q", [("", "NOT", ["DIN"])]
    if fam in AMBIGUOUS:
        return "Q", [("", AMBIGUOUS[fam], ["DIN"])]
    if fam == "mxi":                      # inverting 2:1 mux, .DIN1 .DIN2 .SEL
        return "Q", [("_m", "MUX", ["DIN1", "DIN2", "SEL"]),
                     ("", "NOT", ["@_m"])]
    if fam == "mx":                       # plain 2:1 mux, select pin is .SIN
        return "Q", [("", "MUX", ["DIN1", "DIN2", "SIN"])]
    if fam == "aoai":
        # aoai<digits>: alternating AND/OR levels, inverting output.  For the
        # only member present (aoai1112) the netlist wires five inputs, and the
        # LEDA convention for an "and-or-and-invert" of group sizes 1,1,1,2 is
        # NOT( (DIN1 | DIN2 | DIN3) & (DIN4 & DIN5) ) -- singleton groups feed
        # the OR level, the final pair the AND level (ID-33).
        return "Q", [("_o1", "OR", ["DIN1", "DIN2"]),
                     ("_o2", "OR", ["@_o1", "DIN3"]),
                     ("_a1", "AND", ["DIN4", "DIN5"]),
                     ("_x", "AND", ["@_o2", "@_a1"]),
                     ("", "NOT", ["@_x"])]
    if fam in ("aoi", "oai"):
        return "Q", _complex_steps(fam + arity, arity)
    if fam in _FUNC:
        n = int(arity)
        ports = ["DIN%d" % (i + 1) for i in range(n)]
        return "Q", _tree_steps(_FUNC[fam], ports, fam in _INVERTED)
    return None


def parse_trit(path: str, name: str = None) -> Circuit:
    text = open(path, encoding="utf-8", errors="replace").read()
    text = re.sub(r"//[^\n]*", "", text)
    c = Circuit(name=name or os.path.basename(path).rsplit(".", 1)[0])

    ins, outs = [], []
    for kind, group in _DECL.findall(text):
        nets = []
        for tok in group.replace("\n", " ").split(","):
            tok = tok.strip()
            if not tok:
                continue
            m = _BUS.match(tok)
            if m:
                hi, lo, base = int(m.group(1)), int(m.group(2)), m.group(3)
                step = 1 if hi >= lo else -1
                nets += ["%s[%d]" % (base, i) for i in range(lo, hi + step, step)]
            else:
                nets.append(tok.replace("\\", "").strip())
        if kind == "input":
            ins += nets
        elif kind == "output":
            outs += nets

    def net(nm):
        return c.add_net(nm.replace("\\", "").strip())

    body = text[text.index(");") + 2:]
    idx = 0
    unmodelled = set()
    for cell, inst, ports in _INST.findall(body):
        if cell in ("module", "input", "output", "wire", "endmodule", "assign"):
            continue
        conn = dict(_PORT.findall(ports))
        low = inst.lower()
        ht = ("troj" in low) or ("trig" in low)

        if _is_seq_cell(cell):
            d = conn.get("DIN") or conn.get("D")
            clk = conn.get("CLK") or conn.get("CK") or "CK"
            q, qn = conn.get("Q"), conn.get("QN")
            if q:
                c.add_gate("DFF", inst, [net(clk), net(d)], net(q), ht=ht)
                if qn:
                    c.add_gate("NOT", inst + "_qn", [net(q)], net(qn), ht=ht)
            elif qn:
                nd = c.add_net("%s%d_nd" % (HELPER, idx)); idx += 1
                c.add_gate("NOT", inst + "_ni", [net(d)], nd, ht=ht)
                c.add_gate("DFF", inst, [net(clk), nd], net(qn), ht=ht)
            continue

        rec = cell_recipe(cell)
        if rec is None:
            unmodelled.add(cell)
            continue
        out_pin, recipe = rec
        if not conn.get(out_pin):
            continue
        base = "%s%d" % (HELPER, idx); idx += 1
        local = {}
        for sfx, kind, operands in recipe:
            args = []
            for o in operands:
                if o.startswith("@"):
                    args.append(local[o[1:]])
                else:
                    if o not in conn:
                        args.append(net("1'b0"))
                    else:
                        args.append(net(conn[o]))
            out = net(conn[out_pin]) if sfx == "" else c.add_net(base + sfx)
            if sfx:
                local[sfx] = out
            c.add_gate(kind, inst if sfx == "" else base + sfx + "_g",
                       args, out, ht=ht)
    if unmodelled:
        raise ValueError("unmodelled TRIT cells: %s" % sorted(unmodelled))

    # assign: constant ties and aliases become explicit gates
    for lhs, rhs in _ASSIGN.findall(text):
        o = net(lhs)
        if rhs in ("1'b0", "1'b1"):
            src = net(rhs)
        else:
            src = net(rhs)
        c.add_gate("BUF", "assign_%s" % lhs.replace("\\", ""), [src], o)

    clock_names = {n for n in ins if n.upper() in ("CK", "CLK", "CLOCK")}
    c.pis = [c.add_net(n) for n in ins if n not in clock_names]
    c.pos = [c.add_net(n) for n in outs]
    c.clocks = [c.add_net(n) for n in sorted(clock_names)]
    c.index()

    const0 = c.add_net("1'b0")
    c.add_net("1'b1")
    src = set(c.pis) | set(c.clocks) | {const0, c.net_id["1'b1"]}
    for gi in c.dffs:
        src.add(c.gates[gi].out)
    undriven = sorted({n for g in c.gates for n in g.ins
                       if n not in src and c.driver.get(n) is None})
    uset = set(undriven)
    for g in c.gates:
        g.ins = [const0 if n in uset else n for n in g.ins]
    c.tied_low = [c.nets[n] for n in undriven]
    c.index()
    seen, multi = {}, {}
    for gi, g in enumerate(c.gates):
        if g.out in seen:
            multi.setdefault(c.nets[g.out], []).append(g.name)
        seen[g.out] = gi
    c.multi_driven = {k: v for k, v in multi.items()}
    return c


def load_trit(name: str) -> Circuit:
    return parse_trit(os.path.join(TRIT_DIR, name + ".v"), name)


def trit_names():
    """Vendored TRIT Trojan benchmarks, in the declared sample order (ID-29)."""
    return sorted(f[:-2] for f in os.listdir(TRIT_DIR)
                  if f.endswith(".v") and not f.startswith("golden_"))


def golden_names():
    return sorted(f[:-2] for f in os.listdir(TRIT_DIR)
                  if f.startswith("golden_") and f.endswith(".v"))


def parse_log(name: str) -> dict:
    """The generator's own ground truth: victim signal(s) and trigger list."""
    return parse_log_path(os.path.join(TRIT_DIR, name + ".log.txt"))


def parse_log_path(path: str) -> dict:
    """:func:`parse_log` addressed by path, for corpora outside ``TRIT_DIR``.

    The vendored sample is flat (``<name>.v`` beside ``<name>.log.txt``); the
    full suite ships one directory per benchmark. Same parser either way --
    ``parse_log`` delegates here so there is only one copy of the format.
    """
    if not os.path.exists(path):
        return {}
    text = open(path, encoding="utf-8", errors="replace").read()
    out = {"victims": [], "triggers": [], "type": ""}
    m = re.search(r"Type:\s*(.+)", text)
    if m:
        out["type"] = m.group(1).strip()
    m = re.search(r"alters the following signal\(s\)\.\.\.\s*\n(.+?)\n\s*\n?"
                  r"Activation", text, re.S)
    if m:
        out["victims"] = m.group(1).split()
    m = re.search(r"triggered by the following internal signals\.\.\.\s*\n(.+?)\n",
                  text, re.S)
    if m:
        out["triggers"] = m.group(1).split()
    return out
