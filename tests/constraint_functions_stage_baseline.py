#!/usr/bin/env python3
"""GH-123 stage timing diagnostic; not qualification evidence."""
import json
import subprocess
import time
from unittest.mock import patch

from shear.hosted_bootstrap import restricted
from shear import machine
from tests.constraint_functions_comparative_benchmark import _cases, _prepare


def main():
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    original_check = restricted.RestrictedExecutor._check_deployment
    original_run = machine.run
    for row in _cases("representative"):
        workload = row["name"]
        _incumbent, challenger = _prepare(row)
        expected = row["expected"]
        warm = challenger()  # uninstrumented warm-up
        if warm != expected:
            raise RuntimeError(f"warm-up mismatch: expected {expected!r}, got {warm!r}")
        check_s = run_s = 0.0
        calls = {"check": 0, "run": 0}

        def timed_check(self, *args, **kwargs):
            nonlocal check_s
            start = time.perf_counter_ns()
            try:
                return original_check(self, *args, **kwargs)
            finally:
                check_s += (time.perf_counter_ns() - start) / 1e9
                calls["check"] += 1

        def timed_run(*args, **kwargs):
            nonlocal run_s
            start = time.perf_counter_ns()
            try:
                return original_run(*args, **kwargs)
            finally:
                run_s += (time.perf_counter_ns() - start) / 1e9
                calls["run"] += 1

        for _ in range(5):
            check_s = run_s = 0.0
            calls = {"check": 0, "run": 0}
            with patch.object(restricted.RestrictedExecutor, "_check_deployment", timed_check), \
                 patch.object(machine, "run", timed_run):
                start = time.perf_counter_ns()
                result = challenger()
                total_s = (time.perf_counter_ns() - start) / 1e9
            if result != expected or calls != {"check": 1, "run": 1}:
                raise RuntimeError(f"result or stage-call invariant failed: {result!r}, {calls!r}")
            print(json.dumps({"head": head, "workload": workload, "verdict": result,
                              "digest": row["canonical_input_digest"],
                              "total_s": total_s, "check_s": check_s, "run_s": run_s,
                              "residual_s": total_s - check_s - run_s,
                              "calls": calls}, sort_keys=True))

if __name__ == "__main__":
    main()
