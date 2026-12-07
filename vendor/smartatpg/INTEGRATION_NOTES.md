# smartatpg — integration notes

A standalone slice of a classical PODEM ATPG engine, cut for use inside another
project. Written for someone who has never seen the parent codebase.

**What is here:** netlist parsing (Verilog + `.bench`), the circuit
representation, five-valued simulation, PODEM (objective / backtrace /
implication / D-frontier / X-path / backtrack limit), pluggable backtrace
strategies, stuck-at fault generation and collapsing, a fault simulator, and
effort metrics.

**What is not here:** the graph neural network, the reinforcement-learning agent,
training, checkpoints, and every result artifact from the parent project. Nothing
imports torch.

**Dependencies:** `numpy` and the standard library. Python 3.10+ (uses `X | Y`
type syntax).

**Verify it works:**

```bash
cd export/
python -m pytest smartatpg/tests/test_smoke.py -q     # 9 tests
python smartatpg/tests/test_smoke.py                  # or run it directly
```

The smoke test parses the bundled c432, runs full ATPG with the SCOAP strategy,
and asserts coverage within 0.5 points of **98.091603%** — the number this engine
produces in the parent project. It currently matches to 4 decimal places.

---

## 0. Working example

Shipped as `smartatpg/example.py` and executed by the test suite, so it cannot
drift out of date. Run it with `python -m smartatpg.example` from `export/`.

```python
from smartatpg import Fault, PodemEngine, collapsed_faults, make_strategy, parse_file, run_atpg

circuit  = parse_file("smartatpg/netlists/c432.v")          # Verilog or .bench
strategy = make_strategy("scoap")                           # or "distance" / "random"

report = run_atpg(circuit, strategy, backtrack_limit=100)   # whole-circuit flow
print(f"{report.detected}/{report.n_faults} detected, "
      f"{100 * report.fault_coverage:.3f}% fault coverage, "
      f"{report.n_vectors} vectors, {report.metrics.backtracks} backtracks")

engine = PodemEngine(circuit, strategy, backtrack_limit=100)  # one fault at a time
fault  = Fault(circuit.id("N223"), 0)                         # N223 stuck-at-0
result = engine.run(fault)
print(f"{fault.describe(circuit)}: {result.status.value}, "
      f"pattern={result.pattern(circuit)}")

for f in collapsed_faults(circuit)[:3]:                       # iterate a fault list
    r = engine.run(f)
    print(f"  {f.describe(circuit):12s} {r.status.value:9s} "
          f"backtracks={r.metrics.backtracks}")
```

Output:

```
514/524 detected, 98.092% fault coverage, 77 vectors, 1055 backtracks
N223/0: detected, pattern=01XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
  N1/0         detected  backtracks=0
  N1/1         detected  backtracks=0
  N4/0         detected  backtracks=0
```

---

## 1. The circuit representation

`Circuit` is a flat, array-of-structs graph. Everything is indexed by an integer
**node id** in `0 .. n_nodes-1`.

### One node per *line*, not per gate

A node is a **line** (a net): either a primary input or the output of exactly one
gate. `gate_type[i]` is the type of the gate *driving* line `i`. So "the AND gate"
and "the AND gate's output line" are the same object.

**A fanout branch is not a node.** If line `n` drives three gates, there is one
node `n`, and a specific branch is addressed as the pair *(consumer gate, input
pin index)*. This matters for fault modelling (§3) — a stuck-at on the stem
affects every consumer, a stuck-at on one branch affects only that path, and they
are genuinely different faults.

### Fields

| field | type | meaning |
|---|---|---|
| `name` | `str` | circuit name |
| `n_nodes` | `int` | number of lines |
| `node_names[i]` | `str` | the netlist name of line `i` |
| `name_to_id` | `dict[str,int]` | reverse lookup; use `circuit.id("N223")` |
| `gate_type` | `ndarray[int]` | `GateType` of the gate driving each line |
| `fanin[i]` | `tuple[int,...]` | source lines, **in pin order** |
| `fanout[i]` | `tuple[int,...]` | consumer lines |
| `pin_of_fanout[i]` | `tuple[int,...]` | for each consumer in `fanout[i]`, which of its input pins `i` drives |
| `pis` / `pos` | `list[int]` | primary inputs / outputs, in netlist order |
| `scan_pis` / `scan_pos` | `list[int]` | the subset that are *pseudo*-PI/PO from scan (§1.3) |
| `is_pi` / `is_po` | `ndarray[bool]` | membership masks |
| `level[i]` | `ndarray[int]` | longest path from any PI; PIs are level 0 |
| `topo_order` | `ndarray[int]` | a valid evaluation order |
| `fanin_count` / `fanout_count` | `ndarray[int]` | degrees |
| `max_fanin` | `int` | widest gate in the circuit |

