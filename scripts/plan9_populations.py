"""PLAN9 -- one loader for every population the finalization sweeps run over.

Four populations, each returned as ``(name, circuit, cone_net_name, meta)``:

* ``inhouse25`` -- the 25-configuration pilot suite (persisted tampered pickles);
* ``n99``       -- the persisted n=99 population (``benchmarks/inhouse_n100``);
* ``trusthub``  -- the 10 Trust-Hub benchmarks whose trigger is NOT certified
                   UNSAT (the "live" set; the 6 dead ones are excluded by the
                   certificate, not by any result of this plan);
* ``trit``      -- the 36-benchmark vendored TRIT sample.

Labels (cone names) are returned for the EVALUATION side only.  The arm-(g)
front end must never see them; it takes the circuit alone.
"""
import json
import os
import re

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POP = os.path.join(ROOT, "benchmarks", "inhouse_n100")
RESULTS = os.path.join(ROOT, "results")

#: The Trust-Hub triggers certified UNSAT (int13_certificates.csv).  Fixed here
#: from the certificate file so the live set is a denominator, not a choice.
def _dead_trusthub():
    p = os.path.join(RESULTS, "int13_certificates.csv")
    c = pd.read_csv(p)
    return set(c[c.verdict.str.startswith("UNSAT")].benchmark)


def _pin_trit_convention():
    import src.parser.trit as trit
    df = pd.read_csv(os.path.join(RESULTS, "int13c_convention.csv"))
    best = df.sort_values("mean_trigger_rarity").iloc[0]
    trit.AMBIGUOUS["ib"], trit.AMBIGUOUS["hi"] = str(best["ib1"]), str(best["hi1"])


def _trigger_enable(c):
    cands = [n for n in c.net_id if re.match(r"^Trigger_en\d*(_\d+)?$", n)]
    return sorted(cands)[0] if cands else None


def load(population):
    """Yield ``(name, circuit, cone_name, meta)`` for one population."""
    if population == "inhouse25":
        from src.trojan.campaign import load_tampered, suite_names
        from src.trojan.platform import load as load_tj
        for name in suite_names(None):
            c = load_tampered(name)
            tj = load_tj(name)
            yield name, c, c.nets[tj.cone_net], dict(
                kind=tj.kind, circuit=name.split("_")[0], tj=tj)
    elif population == "n99":
        from src.parser.verilog import load as load_verilog
        for f in sorted(os.listdir(POP)):
            if not f.endswith(".json"):
                continue
            name = f[:-5]
            gt = json.load(open(os.path.join(POP, f), encoding="utf-8"))
            c = load_verilog(os.path.join(POP, name + ".v"), name)
            yield name, c, gt["cone_net_name"], dict(
                kind="Seq" if name.endswith("Seq") else "Comb",
                circuit=name.split("_")[0], gt=gt)
    elif population == "trusthub":
        from src.eval.trusthub_eval import analyze_trojan
        from src.parser.trusthub import load_trusthub, well_formed_benchmarks
        dead = _dead_trusthub()
        kept, _ = well_formed_benchmarks()
        for name in kept:
            if name in dead:
                continue
            c = load_trusthub(name)
            info = analyze_trojan(c)
            yield name, c, c.nets[info["trigger_net"]], dict(
                kind="ext", circuit=re.sub(r"t\d+$", "", name), info=info)
    elif population == "trit":
        import src.parser.trit as trit
        _pin_trit_convention()
        for name in trit.trit_names():
            c = trit.load_trit(name)
            te = _trigger_enable(c)
            if te is None:
                continue
            yield name, c, te, dict(kind="ext", circuit=name.split("_")[1])
    else:
        raise ValueError(population)


POPULATIONS = ("inhouse25", "n99", "trusthub", "trit")


if __name__ == "__main__":
    # The denominators, printed so a run_all pass records them before results.
    for pop in POPULATIONS:
        n = sum(1 for _ in load(pop))
        print("%-10s %d" % (pop, n))
