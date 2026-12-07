"""Configurable hardware-Trojan insertion platform (Section 3 of the paper).

Pipeline, following the paper's description:

1. apply random patterns to the synthesised netlist and measure every signal's
   transition probability;
2. split signals at a threshold -- below it is the **trigger pool**, the rest is
   the **payload pool**;
3. pick the trigger signals, keying each on the value it seldom takes;
4. build the HT (``src/trojan/library.py``) and wire the payload in;
5. **validate**: the trigger output must be justifiable to both 0 and 1, else
   the HT is discarded and another candidate is drawn.

The ground-truth signal set of every accepted HT is recorded so later phases can
score detection and false positives.
"""
from __future__ import annotations

import copy
import json
import math
import os
import random
from dataclasses import asdict, dataclass

from ..benchmarks import RESULTS
from ..circuit import Circuit
from ..sim.justify import SatOracle, justification_sources
from ..sim.scan import reset_nets
from ..sim.simulator import (rare_value, switching_probability,
                            transition_probabilities)

TRIGGER_THRESHOLD = 1e-4        # "transition probability smaller than 1E-04"
TARGET_LOG10 = -26.0            # centre of Table 2's activation probabilities
LOG10_WINDOW = (-40.0, -15.0)   # accepted range for the cone probability

TROJAN_DIR = os.path.join(RESULTS, "trojans")


@dataclass
class Trojan:
    """A validated, inserted hardware Trojan plus its ground truth."""
    name: str
    circuit: str
    kind: str                    # "Comb" or "Seq"
    n_trigger: int
    trigger_nets: list
    trigger_names: list
    rare_values: list
    p_rare: list
    cone_net: int
    trigger_net: int
    victim_net: int
    victim_name: str
    orig_net: int
    gates: list                  # indices of the HT cells
    ht_nets: list
    ht_signals: list             # signal keys, as [kind, ...] lists
    cone_prob: float
    counter_power: int
    activation_prob: float
    n0: int = 0                  # unique cubes justifying the cone output to 0
    n1: int = 0                  # ... and to 1

    @property
    def signal_set(self):
        return {tuple(s) for s in self.ht_signals}

    def to_json(self):
        return json.dumps(asdict(self), indent=1)


def _comb_fanout_cone(c: Circuit, start: int):
    """Nets combinationally reachable from ``start`` (stops at flip-flops)."""
    from ..circuit import is_seq
    seen, stack = {start}, [start]
    while stack:
        n = stack.pop()
        for gi, _ in c.fanout(n):
            g = c.gates[gi]
            if is_seq(g.type) or g.out in seen:
                continue
            seen.add(g.out)
            stack.append(g.out)
    return seen


def analyze_pools(circuit: Circuit, threshold: float = TRIGGER_THRESHOLD,
                  cycles: int = 256, words: int = 64, seed: int = 0,
                  internal_only: bool = True):
    """Random-pattern analysis: (trigger pool, payload pool, p1, ptrans).

    A net qualifies as a trigger candidate when its transition probability is
    below the threshold *and* it is not stuck at a constant -- a stuck net can
    never fire an HT, and its rare-value probability is unmeasurable.

    With ``internal_only`` (the default) the pool is further restricted to nets
    driven by combinational cells, excluding primary inputs and flip-flop
    outputs.  A rarely-toggling flop output is a poor trigger for an attacker:
    in a scan design it is a pseudo primary input, hence fully controllable, so
    keying an HT on it gives away the stealth the HT exists for.  Real stealthy
    HTs -- Trust-Hub's, and Fig. 1 of the GNJ paper -- key on internal
    combinational nets.  See DECISIONS.md V17.
    """
    p1, pt, npat = transition_probabilities(circuit, cycles=cycles, words=words,
                                            seed=seed, hold=reset_nets(circuit))
    banned = set(circuit.clocks)
    banned.update(n for n in (circuit.const0, circuit.const1) if n is not None)
    banned.update(reset_nets(circuit))
    if internal_only:
        banned |= set(circuit.pis)
        banned.update(circuit.gates[gi].out for gi in circuit.dffs)
    tp = switching_probability(p1)
    trigger, payload = [], []
    for n in circuit.active_nets():
        if n in banned:
            payload.append(n)
            continue
        if tp[n] < threshold and 0.0 < p1[n] < 1.0:
            trigger.append(n)
        else:
            payload.append(n)
    return trigger, payload, p1, pt, npat