`level` is what makes forward implication a single linear sweep: evaluating in
level order guarantees a gate's inputs are final before it is computed.

### 1.1 Gate-type vocabulary

`GateType` is an `IntEnum` with exactly nine members:

```
INPUT = 0   AND = 1   NAND = 2   OR = 3   NOR = 4
XOR = 5     XNOR = 6  NOT = 7    BUF = 8
```

`INPUT` marks a primary input (no fan-in). Parsers accept the usual aliases
(`inv` → `NOT`, `buff`/`buffer` → `BUF`) via `gate_type_from_name`.

Useful tables, all keyed by `GateType`:

* `CONTROLLING[g]` — the input value that forces the output (0 for AND/NAND,
  1 for OR/NOR, **`None` for XOR/XNOR/NOT/BUF**);
* `NON_CONTROLLING[g]` — the complement;
* `INVERTING` — the set `{NAND, NOR, XNOR, NOT}`.

**XOR/XNOR have no controlling value.** This is the one structural special case in
the backtrace: you cannot force an XOR's output by justifying a single input, so
the value required on the chosen input depends on the parity already fixed by the
inputs that are no longer `X`. The engine handles this internally; a custom
strategy (§4) does not have to.

### 1.2 Five-valued logic

Values are plain small integers, not an enum, so gate evaluation is a table
lookup:

```
ZERO = 0    ONE = 1    X = 2    D = 3    DBAR = 4
```

`D` means 1-in-the-good-machine / 0-in-the-faulty-machine, `DBAR` the reverse.
Helpers: `symbol(v)` → `"0"/"1"/"X"/"D"/"D'"`, `is_faulty(v)`, `good_value(v)`
(D→1, D'→0), `faulty_value(v)`.

> **Sharp edge.** `engine.value[i]` holds the **post-fault** value. A line
> carrying the fault effect reads `D`/`DBAR`, not `0`/`1`. If you want the
> good-machine value — which is what you apply to the circuit — map it through
> `good_value()`. `PodemResult.pattern()` already does this for you.

`circuit.simulate(pi_values)` runs a plain good-machine simulation over the whole
circuit and returns the value of every line; it accepts `X` and propagates it.

### 1.3 Scan handling

Sequential circuits are handled by the standard **full-scan** transform, applied
at parse time: each flip-flop's `Q` output becomes a **pseudo-primary-input** and
its `D` input becomes a **pseudo-primary-output**. The result is a purely
combinational circuit that ordinary PODEM can test.

* Pseudo-PIs and pseudo-POs are ordinary members of `pis` / `pos` — PODEM does
  not distinguish them, and it should not.
* `scan_pis` / `scan_pos` record *which* of them came from flops, if your flow
  needs to tell a real pin from a scan cell.
* `parse_bench(..., scan=True)` is the default. With `scan=False` a flip-flop is
  an error rather than being silently mismodelled.
* Recognised sequential primitives: `DFF`, `DFFSR`, `DFFRS`, `LATCH`, `DLATCH`.
* The ISCAS'89 `.bench` files in common circulation are already scan-flattened
  and contain no `DFF()` at all; the transform is for sources that are not.

---

## 2. Parsing

```python
from smartatpg import parse_file, parse_verilog, parse_bench

circuit = parse_file("path/to/c432.v")       # dispatches on extension
circuit = parse_verilog(text, name="c432")   # structural Verilog
circuit = parse_bench(text, name="s27")      # ISCAS .bench
```

`parse_file` picks the front end from the suffix (`.v`/`.verilog` → Verilog,
`.bench` → bench). Both accept a string of text or a path.

The Verilog front end handles **structural** netlists — module header, `input`/
`output`/`wire` declarations, and gate primitive instantiations. It is not a
general Verilog parser: no behavioural constructs, no hierarchy, no UDPs.

Malformed input raises `CircuitError` (a gate with no fan-in, a PI with fan-in, a
combinational loop, an unknown primitive).

There is **no built-in netlist registry** in this export — the parent project's
`loader`/`benchmarks` modules were deliberately left out because they point at
that repo's own file tree. Bring your own paths. One netlist (`netlists/c432.v`)
is bundled solely so the smoke test is self-contained.

---

## 3. Faults

```python
from smartatpg import Fault, STEM, all_faults, checkpoint_faults, collapsed_faults
```

A fault is `Fault(site, stuck, pin)`:

| field | meaning |
|---|---|
| `site` | for a **stem** fault, the faulty line's node id. For a **branch** fault, the node id of *the gate the branch feeds* |
| `stuck` | `0` or `1` |
| `pin` | `STEM` (= `-1`) for a stem fault, otherwise the input pin index of `site` that the faulty branch drives |

That `site` means different things for stem and branch faults is the single most
common source of confusion — read it twice. `fault.stem(circuit)` always returns
the node whose *value* the fault sits on, and `fault.describe(circuit)` gives a
human-readable form.

```python
Fault(circuit.id("N223"), 0)                 # N223 stuck-at-0, stem
Fault(circuit.id("N330"), 1, pin=0)          # the branch feeding pin 0 of N330, s-a-1
```

Three list generators, cheapest to most complete:

| function | size | use when |
|---|---|---|
| `collapsed_faults(circuit)` | smallest | **default.** Equivalence-collapsed; a test for one member of a class tests all of them |
| `checkpoint_faults(circuit)` | middle | checkpoint theorem: PIs and fanout branches only |
| `all_faults(circuit)` | largest | every stem and branch fault, uncollapsed |

Collapsed counts match the published ISCAS'85 values exactly (c432 → 524,
c499 → 758, c880 → 942, …), which is a real correctness check on both the parser
and the collapser.

