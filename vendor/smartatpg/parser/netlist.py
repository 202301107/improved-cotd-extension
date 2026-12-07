"""Netlist parsers: ISCAS'85 gate-level Verilog and ISCAS'89 ``.bench``.

Both formats land in the same :class:`~smartatpg.circuit.circuit.Circuit`, so
nothing downstream ever needs to know which one a circuit came from.

An intermediate ``_Netlist`` builder collects (name, type, inputs) triples in
declaration order; ``_build`` then resolves names to integer ids, wires up
fanout, and levelises.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from ..circuit.circuit import Circuit, CircuitError
from ..circuit.logic import GateType, gate_type_from_name


class ParseError(CircuitError):
    """Raised when a netlist file cannot be understood."""


# --------------------------------------------------------------------------
# Shared builder
# --------------------------------------------------------------------------
class _Netlist:
    """Order-preserving accumulator for parsed declarations."""

    def __init__(self, name: str):
        self.name = name
        self.order: list[str] = []           # every declared line, in file order
        self.types: dict[str, GateType] = {}
        self.inputs: dict[str, list[str]] = {}
        self.pi_names: list[str] = []
        self.po_names: list[str] = []
        # Lines that are pseudo-PI / pseudo-PO only because of the full-scan
        # transform, i.e. the Q and D sides of a flip-flop.
        self.scan_pi_names: list[str] = []
        self.scan_po_names: list[str] = []

    def add_input(self, name: str) -> None:
        if name in self.types:
            raise ParseError(f"{self.name}: primary input {name!r} declared twice")
        self.types[name] = GateType.INPUT
        self.inputs[name] = []
        self.order.append(name)
        self.pi_names.append(name)

    def add_gate(self, name: str, kind: str, fanin: list[str]) -> None:
        if name in self.types:
            raise ParseError(f"{self.name}: line {name!r} driven twice")
        self.types[name] = gate_type_from_name(kind)
        self.inputs[name] = list(fanin)
        self.order.append(name)

    def add_output(self, name: str) -> None:
        self.po_names.append(name)


def _build(nl: _Netlist) -> Circuit:
    """Resolve a ``_Netlist`` into a finalised :class:`Circuit`."""
    name_to_id = {nm: i for i, nm in enumerate(nl.order)}
    n = len(nl.order)

    undriven = {src for ins in nl.inputs.values() for src in ins} - set(name_to_id)
    if undriven:
        raise ParseError(
            f"{nl.name}: {len(undriven)} line(s) used but never driven, "
            f"e.g. {sorted(undriven)[:5]}")

    gate_type = np.fromiter((int(nl.types[nm]) for nm in nl.order),
                            dtype=np.int8, count=n)
    fanin = [tuple(name_to_id[s] for s in nl.inputs[nm]) for nm in nl.order]

    fanout: list[list[int]] = [[] for _ in range(n)]
    for node, sources in enumerate(fanin):
        for src in sources:
            fanout[src].append(node)

    missing_po = [p for p in nl.po_names if p not in name_to_id]
    if missing_po:
        raise ParseError(f"{nl.name}: undeclared primary output(s) {missing_po[:5]}")

    circuit = Circuit(
        name=nl.name,
        node_names=list(nl.order),
        gate_type=gate_type,
        fanin=fanin,
        fanout=[tuple(f) for f in fanout],
        pis=[name_to_id[p] for p in nl.pi_names],
        pos=[name_to_id[p] for p in nl.po_names],
        name_to_id=name_to_id,
        scan_pis=[name_to_id[p] for p in nl.scan_pi_names],
        scan_pos=[name_to_id[p] for p in nl.scan_po_names],
    )
    return circuit.finalize()


# --------------------------------------------------------------------------
# ISCAS'85 Verilog
# --------------------------------------------------------------------------
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"//[^\n]*")
_DECL = re.compile(r"\b(input|output|wire)\b\s+([^;]+);", re.I)
_GATE = re.compile(
    r"^[ \t]*(and|nand|or|nor|xor|xnor|not|buf)\b[ \t]+(\S+)[ \t]*\(([^;]*?)\)[ \t]*;",
    re.I | re.M | re.S,
)
_MODULE = re.compile(r"\bmodule\s+(\w+)", re.I)


def _strip_comments(text: str) -> str:
    return _LINE_COMMENT.sub("", _BLOCK_COMMENT.sub("", text))


def parse_verilog(text: str, name: str | None = None) -> Circuit:
    """Parse the structural-Verilog subset the ISCAS'85 benchmarks use.

    Only gate primitives are supported (``and``, ``nand``, ``or``, ``nor``,
    ``xor``, ``xnor``, ``not``, ``buf``); the first port of each instantiation
    is the output, per Verilog primitive convention.
    """
    text = _strip_comments(text.lstrip("﻿"))
    module = _MODULE.search(text)
    nl = _Netlist(name or (module.group(1) if module else "circuit"))

    declared_inputs: list[str] = []
    declared_outputs: list[str] = []
    for kind, group in _DECL.findall(text):
        names = [t.strip() for t in group.split(",") if t.strip()]
        if kind.lower() == "input":
            declared_inputs.extend(names)
        elif kind.lower() == "output":
            declared_outputs.extend(names)

    if not declared_inputs:
        raise ParseError(f"{nl.name}: no input declaration found")

    for pi in declared_inputs:
        nl.add_input(pi)

    for kind, _instance, ports in _GATE.findall(text):
        tokens = [t.strip() for t in ports.split(",") if t.strip()]
        if len(tokens) < 2:
            raise ParseError(f"{nl.name}: gate {kind} {_instance} has no inputs")
        nl.add_gate(tokens[0], kind, tokens[1:])

    if not nl.order[len(declared_inputs):]:
        raise ParseError(f"{nl.name}: no gate instantiations found")

    for po in declared_outputs:
        nl.add_output(po)
    return _build(nl)


# --------------------------------------------------------------------------
# ISCAS'89 .bench
# --------------------------------------------------------------------------
_BENCH_IO = re.compile(r"^\s*(INPUT|OUTPUT)\s*\(\s*([^)\s]+)\s*\)", re.I)
_BENCH_GATE = re.compile(r"^\s*([^\s=#]+)\s*=\s*([A-Za-z]+)\s*\(([^)]*)\)")
#: Sequential primitives that the full-scan transform replaces.
_SEQUENTIAL = ("DFF", "DFFSR", "DFFRS", "LATCH", "DLATCH")


def parse_bench(text: str, name: str | None = None, scan: bool = True) -> Circuit:
    """Parse the ISCAS ``.bench`` format.

    With ``scan=True`` (the default) every flip-flop is replaced by the
    **full-scan** combinational model PLAN.md Phase 1 asks for: the flop's Q
    output becomes a pseudo-primary-input and its D input becomes a
    pseudo-primary-output.  With ``scan=False`` a flip-flop is an error.

    The ISCAS'89 circuits shipped in this repo are *already* scan-flattened by
    the benchmark distributor and contain no flip-flops at all
    (DECISIONS.md **VD-1**), so in practice this path only fires for
    non-flattened netlists dropped into ``netlists/iscas89/``.
    """
    nl = _Netlist(name or "circuit")
    lines = text.lstrip("﻿").splitlines()

    # Pass 1 — find the flip-flops so their Q outputs can be registered as
    # pseudo-PIs before any combinational gate refers to them.
    flops: list[tuple[str, str]] = []          # (q_output, d_input)
    for lineno, raw in enumerate(lines, start=1):
        gate = _BENCH_GATE.match(raw.split("#", 1)[0].strip())
        if not gate or gate.group(2).upper() not in _SEQUENTIAL:
            continue
        if not scan:
            raise ParseError(
                f"{nl.name}:{lineno}: sequential primitive "
                f"{gate.group(2)!r} found and scan modelling is disabled")
        args = [t.strip() for t in gate.group(3).split(",") if t.strip()]
        if not args:
            raise ParseError(f"{nl.name}:{lineno}: flip-flop {gate.group(1)!r} "
                             "has no data input")
        # For DFFSR-style flops the data input is the last port; for a plain
        # DFF(d) it is the only one.  Either way it is args[-1].
        flops.append((gate.group(1), args[-1]))

    # Pass 2 — the netlist proper.
    pending_outputs: list[str] = []
    seen_outputs: set[str] = set()

    def _declare_output(signal: str) -> None:
        if signal not in seen_outputs:
            seen_outputs.add(signal)
            pending_outputs.append(signal)

    for lineno, raw in enumerate(lines, start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue

        io = _BENCH_IO.match(line)
        if io:
            kind, signal = io.group(1).upper(), io.group(2)
            if kind == "INPUT":
                nl.add_input(signal)
            else:
                _declare_output(signal)
            continue

        gate = _BENCH_GATE.match(line)
        if not gate:
            raise ParseError(f"{nl.name}:{lineno}: cannot parse {raw.strip()!r}")

        out, kind, args = gate.group(1), gate.group(2).upper(), gate.group(3)
        if kind in _SEQUENTIAL:
            # Full-scan model: Q becomes a pseudo-PI; D becomes a pseudo-PO.
            nl.add_input(out)
            nl.scan_pi_names.append(out)
            continue
        sources = [t.strip() for t in args.split(",") if t.strip()]
        if not sources:
            raise ParseError(f"{nl.name}:{lineno}: gate {out!r} has no inputs")
        nl.add_gate(out, kind, sources)

    # Pseudo-POs come after the real ones, mirroring how the pre-flattened
    # ISCAS'89 .bench files order their OUTPUT() declarations.  A flop whose D
    # is driven by another flop's Q still gets a pseudo-PO: that line is a real
    # observation point in the scan chain.
    for _q, d in flops:
        _declare_output(d)
        nl.scan_po_names.append(d)
    for po in pending_outputs:
        nl.add_output(po)

    if not nl.pi_names:
        raise ParseError(f"{nl.name}: no INPUT() declarations found")
    return _build(nl)


# --------------------------------------------------------------------------
# Dispatch
# --------------------------------------------------------------------------
def parse_file(path: str | Path, name: str | None = None) -> Circuit:
    """Parse a netlist, choosing the parser from the file extension."""
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    circuit_name = name or path.stem
    if path.suffix.lower() in (".v", ".verilog", ".vg"):
        return parse_verilog(text, circuit_name)
    if path.suffix.lower() in (".bench", ".isc"):
        return parse_bench(text, circuit_name)
    raise ParseError(f"unknown netlist extension {path.suffix!r} for {path}")
