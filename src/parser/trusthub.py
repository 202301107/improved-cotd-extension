"""Trust-Hub chip-level netlist importer (SAED-style standard cells).

Reads the s-series Trojan benchmarks in ``netlists/trusthub/`` into this
repo's :class:`Circuit`.  Every SAED cell is synthesised from this repo's own
2-input cell library through ``__th`` helper nets, so the whole existing
pipeline (SCOAP, COTD, the smartatpg bridge) works unchanged; each recipe's
truth table is pinned exhaustively by test against an independent restatement
of the SAED function (DECISIONS.md ID-19).

Cells with no public functional definition in the source repo (its
``verilog_lib.v`` is port shells only) are modelled from Synopsys SAED
conventions and the choice is documented:

* ``ISOLANDX1``  Q = D & ISO           (isolation AND -- the name says it)
* ``LSDNX1``     Q = D                 (level shifter = buffer, one input)
* ``LSDNENX1``   Q = D & ~ENB          (trailing B = active-low enable;
                                        disabled output isolates to 0)
* ``NORI3X1``    QN = ~(IN1|IN2|IN3)   (modelled as plain NOR3; the cell is
                                        rare and never part of a Trojan)
* ``OA22X1_S38584`` = OA22X1           (benchmark-local rename)

Sequential cells become this repo's ``DFF`` in the **scan-capture view**
(ID-19, same argument as ID-2): the functional ``D`` pin is kept, ``SI``/
``SE``/``CLK`` are dropped (capture happens with SE=0), a used ``QN`` pin
becomes an explicit NOT of the flop output, and the Q-less ``DFFX2_N`` stores
the inverted data (flop output = the QN net, D wrapped in a NOT).

Trojan ground truth: an instance whose name contains ``troja``
(case-insensitive -- covers the suite's spelling variants) sets ``ht=True`` on
every gate it produces, exactly as this repo's own insertion platform does.
Pipeline modules never read that flag (the ID-5 firewall, extended to this
importer by test).
"""
from __future__ import annotations

import os
import re

from ..circuit import Circuit

TH_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "netlists", "trusthub")

#: The original Phase 13 set (kept as its own list so REPORT_A can quote the
#: 7-benchmark statistics alongside the enlarged ones -- never replacing them).
TH_CORE = ["s15850t100", "s35932t100", "s35932t200", "s35932t300",
           "s38417t100", "s38417t200", "s38417t300"]
#: Added in Phase 13b: a new ISCAS-89 family (s38584) and a new design family
#: (rs232, the external analogue of this project's wb_uart).  Inclusion was
#: decided on parse-ability BEFORE any result was seen (ID-27).
TH_EXTRA = ["s38584t100", "s38584t200", "s38584t300",
            "rs232t1000", "rs232t1100", "rs232t1200", "rs232t1300",
            "rs232t1400", "rs232t1500", "rs232t1600"]
TH_BENCHMARKS = TH_CORE + TH_EXTRA

HELPER = "__th"


def multi_driver_report(circuit):
    """The pre-declared well-formedness criterion, in one place (ID-32).

    A benchmark whose netlist drives a net from more than one gate is not
    electrically well formed: it has no defined logic function, this project's
    evaluator cannot simulate it, and the vendored parser rejects it outright
    (``ParseError: line 'carry[31]' driven twice``).  Such a benchmark fails
    the *import* criterion that was declared before any result was seen, so it
    is excluded as an import failure with its mechanism recorded -- never as an
    outcome-based drop.

    Returns ``(n_nets, detail)``; ``n_nets == 0`` means well formed.
    """
    md = getattr(circuit, "multi_driven", {}) or {}
    if not md:
        return 0, ""
    k = sorted(md)[0]
    return len(md), ("%d nets multi-driven, e.g. %s by %d gates"
                     % (len(md), k, len(md[k]) + 1))


def well_formed_benchmarks(names=None):
    """``(kept, excluded)`` over *names*, applying the criterion above.

    Both Phase 13 and Phase 13b route through this, so the two scripts cannot
    disagree about which benchmarks are importable -- the drift that let
    ``s38584t300`` reach the vendored parser and abort a clean full run.
    """
    kept, excluded = [], []
    for name in (TH_BENCHMARKS if names is None else names):
        n, detail = multi_driver_report(load_trusthub(name))
        (excluded.append((name, n, detail)) if n else kept.append(name))
    return kept, excluded