---

## 4. Running PODEM

### 4.1 Whole-circuit flow

```python
from smartatpg import make_strategy, run_atpg

report = run_atpg(circuit, make_strategy("scoap"),
                  faults=None,              # default: collapsed_faults(circuit)
                  backtrack_limit=100,
                  fault_dropping=True,
                  seed=0)
```

`fault_dropping=True` (the default) is what a production flow does: after each
new vector, every remaining fault is fault-simulated against it and anything it
happens to catch is dropped without a PODEM call. Set it to `False` to force one
PODEM call per fault — roughly an order of magnitude slower, but it gives a
per-fault effort number for *every* fault, which is what you want for
attribution rather than throughput.

### 4.2 Per-fault API

```python
from smartatpg import PodemEngine, Status

engine = PodemEngine(circuit, make_strategy("scoap"), backtrack_limit=100)
result = engine.run(fault)          # reuse the engine across faults; it resets itself

result.status        # Status.DETECTED | Status.REDUNDANT | Status.ABORTED
result.detected      # bool
result.state         # full post-fault line values, or None if no test
result.pattern(circuit)   # "01X1..." over PIs in order, good-machine values, or None
result.metrics       # Metrics for this fault alone
```

Useful engine methods if you are driving the search yourself: `reset(fault)`,
`fault_activated()`, `fault_at_output()`, `d_frontier()`, `x_path_exists(frontier)`,
`objective(frontier)`, `backtrace(node, target)`, `mask_vector(node)`.

---

## 5. Targeting an arbitrary (line, value) objective

**The public API does not support this directly.** `engine.run()` takes a `Fault`
and terminates when a fault effect reaches a primary output. There is no
`run_objective(line, value)` entry point.

**But the machinery is there, and the cleanest hook is small.** The key insight is
that PODEM's *fault-activation* objective is already exactly line justification: a
stuck-at-`(1-want)` fault at line `L` has activation objective `(L, want)`. So
install that fault, run the normal decision loop, and stop the moment the fault is
**activated** instead of when it propagates.

