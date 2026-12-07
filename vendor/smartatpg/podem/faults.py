"""Single stuck-at fault model, fault list generation, and fault collapsing.

A fault sits on a *line*, and a line is either

* a **stem** — a primary input or a gate output, which is a
  :class:`~smartatpg.circuit.circuit.Circuit` node; or
* a **fanout branch** — the wire from a stem with fanout > 1 into one specific
  input pin of one specific gate.

Because branches are not nodes (DECISIONS.md **VD-3**), a branch fault is
addressed as ``(consumer gate, input pin index)``.  A stem fault uses
``pin = -1``.

Two fault sets are produced here:

``all_faults``
    Every stuck-at fault on every line: ``2 * (n_stems + n_branches)``.
``collapsed_faults``
    The equivalence-collapsed list, which is what ATPG actually targets.  The
    counts it produces match the published ISCAS'85 collapsed fault counts
    exactly for all eleven circuits (see ``tests/test_phase2_faults.py``).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..circuit.circuit import Circuit
from ..circuit.logic import CONTROLLED_OUTPUT, CONTROLLING, GateType

STEM = -1


@dataclass(frozen=True, slots=True, order=True)
class Fault:
    """One single stuck-at fault.

    Attributes
    ----------
    site
        For a stem fault, the faulty line's node id.  For a branch fault, the
        node id of the *gate the branch feeds*.
    stuck
        0 or 1.
    pin
        ``STEM`` (-1) for a stem fault, otherwise the input pin index of
        ``site`` that the faulty branch drives.
    """

    site: int
    stuck: int
    pin: int = STEM

    @property
    def is_branch(self) -> bool:
        return self.pin != STEM

    def stem(self, circuit: Circuit) -> int:
        """The node whose value drives this fault's line."""
        return self.site if self.pin == STEM else circuit.fanin[self.site][self.pin]

    def describe(self, circuit: Circuit) -> str:
        if self.pin == STEM:
            return f"{circuit.node_names[self.site]}/{self.stuck}"
        src = circuit.node_names[circuit.fanin[self.site][self.pin]]
        return f"{src}->{circuit.node_names[self.site]}.{self.pin}/{self.stuck}"


# --------------------------------------------------------------------------
# Fault list generation
# --------------------------------------------------------------------------
def branch_pins(circuit: Circuit) -> list[tuple[int, int]]:
    """Every fanout branch, as ``(consumer gate, input pin)`` pairs."""
    out: list[tuple[int, int]] = []
    for stem in range(circuit.n_nodes):
        if circuit.fanout_count[stem] <= 1:
            continue
        for succ, pin in zip(circuit.fanout[stem], circuit.pin_of_fanout[stem]):
            out.append((succ, pin))
    return out


def all_faults(circuit: Circuit) -> list[Fault]:
    """The complete uncollapsed single stuck-at fault universe."""
    faults = [Fault(node, sv) for node in range(circuit.n_nodes) for sv in (0, 1)]
    faults += [Fault(gate, sv, pin) for gate, pin in branch_pins(circuit)
               for sv in (0, 1)]
    return faults


def checkpoint_faults(circuit: Circuit) -> list[Fault]:
    """Faults on the checkpoints only: primary inputs and fanout branches.

    Kept for reference and for cross-checking the collapsed list — a test set
    detecting every checkpoint fault detects every fault in the circuit
    (the checkpoint theorem), but this is *not* the list ATPG targets here
    (DECISIONS.md **VD-7**).
    """
    faults = [Fault(pi, sv) for pi in circuit.pis for sv in (0, 1)]
    faults += [Fault(gate, sv, pin) for gate, pin in branch_pins(circuit)
               for sv in (0, 1)]
    return faults