# recipe: list of (helper_suffix_or_"", our_cell, [operands]) where an operand
# is an input PORT NAME (str, resolved via the instance's connections) or a
# previous helper suffix (prefixed "@").  The "" entry drives the output pin.
def _tree(cell, ports, invert=False):
    """Balanced 2-input tree over ports, optionally inverted at the root."""
    steps, cur, idx = [], list(ports), 0
    while len(cur) > 1:
        nxt = []
        for i in range(0, len(cur) - 1, 2):
            suffix = "_t%d" % idx
            idx += 1
            steps.append((suffix, cell, [cur[i], cur[i + 1]]))
            nxt.append("@" + suffix)
        if len(cur) % 2:
            nxt.append(cur[-1])
        cur = nxt
    if invert:
        steps.append(("", "NOT", [cur[0]]))
    else:
        # retype the final step to drive the output directly
        if steps:
            last = steps.pop()
            steps.append(("", last[1], last[2]))
        else:
            steps.append(("", "BUF", [cur[0]]))
    return steps


def _ao(pairs, extra, invert):
    """(a&b) | (c&d) | ... | extra..., optionally inverted (AO/AOI family)."""
    steps, ors = [], []
    for i, (a, b) in enumerate(pairs):
        steps.append(("_p%d" % i, "AND", [a, b]))
        ors.append("@_p%d" % i)
    ors += extra
    tail = _tree("OR", ors, invert=invert)
    return steps + tail


def _oa(pairs, extra, invert):
    steps, ands = [], []
    for i, (a, b) in enumerate(pairs):
        steps.append(("_p%d" % i, "OR", [a, b]))
        ands.append("@_p%d" % i)
    ands += extra
    tail = _tree("AND", ands, invert=invert)
    return steps + tail


I = ["IN1", "IN2", "IN3", "IN4", "IN5", "IN6"]

TH_CELLS = {
    # name: (output pin, recipe)
    "INVX0": ("QN", [("", "NOT", ["IN"])]),
    "INVX8_S": ("QN", [("", "NOT", ["IN"])]),
    "NBUFFX2": ("Q", [("", "BUF", ["IN"])]),
    "LSDNX1": ("Q", [("", "BUF", ["D"])]),
    "ISOLANDX1": ("Q", [("", "AND", ["D", "ISO"])]),
    "LSDNENX1": ("Q", [("_n", "NOT", ["ENB"]), ("", "AND", ["D", "@_n"])]),
    "MUX21X1": ("Q", [("", "MUX", ["IN1", "IN2", "S"])]),
    "MUX21X2": ("Q", [("", "MUX", ["IN1", "IN2", "S"])]),
    "OA22X1_S38584": ("Q", _oa([(I[0], I[1]), (I[2], I[3])], [], False)),
    "NORI3X1": ("QN", _tree("OR", I[:3], invert=True)),
}
for n in (2, 3, 4):
    TH_CELLS["AND%dX1" % n] = ("Q", _tree("AND", I[:n]))
    TH_CELLS["AND%dX2" % n] = ("Q", _tree("AND", I[:n]))
    TH_CELLS["AND%dX4" % n] = ("Q", _tree("AND", I[:n]))
    TH_CELLS["OR%dX1" % n] = ("Q", _tree("OR", I[:n]))
    TH_CELLS["NAND%dX0" % n] = ("QN", _tree("AND", I[:n], invert=True))
    TH_CELLS["NAND%dX1" % n] = ("QN", _tree("AND", I[:n], invert=True))
    TH_CELLS["NAND%dX4" % n] = ("QN", _tree("AND", I[:n], invert=True))
    TH_CELLS["NOR%dX0" % n] = ("QN", _tree("OR", I[:n], invert=True))
    TH_CELLS["NOR%dX1" % n] = ("QN", _tree("OR", I[:n], invert=True))
    TH_CELLS["NOR%dX2" % n] = ("QN", _tree("OR", I[:n], invert=True))
    TH_CELLS["XOR%dX1" % n] = ("Q", _tree("XOR", I[:n]))
    TH_CELLS["XNOR%dX1" % n] = ("Q", _tree("XOR", I[:n], invert=True))
