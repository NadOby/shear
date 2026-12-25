"""Additional GH-123 warm pairs. Run as a module with worker number 0, 1 or 2."""
import argparse
import os
import platform
import sys

from tests.constraint_functions_scoped_cold import inputs
from tests.constraint_functions_specialized_benchmark import (
    _emit, _measure, _scope_measurement, b, candidate, candidate_execution_guard,
)


def main(worker, live_only):
    fixed = {row["name"]: row for row in b._cases("full")}
    cases = [fixed[name] for name in (
        "leaf_zero", "and_short_circuit_reordered", "and_mixed_duplicate",
    )]
    cases.append(dict(
        name="nested_negation", expression=("not", ("not", ("int_range", 0, 10))),
        subject=7, budget=3, externals=(), expected="satisfied",
    ))
    if live_only:
        cases.clear()
    _emit("environment", head=b._git_head(), pid=os.getpid(), python=sys.version,
          platform=platform.platform(), hash_seed=os.getenv("PYTHONHASHSEED"),
          scope=True, suite="edges", worker=worker, workloads=len(cases) + 1,
          timing_verifier="native", blocks=40, bootstrap_seed=123)
    if cases:
        _scope_measurement(cases, candidate.SPECIALIZED_ENTRY, "native", worker)

    # Witness both callback paths separately from the timed constant callback.
    incumbent, invoke, digest, expected, calls = inputs("live", witness=True)

    def control():
        return incumbent()

    def challenger():
        return invoke().outcome

    entries = [candidate.CONTINUATION_START, candidate.CONTINUATION_RESUME]
    with candidate.specialization_scope():
        with candidate_execution_guard(entries) as opened:
            if challenger() != expected or calls != [7] or [e[1] for e in opened] != entries:
                raise RuntimeError("live callback witness failed")
        calls.clear()
        if control() != expected or calls != [7]:
            raise RuntimeError("incumbent callback witness failed")
        incumbent, invoke, _, _, _ = inputs("live")
        _measure(dict(workload="live", expected=expected, input_digest=digest,
                      calls=dict(incumbent=control, candidate=challenger)), worker)
    _emit("complete", workloads=len(cases) + 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=int, choices=range(3))
    parser.add_argument("--live-only", action="store_true")
    main(**vars(parser.parse_args()))
