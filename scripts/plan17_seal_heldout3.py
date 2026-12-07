#!/usr/bin/env python3
"""PLAN17 WS-2 -- seal held-out-3 before either component is generated.

**Remaining TRIT-TC strata, reported honestly.** All 8 TRIT-TC families in
the downloaded corpus have now had SOME benchmarks drawn: PLAN13 drew 10
each from `c5315, c6288, s13207, s1423, s15850, s35932` (60 total, ID-90);
PLAN16 drew 50 each from `c2670, c3540` (100 total, the two families PLAN13
never touched at all, ID-90/PLAN16_MANIFEST). **No wholly-untouched family
remains.** What remains is the UNDRAWN benchmarks within each family:

    c2670:    100 total - 50 drawn  =  50 remain
    c3540:    100 total - 50 drawn  =  50 remain
    c5315:    110 total - 10 drawn  = 100 remain
    c6288:    110 total - 10 drawn  = 100 remain
    s13207:    40 total - 10 drawn  =  30 remain
    s1423:     40 total - 10 drawn  =  30 remain
    s15850:    40 total - 10 drawn  =  30 remain
    s35932:    40 total - 10 drawn  =  30 remain

420 benchmarks remain across all 8 families, the smallest per-family pool
being 30 -- held-out-3 draws **10 per family** (80 total), the same
per-family count PLAN13's original rule used, comfortably inside every
family's remaining pool, explicitly excluding every benchmark name already
drawn by either PLAN13 or PLAN16 (not just family-level exclusion, since
6 of the 8 families are only partially drawn).

Writes `heldout/PLAN17_INPUT_HASHES.txt`. Run BEFORE `plan17_gen_batch5.py`
or any read of `benchmarks/inhouse_batch5/`.
"""
import hashlib
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(ROOT, "netlists", "trit_full", "TRIT-TC")
FAMILIES = ("c2670", "c3540", "c5315", "c6288", "s13207", "s1423", "s15850", "s35932")
SEED = 3333
N_PER_FAMILY = 10


def _already_drawn():
    """Every TRIT-TC benchmark name already spent by PLAN13 or PLAN16."""
    drawn = set()
    p13 = os.path.join(ROOT, "results", "plan13_heldout_trit.csv")
    if os.path.exists(p13):
        for b in pd.read_csv(p13).benchmark:
            if "/" in str(b):
                drawn.add(b.split("/", 1)[1])
    hashes16 = os.path.join(ROOT, "heldout", "PLAN16_INPUT_HASHES.txt")
    if os.path.exists(hashes16):
        for line in open(hashes16, encoding="utf-8"):
            line = line.strip()
            if re.match(r"^(c2670|c3540)_T\d+$", line):
                drawn.add(line)
    return drawn


def draw():
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    already = _already_drawn()
    pools = {}
    for fam in FAMILIES:
        pool = sorted(nm for nm in os.listdir(CORPUS)
                      if name_re.match(nm) and nm.startswith(fam + "_T")
                      and nm not in already
                      and os.path.exists(os.path.join(CORPUS, nm, nm + ".v")))
        pools[fam] = pool

    rng = random.Random(SEED)
    drawn = []
    for fam in FAMILIES:
        drawn += sorted(rng.sample(pools[fam], min(N_PER_FAMILY, len(pools[fam]))))
    return pools, drawn, already


def rolling_hash(pools, drawn):
    h = hashlib.sha256()
    for nm in drawn:
        fam = re.match(r"^([a-z][a-z0-9]*)_T\d+$", nm).group(1)
        h.update(nm.encode())
        p = os.path.join(CORPUS, nm, nm + ".v")
        h.update(open(p, "rb").read())
    return h.hexdigest()


def main():
    pools, drawn, already = draw()
    digest = rolling_hash(pools, drawn)
    out = os.path.join(ROOT, "heldout", "PLAN17_INPUT_HASHES.txt")
    lines = [
        "PLAN17 held-out-3 input hashes -- sealed at WS-2, before batch-5 or",
        "the TRIT draw existed on disk\n",
        "TRIT-comb component: 10 per family, all 8 TRIT-TC families, excluding",
        "every benchmark already drawn by PLAN13 (60) or PLAN16 (100) -- %d"
        % len(already), "names excluded by construction.",
        "  drawn: %d (random.Random(%d), %d per family)"
        % (len(drawn), SEED, N_PER_FAMILY),
        "  rolling SHA-256 over the drawn benchmarks' netlists (sorted by name):",
        "    " + digest,
        "  drawn benchmark names:",
    ]
    lines += ["    " + nm for nm in drawn]
    lines += [
        "",
        "In-house batch-5 does not exist at seal time; it is generated from",
        "the ID-51 policy at seed base 15000, which is itself the pin -- the",
        "generator is deterministic, so regenerating it reproduces the",
        "population exactly.",
    ]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("wrote", out)
    print("TRIT-comb drawn: %d across %d families" % (len(drawn), len(FAMILIES)))
    return drawn, digest


if __name__ == "__main__":
    main()