```python
from smartatpg import Fault, good_value

def justify_line(engine, circuit, line, want, limit=200):
    """Drive `line` to `want` (0 or 1). Returns PI values, or None if impossible."""
    engine.reset(Fault(line, 1 - want, -1))
    while not engine.fault_activated():
        if engine.metrics.backtracks >= limit:
            return None                       # gave up, not proven impossible
        pi, value = engine.backtrace(line, want)
        if pi < 0:
            if not engine._backtrack():
                return None                   # search space exhausted: impossible
            continue
        engine._decide(pi, value)
    return [good_value(engine.value[p]) for p in circuit.pis]
```

This is **verified, not sketched** — `test_line_justification_hook_is_verified_by_simulation`
in the smoke test runs it for 14 (line, value) goals on c432 and checks each
result by independently simulating the good machine with the returned vector.

Three things to know about it:

* **It uses two underscore-prefixed methods**, `_decide` and `_backtrack`. They
  are private only in the sense of not being part of the advertised surface;
  they are stable and are the intended extension point. If you own this code
  after the export, promoting them to public names is the right cleanup.
* **`good_value` is mandatory.** `engine.value[]` holds post-fault values, so the
  justified line itself reads `D`/`D'`. Without the mapping you get 3 and 4
  instead of 1 and 0.
* **A `None` return is ambiguous** unless you check why: hitting the limit means
  "gave up", exhausting the decision stack means "provably impossible". The
  version above collapses both to `None`; separate them if you need the
  distinction (see §7).

For a Trojan-trigger application this generalises directly: to justify a
*conjunction* of rare conditions, run the loop once per condition without
resetting between them, since assignments accumulate on the decision stack — but
note that the engine's activation test only watches one site, so you would drive
the loop on `engine.value[L] != want` using `good_value` instead, and handle
conflicts through `_backtrack()` as above.

---

## 6. Plugging in a custom backtrace strategy

The backtrace fan-in choice is the one decision PODEM leaves open, and it is the
designed extension point. Subclass `BacktraceStrategy` and override only what you
need — every method has a working default.

```python
from smartatpg import BacktraceStrategy, PodemEngine, run_atpg

class MyStrategy(BacktraceStrategy):
    name = "mine"                                   # shows up in report.strategy

    def prepare(self, circuit):
        """Called once per circuit. Precompute here, not per decision."""
        self.level = circuit.level

    def choose_fanin(self, engine, node, target, pins):
        """THE decision. Pick one of `pins` (input pin indices of `node`).

        `target` is the value the chosen fan-in must take, already corrected for
        this gate's inversion and for XOR parity. Only called when len(pins) > 1;
        a forced step never reaches you.
        """
        sources = engine.circuit.fanin[node]
        return min(pins, key=lambda p: self.level[sources[p]])

    def select_frontier(self, engine, frontier):
        """Which D-frontier gate to propagate through. Return an element."""
        return frontier[0]

    def select_objective_pin(self, engine, gate, x_pins, non_controlling):
        """Which unknown input of `gate` becomes the next objective."""
        return x_pins[0]

    # Observation hooks — no-ops by default, override only to watch the search.
    def begin_fault(self, engine, fault): ...
    def on_pi_reached(self, engine, pi, value): ...
    def on_fault_done(self, engine, result): ...

report = run_atpg(circuit, MyStrategy())
```

**Contract:** `choose_fanin` must return a member of `pins`; returning anything
else corrupts the search. The engine calls `prepare(circuit)` once when the
`PodemEngine` is constructed.

Built-in strategies, all constructible by name via `make_strategy(...)`:

| name | rule |
|---|---|
| `"random"` | uniform choice; seeded per fault so results do not depend on fault order |
| `"distance"` | descend toward the fan-in closest to a primary input; propagate through the frontier gate closest to an output |
| `"scoap"` | descend into the fan-in cheapest to control per SCOAP; propagate through the gate with the lowest observability |

SCOAP measures are available on their own: `scoap_for(circuit)` returns cached
`Scoap` with `.cc0`, `.cc1`, `.co` arrays and `UNOBSERVABLE` as the sentinel for
lines that can never be observed.

---

## 7. Metrics schema

`Metrics` (per fault, or accumulated over a run — it supports `+=`):

