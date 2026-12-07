#!/usr/bin/env python3
"""Builds the illustrative circuit for the explainer video, then inserts a
real validated combinational Trojan into it using the project's own platform
(src/trojan/platform.py) -- a real circuit, a real Trojan, run through the
real pipeline, no hand-authored stand-in values.

Gate-count note: the task's "~30-40 gates" target assumed a trigger could be
built from a handful of moderately-rare nets. The platform's own validity
window (DECISIONS.md: combined trigger probability must land in
[1e-40, 1e-15]) requires each of the n_trigger nets ANDed together to be
individually quite rare, which for a hand-built AND chain means real depth.
Three independent 17-stage chains (51 AND gates) plus ~15 gates of real
combinational logic around them lands near 70 gates -- disclosed here and in
BUILD_NOTES.md as a deliberate accuracy-over-target-size trade-off per the
task's own ACCURACY RULE, not an oversight.
"""
import os
import sys
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))  # repo root
sys.path.insert(0, REPO_ROOT)
os.environ.setdefault("OMP_NUM_THREADS", "4")

from src.circuit import Circuit
from src.trojan.platform import analyze_pools, insert_trojan


def build_circuit():
    c = Circuit("illustrative")

    def PI(name):
        n = c.add_net(name)
        c.pis.append(n)
        return n

    def AND(a, b, name):
        o = c.add_net(name)
        c.add_gate("AND", name + "_g", [a, b], o)
        return o

    def OR(a, b, name):
        o = c.add_net(name)
        c.add_gate("OR", name + "_g", [a, b], o)
        return o

    def XOR(a, b, name):
        o = c.add_net(name)
        c.add_gate("XOR", name + "_g", [a, b], o)
        return o

    def NOT(a, name):
        o = c.add_net(name)
        c.add_gate("NOT", name + "_g", [a], o)
        return o

    def chain(prefix, depth):
        pis = [PI("%s_in%d" % (prefix, i)) for i in range(depth + 1)]
        cur = pis[0]
        for i in range(depth):
            cur = AND(cur, pis[i + 1], "%s_c%d" % (prefix, i))
        return cur, pis

    # three independent rare nets, each ~0.5**17 =~ 7.6e-6 (log10 =~ -5.12)
    r1, _ = chain("r1", 17)
    r2, _ = chain("r2", 17)
    r3, _ = chain("r3", 17)

    # ordinary combinational logic the Trojan hides inside, built on fresh PIs
    b = [PI("b%d" % i) for i in range(8)]
    o1 = OR(b[0], b[1], "o1")
    o2 = OR(b[2], b[3], "o2")
    x1 = XOR(o1, o2, "x1")
    n1 = NOT(b[4], "n1")
    a1 = AND(x1, n1, "a1")
    o3 = OR(a1, b[5], "o3")
    x2 = XOR(o3, b[6], "x2")
    a2 = AND(x2, b[7], "a2")
    o4 = OR(a2, o1, "o4")
    x3 = XOR(o4, x1, "x3")
    a3 = AND(x3, o2, "a3")
    o5 = OR(a3, a1, "o5")
    x4 = XOR(o5, o4, "x4")

    for o in (o3, o4, o5, x4, r1, r2, r3):
        c.pos.append(o)

    clk = c.add_net("clk")
    c.clocks.append(clk)

    c.index()
    return c


def main():
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(out_dir, exist_ok=True)

    c = build_circuit()
    print("circuit: %d gates, %d nets, %d PIs, %d POs" %
         (len(c.gates), len(c.nets), len(c.pis), len(c.pos)))

    import pickle
    last_exc = None
    tampered = tj = None
    for seed in range(50):
        try:
            pools = analyze_pools(c, seed=seed, cycles=1024, words=128)
            if seed == 0:
                print("trigger pool size:", len(pools[0]))
            tampered, tj = insert_trojan(c, kind="Comb", n_trigger=3, seed=seed,
                                         tj_id=seed, pools=pools, verbose=True)
            print("SUCCESS at seed", seed)
            break
        except RuntimeError as e:
            last_exc = e
            continue
    if tj is None:
        raise SystemExit("no valid Trojan found across seeds: %r" % last_exc)

    with open(os.path.join(out_dir, "illustrative_tampered.pkl"), "wb") as f:
        pickle.dump(tampered, f)
    with open(os.path.join(out_dir, "illustrative_trojan.json"), "w") as f:
        f.write(tj.to_json())
    print("Trojan:", tj.name, "trigger_nets=", tj.trigger_names, "cone_prob=%.3e" % tj.cone_prob,
         "activation_prob=%.3e" % tj.activation_prob)
    print("saved to", out_dir)


if __name__ == "__main__":
    main()