def probability_window(k: int):
    """Accepted ``log10(prod p_rare)`` range for a k-input trigger cone.

    Centred on Table 2's range for the 6- and 7-input cones the paper uses, and
    widened for wider cones, which are inherently rarer: ANDing 10 signals of
    ~1e-5 each lands near 1e-50, far outside a fixed window.
    """
    lo = min(LOG10_WINDOW[0], -6.0 * k)
    hi = min(LOG10_WINDOW[1], -2.0 * k)
    target = min(max(TARGET_LOG10, lo), hi)
    return lo, hi, target


def _pick_triggers(pool, p1, k, rng, tries=400):
    """Choose k trigger nets whose combined rare-value probability is stealthy.

    Candidate sets are sampled and scored by how close ``log10(prod p_rare)``
    lands to the centre of the accepted window; the best candidate wins.
    """
    lo, hi, target = probability_window(k)
    best, best_err = None, None
    for _ in range(tries):
        sel = rng.sample(pool, k)
        vals = [rare_value(p1[n]) for n in sel]
        ps = [float(p1[n]) if v else float(1.0 - p1[n]) for n, v in zip(sel, vals)]
        if min(ps) <= 0:
            continue
        lp = sum(math.log10(p) for p in ps)
        if not (lo <= lp <= hi):
            continue
        err = abs(lp - target)
        if best_err is None or err < best_err:
            best, best_err = (sel, vals, ps, lp), err
    return best


def _ht_signals(circuit: Circuit, gate_indices):
    sigs = []
    for gi in gate_indices:
        g = circuit.gates[gi]
        sigs.append(("net", g.out))
        for p in range(len(g.ins)):
            sigs.append(("pin", gi, p))
    return sigs


def ht_signal_set(circuit: Circuit):
    """Ground-truth HT signals, read straight off the ``ht`` cell flags.

    An HT signal is a net driven by an HT cell, or an input pin of an HT cell --
    the same "net or pin" population COTD clusters (DECISIONS.md T2), so
    ground truth and prediction are drawn from one set.  Deriving it from the
    flags rather than from stored indices keeps it correct after any structural
    edit.
    """
    out = set()
    for gi, g in enumerate(circuit.gates):
        if not g.ht:
            continue
        out.add(("net", g.out))
        for p in range(len(g.ins)):
            out.add(("pin", gi, p))
    return out


def insert_trojan(circuit: Circuit, kind: str = "Seq", n_trigger: int = 6,
                  seed: int = 0, tj_id: int = None, threshold: float = TRIGGER_THRESHOLD,
                  max_attempts: int = 25, pools=None, verbose: bool = False):
    """Insert one validated HT into a *copy* of ``circuit``.

    Returns ``(tampered_circuit, Trojan)`` or raises RuntimeError if no valid HT
    could be built within ``max_attempts``.
    """
    if pools is None:
        pools = analyze_pools(circuit, threshold, seed=seed)
    trigger_pool, payload_pool, p1, pt, npat = pools
    if len(trigger_pool) < n_trigger:
        raise RuntimeError("%s: trigger pool has only %d nets"
                           % (circuit.name, len(trigger_pool)))
    rng = random.Random(seed)
    clock = circuit.clocks[0]

    for attempt in range(max_attempts):
        pick = _pick_triggers(trigger_pool, p1, n_trigger, rng)
        if pick is None:
            raise RuntimeError("%s: no trigger set in the target probability "
                               "window" % circuit.name)
        sel, vals, ps, lp = pick

        # The victim must not feed the trigger cone, or the payload closes a
        # combinational loop.
        forbidden = set()
        for n in sel:
            forbidden |= _fanin_cone(circuit, n)
        victims = [n for n in payload_pool
                   if n not in forbidden and circuit.driver.get(n) is not None
                   and n not in circuit.clocks]
        if not victims:
            continue
        victim = rng.choice(victims)
        if any(t in _comb_fanout_cone(circuit, victim) for t in sel):
            continue

        tampered = copy.deepcopy(circuit)
        tampered.index()
        tag = "HT%d" % (tj_id if tj_id is not None else seed)
        info = library_insert(tampered, kind, sel, vals, victim, tag, clock)

        oracle = SatOracle(tampered, justification_sources(tampered))
        if not oracle.both_polarities(info["cone"]):
            if verbose:
                print("   attempt %d: cone not justifiable both ways" % attempt)
            continue
        if not oracle.both_polarities(info["trigger"]):
            if verbose:
                print("   attempt %d: trigger not justifiable both ways" % attempt)
            continue
        try:
            tampered.comb_order()
        except ValueError:
            continue

        cone_prob = 10.0 ** lp
        name = "%s_C%d_Tj%dSeq" % (circuit.name, n_trigger, victim) if kind == "Seq" \
            else "%s_C%d_Tj%dComb" % (circuit.name, n_trigger, victim)
        tj = Trojan(
            name=name, circuit=circuit.name, kind=kind, n_trigger=n_trigger,
            trigger_nets=[int(n) for n in sel],
            trigger_names=[circuit.nets[n] for n in sel],
            rare_values=[int(v) for v in vals], p_rare=[float(p) for p in ps],
            cone_net=int(info["cone"]), trigger_net=int(info["trigger"]),
            victim_net=int(victim), victim_name=circuit.nets[victim],
            orig_net=int(info["orig"]), gates=[int(g) for g in info["gates"]],
            ht_nets=sorted({int(tampered.gates[g].out) for g in info["gates"]}),
            ht_signals=[list(s) for s in _ht_signals(tampered, info["gates"])],
            cone_prob=cone_prob, counter_power=info["power"],
            activation_prob=cone_prob ** info["power"],
        )
        return tampered, tj
    raise RuntimeError("%s: no valid HT after %d attempts" % (circuit.name, max_attempts))


