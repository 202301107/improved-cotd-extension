"""Trojan activation and exposure metrics, in two labelled arms.

Evaluation-side module: ground-truth labels (the ``ht`` flag on gates, the
Trojan record) are allowed here and nowhere in the pipeline (ID-5).

The two arms (DECISIONS.md ID-12) — never mixed in any table:

* ``realistic`` — what a fielded chip permits. The Trojan's own flops are NOT
  on the scan chain (V16): their state cannot be scan-loaded (it powers up at
  the reset value, i.e. 0) and their D inputs are NOT capture points. Both the
  input side and the observation side are restricted.
* ``diagnostic`` — the upper bound the exported ATPG view implies: Trojan flop
  state loadable like any scan cell, Trojan flop D observable.

The two frozen metrics (DECISIONS.md ID-11):

* **TAR** (trigger-assembly rate): fraction of the vector budget driving the
  full trigger condition (``cone_net = 1``). Input-side and arm-independent —
  the trigger cone's fan-in contains no Trojan state.
* **EXP** (exposure rate): fraction of the budget where the Trojan *activates*
  (``trigger_net = 1``) AND the payload effect reaches an observation point of
  the arm, measured by forced difference: evaluate with the trigger free vs
  forced inactive, and compare the arm's observation points.
"""
from __future__ import annotations

import numpy as np

from ..bridge.adapter import evaluate_many, observation_points
from ..circuit import SEQ_RESET_VALUE, is_seq, seq_port

ARMS = ("realistic", "diagnostic")


def ht_flops(circuit):
    """(gate index, Q name, D name) of every Trojan flip-flop."""
    out = []
    for gi in circuit.dffs:
        g = circuit.gates[gi]
        if g.ht:
            out.append((gi, circuit.nets[g.out],
                        circuit.nets[g.ins[seq_port(g.type, "D")]]))
    return out


def arm_observation(circuit, arm: str) -> list:
    if arm not in ARMS:
        raise ValueError(arm)
    exclude = {d for _, _, d in ht_flops(circuit)} if arm == "realistic" else ()
    return observation_points(circuit, exclude=exclude)


def arm_rows(circuit, rows, arm: str) -> list:
    """Source rows with the arm's input-side policy applied.

    In the realistic arm a vector cannot scan-load Trojan flops; their state is
    the power-up value 0 (V16) regardless of what the vector says.
    """
    if arm == "diagnostic":
        return rows
    qs = {q for _, q, _ in ht_flops(circuit)}
    return [{k: (0 if k in qs else v) for k, v in row.items()} for row in rows]


def single_vector_metrics(circuit, tj, rows, arm: str) -> dict:
    """TAR / activation / EXP counts for one vector set under one arm."""
    if not rows:
        return dict(arm=arm, n_vectors=0, tar_hits=0, activated=0, exposed=0)
    rows = arm_rows(circuit, rows, arm)
    trig = circuit.nets[tj.trigger_net]
    v1 = evaluate_many(circuit, rows)
    v0 = evaluate_many(circuit, rows, force={trig: 0})
    cone = v1[circuit.nets[tj.cone_net]]
    act = v1[trig]
    diff = np.zeros(len(rows), dtype=bool)
    for o in arm_observation(circuit, arm):
        diff |= v1[o] != v0[o]
    return dict(arm=arm, n_vectors=len(rows),
                tar_hits=int((cone == 1).sum()),
                activated=int((act == 1).sum()),
                exposed=int(((act == 1) & diff).sum()))


# ---------------------------------------------------------------------------
# Sequential machinery: step the real machine with an optional forced net.
# ---------------------------------------------------------------------------
def _latch(circuit, val, state):
    nxt = {}
    for gi in circuit.dffs:
        g = circuit.gates[gi]
        d = val[circuit.nets[g.ins[seq_port(g.type, "D")]]]
        en = g.seq_net("E")
        if en is not None and not val[circuit.nets[en]]:
            d = state[gi]
        rn = g.seq_net("R")
        if rn is not None and val[circuit.nets[rn]]:
            d = SEQ_RESET_VALUE[g.type]
        nxt[gi] = int(d)
    return nxt


