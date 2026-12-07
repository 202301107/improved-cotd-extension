"""Ground-truth analysis of imported Trust-Hub Trojans (evaluation side).

Labels (``gate.ht``, set by the importer from the instance-name convention)
are read HERE and in scripts only -- the ID-5 firewall, extended to Trust-Hub
by ID-18's test.

External Trojans do not come with this repo's Trojan record, so the activation
objective is derived structurally + empirically (ID-18):

* **internal nets** -- Trojan gate outputs consumed only by Trojan gates;
* **injection points** -- Trojan gate outputs consumed by genuine gates or
  driving primary outputs (the payload boundary);
* **leaves** -- genuine nets feeding Trojan gates;
* **trigger net** -- the *most selective* internal net: the one whose rarer
  value has the lowest probability under random simulation of the genuine
  input space (uniform PIs and flop states, Trojan flops at reset).  Its rare
  value is the **activation value**.  This is the stealthiness argument run
  backwards, and it needs no reading of the benchmark's documentation.
* the same simulation yields each injection point's **quiescent value**
  (its majority value), used for forced-difference exposure.

A Trojan with no internal nets (payload-only structure) falls back to the
most selective injection point.  Everything is recorded per benchmark, and
benchmarks where the derivation is degenerate (an always-on trigger, a
scan-enable tap) are reported as such rather than dropped.
"""
from __future__ import annotations

import numpy as np

from ..bridge.adapter import evaluate_many
from ..circuit import is_seq, seq_port

RNG_SEED = 11
N_SIM = 4096


def trojan_gates(circuit):
    return [gi for gi, g in enumerate(circuit.gates) if g.ht]


def trojan_parts(circuit):
    """(internal nets, injection nets, leaf nets, trojan flop q/d names)."""
    tset = set(trojan_gates(circuit))
    t_out = {circuit.gates[gi].out for gi in tset}
    internal, injection = [], []
    for gi in tset:
        g = circuit.gates[gi]
        consumers = circuit.fanout(g.out)
        genuine = [ci for ci, _ in consumers if ci not in tset]
        if g.out in circuit.pos or genuine:
            injection.append(g.out)
        else:
            internal.append(g.out)
    leaves = sorted({n for gi in tset for n in circuit.gates[gi].ins
                     if n not in t_out
                     and circuit.driver.get(n) is not None
                     or n in set(circuit.pis)})
    leaves = [n for n in leaves if n not in t_out]
    flops = [(circuit.nets[circuit.gates[gi].out],
              circuit.nets[circuit.gates[gi].ins[
                  seq_port(circuit.gates[gi].type, "D")]])
             for gi in tset if is_seq(circuit.gates[gi].type)]
    return internal, injection, leaves, flops


def random_rows(circuit, n=N_SIM, seed=RNG_SEED, reset_ht=True):
    rng = np.random.default_rng(seed)
    qs = {circuit.nets[circuit.gates[gi].out]
          for gi in trojan_gates(circuit) if is_seq(circuit.gates[gi].type)}
    names = [circuit.nets[m] for m in circuit.pis]
    names += [circuit.nets[circuit.gates[gi].out] for gi in circuit.dffs]
    rows = []
    for _ in range(n):
        row = {nm: int(v) for nm, v in zip(names, rng.integers(0, 2, len(names)))}
        if reset_ht:
            for q in qs:
                row[q] = 0
        rows.append(row)
    return rows


def _troj_cone(circuit, net, tset, memo):
    """(cone size, contains Trojan state) of the Trojan-only fan-in of ``net``.

    Stops at Trojan flip-flops and reports whether it met one: a candidate
    whose cone contains Trojan state is not a *combinational* trigger
    condition, and its assembly would depend on the arm (ID-23).
    """
    if net in memo:
        return memo[net]
    memo[net] = (0, False)                          # cycle guard
    gi = circuit.driver.get(net)
    if gi is None or gi not in tset:
        memo[net] = (0, False)
        return memo[net]
    if is_seq(circuit.gates[gi].type):
        memo[net] = (1, True)
        return memo[net]
    size, stateful = 1, False
    for m in circuit.gates[gi].ins:
        sz, st = _troj_cone(circuit, m, tset, memo)
        size += sz
        stateful = stateful or st
    memo[net] = (size, stateful)
    return memo[net]


def _reaches(circuit, start, goals, tset):
    """Is any goal net reachable from ``start`` through combinational logic?"""
    from ..circuit import is_seq
    seen, stack = set(), [start]
    goals = set(goals)
    while stack:
        n = stack.pop()
        if n in seen:
            continue
        seen.add(n)
        if n in goals and n != start:
            return True
        for ci, _ in circuit.fanout(n):
            g = circuit.gates[ci]
            if is_seq(g.type):
                continue                            # capture view cuts here
            if g.out in goals:
                return True
            stack.append(g.out)
    return False