for name, inv in (("AO", False), ("AOI", True)):
    TH_CELLS["%s21X1" % name] = ("QN" if inv else "Q",
                                 _ao([(I[0], I[1])], [I[2]], inv))
    TH_CELLS["%s22X1" % name] = ("QN" if inv else "Q",
                                 _ao([(I[0], I[1]), (I[2], I[3])], [], inv))
    TH_CELLS["%s221X1" % name] = ("QN" if inv else "Q",
                                  _ao([(I[0], I[1]), (I[2], I[3])], [I[4]], inv))
    TH_CELLS["%s222X1" % name] = ("QN" if inv else "Q",
                                  _ao([(I[0], I[1]), (I[2], I[3]),
                                       (I[4], I[5])], [], inv))
for name, inv in (("OA", False), ("OAI", True)):
    TH_CELLS["%s21X1" % name] = ("QN" if inv else "Q",
                                 _oa([(I[0], I[1])], [I[2]], inv))
    TH_CELLS["%s22X1" % name] = ("QN" if inv else "Q",
                                 _oa([(I[0], I[1]), (I[2], I[3])], [], inv))
    TH_CELLS["%s221X1" % name] = ("QN" if inv else "Q",
                                  _oa([(I[0], I[1]), (I[2], I[3])], [I[4]], inv))
    TH_CELLS["%s222X1" % name] = ("QN" if inv else "Q",
                                  _oa([(I[0], I[1]), (I[2], I[3]),
                                       (I[4], I[5])], [], inv))

# ---------------------------------------------------------------------------
# The "_RS" cell family used by the rs232 benchmarks (and BUFX1/HADDX1 from
# s38584).  Same functions as the main family but an entirely different port
# convention -- A/B/C/D/Y and A0/A1/B0/B1/Y rather than IN1../Q -- so they need
# their own recipes rather than aliases (ID-27).
RS = ["A", "B", "C", "D"]
TH_CELLS["INVX1_RS"] = ("Y", [("", "NOT", ["A"])])
TH_CELLS["BUFX1"] = ("Y", [("", "BUF", ["A"])])
TH_CELLS["BUFX1_RS"] = ("Y", [("", "BUF", ["A"])])
TH_CELLS["AND2X1_RS"] = ("Y", _tree("AND", RS[:2]))
TH_CELLS["OR2X1_RS"] = ("Y", _tree("OR", RS[:2]))
TH_CELLS["OR4X1_RS"] = ("Y", _tree("OR", RS[:4]))
TH_CELLS["XOR2X1_RS"] = ("Y", _tree("XOR", RS[:2]))
TH_CELLS["NAND2X1_RS"] = ("Y", _tree("AND", RS[:2], invert=True))
TH_CELLS["NAND3X1_RS"] = ("Y", _tree("AND", RS[:3], invert=True))
TH_CELLS["NAND4X1_RS"] = ("Y", _tree("AND", RS[:4], invert=True))
TH_CELLS["NOR2X1_RS"] = ("Y", _tree("OR", RS[:2], invert=True))
TH_CELLS["MX2X1_RS"] = ("Y", [("", "MUX", ["A", "B", "S0"])])
TH_CELLS["AOI21X1_RS"] = ("Y", _ao([("A0", "A1")], ["B0"], True))
TH_CELLS["AOI22X1_RS"] = ("Y", _ao([("A0", "A1"), ("B0", "B1")], [], True))
TH_CELLS["OAI21X1_RS"] = ("Y", _oa([("A0", "A1")], ["B0"], True))

#: Cells with more than one driven output.  ``TH_MULTI[cell]`` is a list of
#: (output pin, recipe).  HADDX1 is a half adder: SO = A0 xor B0 is the sum and
#: C1 = A0 and B0 is the carry, which the s38584 Trojans chain into a ripple
#: counter.  The vendor library declares C1 as an *input*, which contradicts
#: half-adder semantics and the netlist's own usage -- every C1 net is consumed
#: downstream as a carry -- so usage wins over the (evidently stale) port
#: declaration, and the choice is recorded here (ID-27).
TH_MULTI = {
    "HADDX1": [("SO", [("", "XOR", ["A0", "B0"])]),
               ("C1", [("", "AND", ["A0", "B0"])])],
}

SEQ_CELLS_TH = {"DFFX2", "DFFNX2", "DFFX2_N", "SDFFX1", "SDFFX12",
                "DFFARX1", "SDFFSRX1", "SDFFSRX1_RS"}

_INST = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_\[\]]*)\s*"
                   r"\(([^;]*)\)\s*;", re.S)
