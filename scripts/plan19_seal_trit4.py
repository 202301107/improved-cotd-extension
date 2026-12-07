#!/usr/bin/env python3
"""PLAN19 WS-1 -- seal trit4 before it exists in any form.

A fourth wall, disjoint from every TRIT-TC benchmark any earlier campaign
drew: PLAN13's trit_comb (60), PLAN16's trit2 (100, all from c2670/c3540),
PLAN17's trit3 (80, 10/family across all 8 families). Drawn at INSTANCE
level, not family level -- every one of the 8 families has already had
some benchmarks touched (PLAN17's own manifest already established this),
so "unused" here means "not previously drawn," stated per-family with the
true remaining pool sizes computed from the corpus directly, not assumed.

Writes `heldout/PLAN19_INPUT_HASHES.txt`. Run BEFORE `plan19_gen_batch6.py`
or any read of `benchmarks/inhouse_batch6/` or `netlists/trit_full/` for
evaluation.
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
SEED = 4444
N_PER_FAMILY = 13   # 13 x 8 = 104, approximating the plan's own n~=100 target
TARGET_N = 100


def _already_drawn():
    """Every TRIT-TC benchmark name already spent by PLAN13, PLAN16 or PLAN17."""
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
    hashes17 = os.path.join(ROOT, "heldout", "PLAN17_INPUT_HASHES.txt")
    if os.path.exists(hashes17):
        for line in open(hashes17, encoding="utf-8"):
            line = line.strip()
            if re.match(r"^([a-z][a-z0-9]*)_T\d+$", line):
                drawn.add(line)
    return drawn


def pool_sizes():
    """Per-family (total, drawn-so-far, remaining) -- printed honestly
    before any sampling decision, matching this campaign's own charter."""
    name_re = re.compile(r"^([a-z][a-z0-9]*)_T(\d+)$")
    already = _already_drawn()
    rows = []
    for fam in FAMILIES:
        total = sum(1 for nm in os.listdir(CORPUS)
                   if name_re.match(nm) and nm.startswith(fam + "_T"))
        remaining = sum(1 for nm in os.listdir(CORPUS)
                        if name_re.match(nm) and nm.startswith(fam + "_T")
                        and nm not in already)
        rows.append((fam, total, total - remaining, remaining))
    return rows, already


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
    rows, already = pool_sizes()
    print("=== PLAN19 trit4 -- remaining pool per family (instance-level) ===")
    print("%-10s %6s %6s %10s" % ("family", "total", "drawn", "remaining"))
    for fam, total, dr, rem in rows:
        print("%-10s %6d %6d %10d" % (fam, total, dr, rem))
    print("%d names already drawn across PLAN13/16/17, all 8 families now touched"
         % len(already))

    pools, drawn, already = draw()
    digest = rolling_hash(pools, drawn)
    out = os.path.join(ROOT, "heldout", "PLAN19_INPUT_HASHES.txt")
    lines = [
        "PLAN19 trit4 input hashes -- sealed at WS-1, before batch-6 or",
        "the TRIT draw existed on disk\n",
        "Instance-level draw: %d per family, all 8 TRIT-TC families, excluding"
        % N_PER_FAMILY,
        "every benchmark name already drawn by PLAN13 (60), PLAN16 (100) or",
        "PLAN17 (80) -- %d names excluded by construction. Target was n~=%d;"
        % (len(already), TARGET_N),
        "the actual draw is %d x %d families = %d (or fewer where a family's"
        % (N_PER_FAMILY, len(FAMILIES), N_PER_FAMILY * len(FAMILIES)),
        "remaining pool is smaller -- reported as the true n below, never",
        "padded).",
        "  drawn: %d (random.Random(%d), target %d per family)"
        % (len(drawn), SEED, N_PER_FAMILY),
        "  rolling SHA-256 over the drawn benchmarks' netlists (sorted by name):",
        "    " + digest,
        "  drawn benchmark names:",
    ]
    lines += ["    " + nm for nm in drawn]
    lines += [
        "",
        "In-house batch-6 does not exist at seal time; it is generated from",
        "the ID-51 policy (ratio preserved, count scaled, ID-121) at a fresh",
        "seed base, which is itself the pin -- the generator is deterministic,",
        "so regenerating it reproduces the population exactly.",
    ]
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\nwrote", out)
    print("trit4 drawn: %d across %d families" % (len(drawn), len(FAMILIES)))
    return drawn, digest


if __name__ == "__main__":
    main()
