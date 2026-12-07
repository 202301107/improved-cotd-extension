#!/usr/bin/env python3
"""PLAN16 WS-6 -- seal held-out-2 before either component is generated.

Writes `heldout/PLAN16_INPUT_HASHES.txt`: the rolling SHA-256 over the two
wholly-unused TRIT-TC families (`c2670`, `c3540`), the exact 100 benchmark
names `random.Random(2222)` draws (50 each, deterministic, reproducible by
re-running this script), and the batch-4 seed range. Run this BEFORE
`plan16_gen_batch4.py` or any read of `benchmarks/inhouse_batch4/`.
"""
import hashlib
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(ROOT, "netlists", "trit_full", "TRIT-TC")
FAMILIES = ("c2670", "c3540")
SEED = 2222
N_PER_FAMILY = 50


def draw():
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    pools = {}
    for fam in FAMILIES:
        pools[fam] = sorted(nm for nm in os.listdir(CORPUS)
                            if name_re.match(nm) and nm.startswith(fam + "_T")
                            and os.path.exists(os.path.join(CORPUS, nm, nm + ".v")))
    rng = random.Random(SEED)
    drawn = []
    for fam in FAMILIES:                     # sorted tuple -> deterministic order
        drawn += sorted(rng.sample(pools[fam], min(N_PER_FAMILY, len(pools[fam]))))
    return pools, drawn


def rolling_hash(pools):
    h = hashlib.sha256()
    for fam in FAMILIES:
        for nm in pools[fam]:
            h.update(nm.encode())
            p = os.path.join(CORPUS, nm, nm + ".v")
            h.update(open(p, "rb").read())
    return h.hexdigest()


def main():
    pools, drawn = draw()
    digest = rolling_hash(pools)
    out = os.path.join(ROOT, "heldout", "PLAN16_INPUT_HASHES.txt")
    lines = [
        "PLAN16 held-out-2 input hashes -- sealed at WS-6, before batch-4 or",
        "the TRIT draw existed on disk\n",
        "TRIT-comb component: c2670 + c3540, wholly unused by PLAN13 (ID-90)",
        "  c2670 pool: %d benchmarks, c3540 pool: %d benchmarks"
        % (len(pools["c2670"]), len(pools["c3540"])),
        "  drawn: %d (random.Random(%d), %d per family)"
        % (len(drawn), SEED, N_PER_FAMILY),
        "  rolling SHA-256 over both full family directories (sorted by name):",
        "    " + digest,
        "  drawn benchmark names:",
    ]
    lines += ["    " + nm for nm in drawn]
    lines += [
        "",
        "In-house batch-4 does not exist at seal time; it is generated from",
        "the ID-51 policy at seed base 13000, which is itself the pin -- the",
        "generator is deterministic, so regenerating it reproduces the",
        "population exactly.",
    ]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("wrote", out)
    print("TRIT-comb drawn: %d (%s)" % (len(drawn), ", ".join(FAMILIES)))
    return drawn, digest


if __name__ == "__main__":
    main()