_PORT = re.compile(r"\.([A-Za-z0-9]+)\s*\(\s*([^\s)]*)\s*\)")
_DECL = re.compile(r"\b(input|output|wire)\b\s+([^;]+);", re.S)
_BUS = re.compile(r"^\[\s*(\d+)\s*:\s*(\d+)\s*\]\s*(\S+)$")


def parse_trusthub(path: str, name: str = None) -> Circuit:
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
            # Bus declarations: "[7:0] xmit_dataH" must expand to the eight
            # individual bit nets the instantiations actually reference.
            # Without this the bits are undriven and ID-20 would tie eight
            # PRIMARY INPUTS to 0 (ID-28).
            m = _BUS.match(tok)
            if m:
                hi, lo, base = int(m.group(1)), int(m.group(2)), m.group(3)
                step = 1 if hi >= lo else -1
                nets += ["%s[%d]" % (base, i)
                         for i in range(lo, hi + step, step)]
            else:
                nets.append(tok)
        if kind == "input":
            ins += nets
        elif kind == "output":
            outs += nets

    body = text[text.index(");") + 2:]           # skip the module header
    helper_idx = 0
    for cell, inst, ports in _INST.findall(body):
        if cell in ("module", "input", "output", "wire", "endmodule"):
            continue
        conn = dict(_PORT.findall(ports))
        ht = "troja" in inst.lower()

        def net(nm):
            if nm == "1'b0":
                return c.add_net("1'b0")
            if nm == "1'b1":
                return c.add_net("1'b1")
            return c.add_net(nm)

        if cell in SEQ_CELLS_TH:
            d = conn.get("D")
            clk = net(conn.get("CLK") or conn.get("CK") or "CK")
            q, qn = conn.get("Q"), conn.get("QN")
            if qn == "":
                qn = None                        # .QN() -- unconnected pin
            if q == "":
                q = None
            if q is None and qn is not None:
                # only QN used: the flop stores inverted data and its output
                # IS the QN net (DFFX2_N and QN-only scan flops)
                nd = c.add_net("%s%d_nd" % (HELPER, helper_idx))
                helper_idx += 1
                c.add_gate("NOT", inst + "_ninv", [net(d)], nd, ht=ht)
                c.add_gate("DFF", inst, [clk, nd], net(qn), ht=ht)
            else:
                c.add_gate("DFF", inst, [clk, net(d)], net(q), ht=ht)
                if qn is not None:
                    c.add_gate("NOT", inst + "_qn", [net(q)], net(qn), ht=ht)
            continue

        if cell in TH_MULTI:
            for out_pin, recipe in TH_MULTI[cell]:
                if not conn.get(out_pin):
                    continue                     # that output is unconnected
                base = "%s%d_%s" % (HELPER, helper_idx, out_pin)
                helper_idx += 1
                local = {}
                for suffix, kind, operands in recipe:
                    args = [local[o[1:]] if o.startswith("@") else net(conn[o])
                            for o in operands]
                    out = net(conn[out_pin]) if suffix == "" else \
                        c.add_net(base + suffix)
                    if suffix:
                        local[suffix] = out
                    c.add_gate(kind, "%s_%s%s" % (inst, out_pin, suffix),
                               args, out, ht=ht)
            continue

        if cell not in TH_CELLS:
            raise ValueError("unmodelled Trust-Hub cell %r (instance %s)"
                             % (cell, inst))
        out_pin, recipe = TH_CELLS[cell]
        local = {}
        base = "%s%d" % (HELPER, helper_idx)
        helper_idx += 1
        for suffix, kind, operands in recipe:
            args = []
            for op in operands:
                if op.startswith("@"):
                    args.append(local[op[1:]])
                else:
                    if op not in conn:
                        raise ValueError("%s %s: missing port %s"
                                         % (cell, inst, op))
                    args.append(net(conn[op]))
            if suffix == "":
                out = net(conn[out_pin])
            else:
                out = c.add_net(base + suffix)
                local[suffix] = out
            c.add_gate(kind, inst if suffix == "" else base + suffix + "_g",
                       args, out, ht=ht)

    clock_names = {n for n in ins if n.upper() in ("CK", "CLK", "CLOCK")}
    c.pis = [c.add_net(n) for n in ins if n not in clock_names]
    c.pos = [c.add_net(n) for n in outs]
    c.clocks = [c.add_net(n) for n in sorted(clock_names)]
    c.index()

    # Some Trust-Hub files carry consumed-but-undriven nets -- benchmark typos
    # (s35932t300's `TjTrigger` for `Tj_Trigger`, and a dangling `Stage3`).
    # Tie each to constant 0, the standard treatment of a floating net in a
    # pull-down library (DECISIONS.md ID-20).  Recorded on the circuit so the
    # evaluator can report any Trojan whose observability depends on one.
    src = set(c.pis) | set(c.clocks)
    for gi in c.dffs:
        src.add(c.gates[gi].out)
    const0 = c.add_net("1'b0")
    const1 = c.add_net("1'b1")
    src |= {const0, const1}
    undriven = sorted({n for g in c.gates for n in g.ins
                       if n not in src and c.driver.get(n) is None})
    for g in c.gates:
        g.ins = [const0 if n in set(undriven) else n for n in g.ins]
    c.tied_low = [c.nets[n] for n in undriven]
    c.index()
    c.cycle_broken = _break_comb_cycles(c, const0)

    # A net driven by more than one gate is an electrical short: the netlist is
    # not well formed.  Our Circuit model keeps the last writer silently, so
    # this is checked explicitly and recorded (ID-32).
    seen, multi = {}, {}
    for gi, g in enumerate(c.gates):
        if g.out in seen:
            multi.setdefault(c.nets[g.out], []).append(g.name)
        seen[g.out] = gi
    c.multi_driven = {k: v for k, v in multi.items()}
    return c


