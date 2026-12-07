"""PLAN10 method-v2 -- the frozen method, as a single importable definition.

Everything the held-out evaluation and the showdown run is defined here, so that
"method-v2" is a *thing that was frozen* rather than a description repeated in
three scripts that might drift apart.

**Adopted (each with its own ablation row in `plan10_ws2_priority.csv` /
`plan10_ws2_satfallback.csv`):**

* **prioritized target ordering** -- rank SS targets by structural depth within
  the cone, then by |<CC,CO>| magnitude.  Motivated by the cone-admission
  mechanism (ID-58/59): one deep stage buys the whole conjunction, so under a
  truncated budget the deep stages are what a fixed budget should be spent on.
* **SAT fallback** -- when PODEM assembles nothing for a Trojan, one SAT
  justification call on the target.  Motivated by ID-65: PODEM proves nothing
  when it aborts on a backtrack limit, and the one n=99 "refuge" case was such an
  abort.

**Measured and REJECTED, kept here as a record:**

* **deduplication** of identical PODEM vectors -- the measured duplication rate
  on DEV is **0.000**.  There are no duplicates to remove, so the fix is
  worthless and is not shipped.  It was measured first precisely so that it could
  be dropped rather than shipped on plausibility.
* **the hybrid front end** -- not built.  GATE W1 (ID-64) found the two front
  ends reach the same set (159 both / 1 / 1 / 9 of 170), so there is no reach to
  compose.  PLAN10 conditioned the hybrid on the opposite outcome exactly so it
  could not be justified after the fact.

**v2 changes nothing about the screen itself** -- no clustering parameter, no
threshold, no SCOAP definition.  It changes only the *order* targets are spent
in and what happens when the search gives up.
"""
from src.circuit import is_seq


def target_depth(circuit, net, cache=None):
    """Combinational depth from sources; the deep-cone-first rank key."""
    if cache is not None and net in cache:
        return cache[net]
    seen, stack, d = set(), [(net, 0)], 0
    while stack:
        n, k = stack.pop()
        if n in seen or k > 64:
            continue
        seen.add(n)
        d = max(d, k)
        gi = circuit.driver.get(n)
        if gi is None:
            continue
        g = circuit.gates[gi]
        if is_seq(g.type):
            continue
        for m in g.ins:
            stack.append((m, k + 1))
    if cache is not None:
        cache[net] = d
    return d


def prioritize(circuit, targets):
    """method-v2's target ordering: deepest cone stage first, then magnitude."""
    cache = {}
    return sorted(targets,
                  key=lambda t: (-target_depth(circuit, t.net, cache),
                                 -getattr(t, "magnitude", 0.0)))


def sat_fallback(circuit, cone_name):
    """One SAT justification for `cone_name = 1`; returns a row or None.

    The caller MUST confirm any row by simulation before counting it (ID-43).
    """
    from src.sim.justify import SatOracle, justification_sources
    oracle = SatOracle(circuit, justification_sources(circuit))
    model = oracle.conjunction_model([(circuit.net_id[cone_name], 1)])
    if model is None:
        return None
    return {circuit.nets[n]: v for n, v in model.items()}


#: What v2 is, in one dict, for the report and the handoff.
MANIFEST = {
    "adopted": ["prioritized target ordering (deep cone first, then magnitude)",
                "SAT fallback for targets PODEM aborts on"],
    "rejected": ["vector deduplication -- measured duplication rate 0.000 on DEV",
                 "hybrid front end -- GATE W1 found no reach difference to compose"],
    "unchanged": ["the COTD screen, its clustering, its thresholds, SCOAP",
                  "the stuck-at reduction", "the arms and metrics"],
}
