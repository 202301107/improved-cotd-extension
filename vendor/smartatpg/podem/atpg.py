"""Full-circuit ATPG: run PODEM over a whole fault list with fault dropping.

This is the driver whose output feeds the paper's four comparison metrics
(Fig. 4): number of backtracks, number of backtraces, run time, and fault
coverage.

The loop is the classical one.  Walk the collapsed fault list; for each fault
still undetected, call PODEM; when it succeeds, fill the unknown primary inputs
and fault-simulate the resulting vector against every remaining fault, dropping
all the ones it happens to catch.  Fault dropping is what keeps the number of
PODEM calls an order of magnitude below the number of faults.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from ..circuit.circuit import Circuit
from .engine import DEFAULT_BACKTRACK_LIMIT, Metrics, PodemEngine, Status
from .faults import Fault, collapsed_faults
from .faultsim import FaultSimulator, fill_unknowns


@dataclass
class AtpgReport:
    """Everything one full-circuit ATPG run produced."""

    circuit: str
    strategy: str
    n_faults: int
    detected: int = 0
    redundant: int = 0
    aborted: int = 0
    #: Faults detected by fault simulation of another fault's vector.
    dropped: int = 0
    podem_calls: int = 0
    n_vectors: int = 0
    backtrack_limit: int = DEFAULT_BACKTRACK_LIMIT
    metrics: Metrics = field(default_factory=Metrics)
    #: Wall-clock inside PODEM only, excluding fault simulation.
    podem_runtime_s: float = 0.0
    #: Wall-clock for the whole run, PODEM plus fault simulation.
    total_runtime_s: float = 0.0
    vectors: list[list[int]] = field(default_factory=list, repr=False)
    undetected: list[Fault] = field(default_factory=list, repr=False)

    @property
    def fault_coverage(self) -> float:
        """Detected / all faults — the number the paper's Fig. 4 plots."""
        return self.detected / self.n_faults if self.n_faults else 0.0

    @property
    def test_coverage(self) -> float:
        """Detected / testable faults, i.e. excluding proven-redundant ones."""
        testable = self.n_faults - self.redundant
        return self.detected / testable if testable else 0.0

    def as_row(self) -> dict:
        """Flat record for a pandas DataFrame / CSV."""
        return {
            "circuit": self.circuit,
            "strategy": self.strategy,
            "faults": self.n_faults,
            "detected": self.detected,
            "redundant": self.redundant,
            "aborted": self.aborted,
            "dropped": self.dropped,
            "podem_calls": self.podem_calls,
            "vectors": self.n_vectors,
            "backtracks": self.metrics.backtracks,
            "backtraces": self.metrics.backtraces,
            "decisions": self.metrics.decisions,
            "implications": self.metrics.implications,
            "podem_runtime_s": self.podem_runtime_s,
            "total_runtime_s": self.total_runtime_s,
            "fault_coverage": 100.0 * self.fault_coverage,
            "test_coverage": 100.0 * self.test_coverage,
            "backtrack_limit": self.backtrack_limit,
        }

    def summary(self) -> str:
        return (f"{self.circuit:8s} {self.strategy:10s} "
                f"faults={self.n_faults:6d} det={self.detected:6d} "
                f"red={self.redundant:4d} abt={self.aborted:4d} "
                f"cov={100 * self.fault_coverage:7.3f}% "
                f"vec={self.n_vectors:5d} "
                f"bt={self.metrics.backtracks:7d} "
                f"btr={self.metrics.backtraces:8d} "
                f"t={self.total_runtime_s:7.2f}s")


def run_atpg(circuit: Circuit, strategy, faults: list[Fault] | None = None,
             backtrack_limit: int = DEFAULT_BACKTRACK_LIMIT,
             fault_dropping: bool = True, seed: int = 0,
             progress=None) -> AtpgReport:
    """Generate tests for every fault in ``faults`` (default: collapsed list).

    Parameters
    ----------
    fault_dropping
        When False, PODEM is called once per fault.  Slower by roughly an order
        of magnitude, but it gives per-fault effort numbers for every fault,
        which is what Phase 6's hard-to-detect fault ranking needs.
    progress
        Optional ``callable(done, total)`` for long runs.
    """
    faults = list(collapsed_faults(circuit) if faults is None else faults)
    engine = PodemEngine(circuit, strategy, backtrack_limit)
    simulator = FaultSimulator(circuit)
    rng = random.Random(seed)

    report = AtpgReport(circuit=circuit.name, strategy=getattr(strategy, "name", "?"),
                        n_faults=len(faults), backtrack_limit=backtrack_limit)
    pending: dict[Fault, None] = dict.fromkeys(faults)   # ordered set
    started = time.perf_counter()

    for index, fault in enumerate(faults):
        if fault not in pending:
            if progress is not None:
                progress(index + 1, len(faults))
            continue                                     # already dropped
        result = engine.run(fault)
        report.metrics += result.metrics
        report.podem_runtime_s += result.metrics.runtime_s
        report.podem_calls += 1

        if result.status is Status.DETECTED:
            report.detected += 1
            del pending[fault]
            vector = fill_unknowns(result.state, circuit, rng)
            report.vectors.append(vector)
            report.n_vectors += 1
            if fault_dropping and pending:
                simulator.set_vector(vector)
                collateral = [f for f in pending if simulator.detects(f)]
                for f in collateral:
                    del pending[f]
                report.detected += len(collateral)
                report.dropped += len(collateral)
        else:
            del pending[fault]
            if result.status is Status.REDUNDANT:
                report.redundant += 1
            else:
                report.aborted += 1
            report.undetected.append(fault)

        if progress is not None:
            progress(index + 1, len(faults))

    report.total_runtime_s = time.perf_counter() - started
    return report