def _break_comb_cycles(c, const0):
    """Tie combinational back-edges to 0 so the circuit is a DAG (ID-21).

    s38417t300 is a **ring-oscillator** Trojan: 31 inverters wired in a
    combinational cycle, a side-channel (power) payload rather than a logic
    one.  Every stage of this project's pipeline -- SCOAP levelisation, the
    simulators, the .bench export -- assumes a DAG, as does the COTD/GNJ
    method itself.  Rather than drop the benchmark, the feedback edge is cut
    (the consumer pin is retied to constant 0) and the fact recorded: the
    oscillator's *enable* logic is upstream of the cut and completely
    unaffected, so the activation question -- can a vector assemble the
    condition that switches the oscillator on -- is preserved exactly.  What
    is destroyed is only the oscillation itself, which no logic test observes
    anyway.  Returns the list of (gate name, pin) edges cut.
    """
    from ..circuit import is_seq
    cut = []
    while True:
        try:
            c.comb_order()
            return cut
        except ValueError:
            pass
        # Nets whose gates never became ready are exactly the cycle members.
        ordered = set()
        try:
            ordered = set(c.comb_order())
        except ValueError:
            ordered = set(_partial_order(c))
        stuck = [gi for gi, g in enumerate(c.gates)
                 if not is_seq(g.type) and gi not in ordered]
        if not stuck:
            return cut
        # Cut the highest-index unresolved input of the first stuck gate.
        gi = stuck[0]
        g = c.gates[gi]
        stuck_nets = {c.gates[j].out for j in stuck}
        for pin, n in enumerate(g.ins):
            if n in stuck_nets:
                g.ins[pin] = const0
                cut.append((g.name, pin))
                break
        else:
            return cut
        c.index()


def _partial_order(c):
    """comb_order's ready-list walk, tolerating cycles."""
    from ..circuit import is_seq
    known = set(c.pis) | set(c.clocks)
    for n in (c.const0, c.const1):
        if n is not None:
            known.add(n)
    for gi, g in enumerate(c.gates):
        if is_seq(g.type):
            known.add(g.out)
    indeg, ready = {}, []
    for gi, g in enumerate(c.gates):
        if is_seq(g.type):
            continue
        d = sum(1 for n in g.ins
                if n not in known and c.driver.get(n) is not None
                and not is_seq(c.gates[c.driver[n]].type))
        indeg[gi] = d
        if d == 0:
            ready.append(gi)
    order = []
    while ready:
        gi = ready.pop()
        order.append(gi)
        for si, _ in c.fanout(c.gates[gi].out):
            if si in indeg:
                indeg[si] -= 1
                if indeg[si] == 0:
                    ready.append(si)
    return order


def load_trusthub(name: str) -> Circuit:
    return parse_trusthub(os.path.join(TH_DIR, name + ".v"), name)