def analyze_trojan(circuit, n=N_SIM):
    """The derived activation objective plus the empirical profile.

    Trigger rule (ID-18): among all Trojan gate outputs, take those whose
    rare value is genuinely selective (rare-value probability < 0.05 under
    random simulation of the genuine input space) and pick the one with the
    largest **Trojan-only fan-in cone** -- the root of the Trojan's own
    conjunction.  Rarity excludes payload nets, which mix in a genuine signal
    and sit near 50%; cone size then picks the conjunction root over its own
    sub-terms.  With no selective net (an always-on Trojan) the rule falls
    back to the largest cone and the benchmark is flagged.
    """
    internal, injection, leaves, flops = trojan_parts(circuit)
    tset = set(trojan_gates(circuit))
    rows = random_rows(circuit, n)
    val = evaluate_many(circuit, rows)

    def rarity(net):
        p1 = float(val[circuit.nets[net]].mean())
        rare = 1 if p1 <= 0.5 else 0
        return (p1 if rare else 1 - p1), rare

    # A conjunction root is never a single-input gate: inverter/buffer chains
    # (the ring oscillator's 31 stages, payload strength buffers) inherit a
    # huge cone without being a condition.  Require fan-in >= 2.
    cands = [circuit.gates[gi].out for gi in tset
             if not is_seq(circuit.gates[gi].type)
             and len(circuit.gates[gi].ins) >= 2]
    if not cands:
        cands = [circuit.gates[gi].out for gi in tset
                 if not is_seq(circuit.gates[gi].type)]
    memo = {}
    scored = []
    for nn in cands:
        p_rare, rare = rarity(nn)
        cone, stateful = _troj_cone(circuit, nn, tset, memo)
        scored.append((p_rare, rare, cone, stateful, nn))
    # A trigger whose cone contains Trojan state is not assemblable in one
    # capture cycle and would make TAR arm-dependent (ID-23), so prefer the
    # purely combinational conjunction roots; fall back only if none exist.
    comb_only = [x for x in scored if not x[3]]
    selective = [x for x in (comb_only or scored) if x[0] < 0.05]
    pool = selective or comb_only or scored
    p_rare, rare_value, cone, stateful, trigger = max(
        pool, key=lambda x: (x[2], -x[0]))

    quiescent = {circuit.nets[nn]: int(round(float(
        val[circuit.nets[nn]].mean()))) for nn in injection}
    # Does the trigger reach a payload boundary without crossing a flop?  If
    # not, the Trojan is clock-gated or state-latched and its exposure is not
    # expressible in the single-cycle capture view (reported, not hidden).
    reaches = bool(injection) and (trigger in injection
                                   or _reaches(circuit, trigger, injection, tset))

    # Why a Trojan may be non-evaluable for EXPOSURE in the capture view.
    # Each is a property of the external benchmark, reported per row (ID-22).
    if injection and reaches:
        kind = "logic_payload"
    elif not injection:
        ring = bool(getattr(circuit, "cycle_broken", []))
        tied = set(getattr(circuit, "tied_low", []))
        scan_named = any("_Tj_Payload" in circuit.nets[nn] or "Trojan" in
                         circuit.nets[nn] for nn in internal)
        if ring:
            kind = "side_channel_ring_oscillator"
        elif tied:
            kind = "payload_unreachable_in_source"
        elif scan_named:
            kind = "payload_via_scan_chain"
        else:
            kind = "payload_not_in_capture_view"
    else:
        kind = "trigger_behind_state"
    return dict(trigger_net=trigger, rare_value=rare_value,
                trigger_rarity=p_rare, trigger_cone=cone,
                internal=internal, injection=injection, leaves=leaves,
                ht_flops=flops, quiescent=quiescent,
                trigger_behind_state=stateful,
                always_on=not selective, payload_kind=kind,
                exposure_evaluable=(kind == "logic_payload"),
                capture_view_cut=bool(injection) and not reaches,
                cycle_broken=list(getattr(circuit, "cycle_broken", [])),
                tied_low=list(getattr(circuit, "tied_low", [])))


def exposure_metrics(circuit, info, rows, arm):
    """TAR / activation / EXP for external Trojans, forced-difference.

    Activation = trigger at its rare value.  Exposure = at least one arm
    observation point differs when every injection net is forced to its
    quiescent value (the Trojan silenced), given activation.
    """
    from .exposure import arm_observation, ht_flops as _hf  # noqa: F401
    from ..bridge.adapter import observation_points
    if not rows:
        return dict(arm=arm, n_vectors=0, tar_hits=0, exposed=0)
    if arm == "realistic":
        qs = {q for q, _ in info["ht_flops"]}
        rows = [{k: (0 if k in qs else v) for k, v in r.items()} for r in rows]
        exclude = {d for _, d in info["ht_flops"]}
    else:
        exclude = set()
    trig = circuit.nets[info["trigger_net"]]
    v1 = evaluate_many(circuit, rows)
    v0 = evaluate_many(circuit, rows, force=dict(info["quiescent"]))
    hit = v1[trig] == info["rare_value"]
    diff = np.zeros(len(rows), dtype=bool)
    for o in observation_points(circuit, exclude=exclude):
        diff |= v1[o] != v0[o]
    return dict(arm=arm, n_vectors=len(rows), tar_hits=int(hit.sum()),
                exposed=int((hit & diff).sum()))