def _fanin_cone(c: Circuit, start: int):
    """Nets that combinationally reach ``start`` (stops at flip-flops)."""
    from ..circuit import is_seq
    seen, stack = {start}, [start]
    while stack:
        n = stack.pop()
        gi = c.driver.get(n)
        if gi is None:
            continue
        g = c.gates[gi]
        if is_seq(g.type):
            continue
        for m in g.ins:
            if m not in seen:
                seen.add(m)
                stack.append(m)
    return seen


def library_insert(circuit, kind, sel, vals, victim, tag, clock):
    from .library import insert
    return insert(circuit, kind, sel, vals, victim, tag, clock)


def count_justification_patterns(circuit: Circuit, net: int, attempts: int = 1000,
                                 seed: int = 0):
    """``(#N0, #N1)`` as reported in Table 2 of the paper.

    The number of *unique* cubes found in ``attempts`` justifications of the
    signal to 0 and to 1.  For an AND cone ``#N1`` is 1, because the cone has a
    single satisfying cube -- the signature GNJ exploits.
    """
    from ..sim.justify import Justifier
    j = Justifier(circuit, justification_sources(circuit), seed=seed)
    return (len(j.sat_cubes(net, 0, limit=attempts)),
            len(j.sat_cubes(net, 1, limit=attempts)))


def measure_activation(circuit: Circuit, trigger_net: int, cycles: int = 64,
                       words: int = 16, seed: int = 3):
    """Empirical firing rate of an HT trigger under random patterns.

    `Trojan.activation_prob` is a *product of marginals* -- the same computation
    the paper's Table 2 reports -- and it assumes the trigger signals are
    independent.  They are not, in a structured datapath: rare nets frequently
    share a cause and go rare together, so a cone of them can fire many orders
    of magnitude more often than the product suggests.  This measures what
    actually happens (DECISIONS.md V27).

    Returns ``(fires, observations, empirical_rate)``.
    """
    import numpy as np
    from ..sim.simulator import BitParallelSim
    from ..sim.scan import reset_nets
    sim = BitParallelSim(circuit, words=words, seed=seed, hold=reset_nets(circuit))
    fires = 0
    for _ in range(cycles):
        sim.step()
        fires += int(np.bitwise_count(sim.V[trigger_net]).sum())
    obs = cycles * words * 64
    return fires, obs, fires / obs


def save(tj: Trojan, path: str = None):
    os.makedirs(TROJAN_DIR, exist_ok=True)
    path = path or os.path.join(TROJAN_DIR, tj.name + ".json")
    with open(path, "w") as f:
        f.write(tj.to_json())
    return path


def load(name: str, path: str = None) -> Trojan:
    path = path or os.path.join(TROJAN_DIR, name + ".json")
    with open(path) as f:
        return Trojan(**json.load(f))