# --------------------------------------------------------------------------
# Equivalence collapsing
# --------------------------------------------------------------------------
def _input_line_fault(circuit: Circuit, gate: int, pin: int, stuck: int) -> Fault:
    """The fault on the line feeding ``pin`` of ``gate``.

    That line is a branch if the driver fans out, otherwise it is the driver's
    own stem line.
    """
    src = circuit.fanin[gate][pin]
    if circuit.fanout_count[src] > 1:
        return Fault(gate, stuck, pin)
    return Fault(src, stuck, STEM)


def equivalence_classes(circuit: Circuit) -> list[list[Fault]]:
    """Group every fault into its structural equivalence class.

    Equivalence rules, applied per gate:

    * **AND / NAND / OR / NOR** — a stuck-at-*controlling* fault on any input
      forces the output, so all input stuck-at-c faults are equivalent to each
      other and to the output stuck-at-(controlled output) fault.
    * **NOT** — input sa0 equals output sa1, and input sa1 equals output sa0.
    * **BUF** — input sa*v* equals output sa*v*.
    * **XOR / XNOR** — no equivalences; every input assignment is observable.

    Classes are merged transitively with union-find, which matters for chains
    of same-family gates (an AND feeding an AND merges the two classes through
    the shared intermediate line).
    """
    faults = all_faults(circuit)
    index = {f: i for i, f in enumerate(faults)}
    parent = list(range(len(faults)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    for gate in range(circuit.n_nodes):
        gtype = circuit.type_of(gate)
        arity = int(circuit.fanin_count[gate])

        if gtype in (GateType.AND, GateType.NAND, GateType.OR, GateType.NOR):
            control = CONTROLLING[gtype]
            out_fault = Fault(gate, CONTROLLED_OUTPUT[gtype], STEM)
            for pin in range(arity):
                union(index[out_fault],
                      index[_input_line_fault(circuit, gate, pin, control)])

        elif gtype is GateType.NOT:
            for stuck in (0, 1):
                union(index[Fault(gate, 1 - stuck, STEM)],
                      index[_input_line_fault(circuit, gate, 0, stuck)])

        elif gtype is GateType.BUF:
            for stuck in (0, 1):
                union(index[Fault(gate, stuck, STEM)],
                      index[_input_line_fault(circuit, gate, 0, stuck)])

        # XOR / XNOR / INPUT: no equivalences.

    groups: dict[int, list[Fault]] = {}
    for i, fault in enumerate(faults):
        groups.setdefault(find(i), []).append(fault)
    return list(groups.values())


def _downstream_key(circuit: Circuit, fault: Fault) -> tuple:
    """Sort key that ranks a fault by how far downstream its line sits.

    A branch is placed immediately after its stem (``2 * level + 1``), and a
    gate output is at ``2 * level`` of a strictly greater level, so the gate
    output always wins over any of its input lines.  The remaining components
    only break ties deterministically.
    """
    if fault.pin == STEM:
        return (2 * int(circuit.level[fault.site]), fault.site, fault.pin, fault.stuck)
    src = circuit.fanin[fault.site][fault.pin]
    return (2 * int(circuit.level[src]) + 1, fault.site, fault.pin, fault.stuck)


def collapsed_faults(circuit: Circuit) -> list[Fault]:
    """The equivalence-collapsed fault list, one representative per class.

    The representative kept is the most downstream fault in its class — the
    conventional "collapse toward the gate output" choice (DECISIONS.md
    **VD-7**).  Returned in circuit order so runs are reproducible.
    """
    representatives = [max(group, key=lambda f: _downstream_key(circuit, f))
                       for group in equivalence_classes(circuit)]
    return sorted(representatives, key=lambda f: _downstream_key(circuit, f))


def fault_count_summary(circuit: Circuit) -> dict[str, int]:
    """Fault-universe sizes for one circuit, for reports and tests."""
    return {
        "stems": circuit.n_nodes,
        "branches": len(branch_pins(circuit)),
        "all": len(all_faults(circuit)),
        "checkpoint": len(checkpoint_faults(circuit)),
        "collapsed": len(collapsed_faults(circuit)),
    }