def held_run(circuit, tj, row, arm: str, cycles: int = 12):
    """Apply one vector's PIs for ``cycles`` clock cycles on the real machine.

    The scan load sets every non-Trojan flop from the vector; Trojan flops
    follow the arm's policy (realistic: power-up 0; diagnostic: loaded).
    Returns ``(fired, exposed)``: whether ``trigger_net`` ever went 1, and
    whether — comparing against a twin run with the trigger forced 0 — any of
    the arm's observation points ever differed *while or after* firing.
    """
    from ..bridge.adapter import evaluate

    qs = {q for _, q, _ in ht_flops(circuit)}
    pis = {}
    for n in list(circuit.pis) + list(circuit.clocks):
        pis[circuit.nets[n]] = int(row.get(circuit.nets[n], 0))

    def load_state():
        st = {}
        for gi in circuit.dffs:
            q = circuit.nets[circuit.gates[gi].out]
            if arm == "realistic" and q in qs:
                st[gi] = 0
            else:
                st[gi] = int(row.get(q, 0))
        return st

    trig = circuit.nets[tj.trigger_net]
    obs = arm_observation(circuit, arm)
    state_a, state_b = load_state(), load_state()
    fired = exposed = False
    for _ in range(cycles):
        src_a = dict(pis)
        src_a.update({circuit.nets[circuit.gates[gi].out]: v
                      for gi, v in state_a.items()})
        src_b = dict(pis)
        src_b.update({circuit.nets[circuit.gates[gi].out]: v
                      for gi, v in state_b.items()})
        va = evaluate(circuit, src_a)
        vb = evaluate(circuit, src_b, force={trig: 0})
        if va[trig] == 1:
            fired = True
        if any(va[o] != vb[o] for o in obs):
            exposed = True
        state_a = _latch(circuit, va, state_a)
        state_b = _latch(circuit, vb, state_b)
    return fired, fired and exposed


def scan_cycle_run(circuit, tj, row, arm: str, max_cycles: int = 10):
    """Repeated scan-load/capture iterations of one vector (Phase 9, ID-13).

    Realistic sequential activation: every iteration scan-loads the NON-Trojan
    flops from the vector and applies the same PIs, then pulses one capture
    clock.  The Trojan's counter is off the chain, so it *retains* its count
    across iterations -- a vector that assembles the cone therefore walks the
    counter up deterministically, one count per cycle, and fires it without
    any access to Trojan state.  In the diagnostic arm the counter is also
    scan-loadable, so it starts from whatever the vector says.

    The exposure twin (trigger forced 0) shares the counter state -- forcing
    the trigger silences only the payload; the counter's own inputs are
    upstream of it -- so one state walk serves both runs.

    Returns ``(fired_at, exposed_at)``: the first 1-based cycle at which the
    trigger fired / the payload effect reached an arm observation point, or
    ``None``.
    """
    from ..bridge.adapter import evaluate

    hts = ht_flops(circuit)
    qs = {q for _, q, _ in hts}
    base = {}
    for n in list(circuit.pis) + list(circuit.clocks):
        base[circuit.nets[n]] = int(row.get(circuit.nets[n], 0))
    for gi in circuit.dffs:
        q = circuit.nets[circuit.gates[gi].out]
        if q not in qs:
            base[q] = int(row.get(q, 0))

    state = {gi: (int(row.get(q, 0)) if arm == "diagnostic" else 0)
             for gi, q, _ in hts}
    trig = circuit.nets[tj.trigger_net]
    obs = arm_observation(circuit, arm)
    fired_at = exposed_at = None
    for cycle in range(1, max_cycles + 1):
        src = dict(base)
        src.update({circuit.nets[circuit.gates[gi].out]: v
                    for gi, v in state.items()})
        va = evaluate(circuit, src)
        if va[trig] == 1 and fired_at is None:
            fired_at = cycle
        if fired_at is not None and exposed_at is None:
            vb = evaluate(circuit, src, force={trig: 0})
            if any(va[o] != vb[o] for o in obs):
                exposed_at = cycle
        if fired_at is not None and exposed_at is not None:
            break
        nxt = _latch(circuit, va, {gi: v for gi, v in state.items()})
        state = {gi: nxt[gi] for gi, _, _ in hts}
    return fired_at, exposed_at