| field | type | meaning |
|---|---|---|
| `backtracks` | `int` | decisions reversed. **The primary cost metric.** |
| `backtraces` | `int` | objective→PI walks performed |
| `decisions` | `int` | PI assignments made. Provably equal to `backtraces`; kept as a tripwire — if it ever diverges, forward implication has a hole |
| `implications` | `int` | gate evaluations performed. Machine- and language-independent, so it is the right metric for cross-implementation comparison |
| `runtime_s` | `float` | wall clock; comparable only within one machine under one load |

`AtpgReport.as_row()` returns a flat dict suitable for a CSV or DataFrame:

| key | meaning |
|---|---|
| `circuit`, `strategy` | identifiers |
| `faults` | size of the fault list |
| `detected`, `redundant`, `aborted` | outcome counts; these three sum to `faults` |
| `dropped` | faults removed by fault simulation without a PODEM call |
| `podem_calls` | actual PODEM invocations (< `faults` when dropping is on) |
| `vectors` | test vectors generated |
| `backtracks`, `backtraces`, `decisions`, `implications` | summed `Metrics` |
| `podem_runtime_s`, `total_runtime_s` | search time vs total including fault simulation |
| `fault_coverage` | `detected / faults` |
| `test_coverage` | `detected / (faults - redundant)` |
| `backtrack_limit` | the limit in force |

Also on the report: `.vectors` (the actual patterns) and `.undetected` (the
`Fault` objects with no test).

> **`fault_coverage` vs `test_coverage` is not cosmetic.** A circuit with
> genuinely untestable logic can never reach 100% fault coverage, but 100% *test*
> coverage is routine — commercial tools report the latter. Pick one deliberately
> and say which you are using.

---

## 8. Sharp edges

**Backtrack-limit semantics.** `ABORTED` means "gave up", not "no test exists".
Only `REDUNDANT` is a proof, and it is a real one: the decision stack was
exhausted, so the whole search space was enumerated. Never treat an abort as
untestable. The default limit is 100; raising it converts some aborts into
detections or proofs at superlinear cost. In the parent project, 0.4% of faults
aborted at limit 100 and consumed 25% of all backtracks.

**Redundancy proofs are expensive and unavoidable.** Proving a fault untestable
requires exhausting the tree and produces no vector. Measured over 169,739 faults
in the parent project: proven-redundant faults were 3.9% of the list and 68.8% of
all backtracks (~24 backtracks each), while the 95.7% that were actually detected
cost **0.09 backtracks each**. If your flow does not need redundancy proofs,
classifying and excluding those faults up front is by far the biggest available
speedup.

**Determinism and seeding.** PODEM under a fixed strategy and fixed `seed` is
fully deterministic: same fault list, same backtracks, same vectors, regardless of
machine load. `seed` controls X-fill of unassigned PIs and the `random` strategy;
the `random` strategy re-seeds per fault from the fault itself, so results do not
depend on fault ordering. Two caveats: `Metrics.runtime_s` is *not* reproducible,
and if you later add anything using multi-threaded numeric libraries, thread count
changes floating-point reduction order and breaks bit-reproducibility — pin it.

**Engine reuse.** `PodemEngine` resets itself on every `run()`, so one engine can
process a whole fault list. But a *strategy* instance may carry per-circuit state
from `prepare()`; do not reuse one strategy object across different circuits.

**Derived values are cached on the circuit.** SCOAP, distance tables and similar
are memoised on the `Circuit` object itself. This is deliberate — an earlier
version keyed them by `id(circuit)` in a module-level dict, and because CPython
reuses freed addresses, short-lived circuits silently received another circuit's
data (384 of 400 in a measurement). If you add a derived quantity, use
`circuit.cached(key, factory)` rather than any external map.

**`X` is a real value, not a null.** It participates in gate evaluation
(`AND(0, X) = 0`). Do not filter it out of a pattern before simulating; an `X` in
a test vector means "don't care", and `fill_unknowns()` is what assigns it
concretely when you need a fully specified vector.

**Fault list ordering affects vector count, not coverage.** With fault dropping
on, the order faults are attempted changes which fortuitous detections happen and
therefore how many vectors you end up with. Coverage is stable; vector count is
not. Sort deliberately if you care.
