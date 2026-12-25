"""Opt-in warm stage attribution. Run as a module in an isolated process."""

import argparse
from collections import Counter
from contextlib import ExitStack
from functools import wraps
import json
import random
from time import perf_counter_ns
from unittest.mock import patch

from shear import machine
from shear.hosted_bootstrap import artifacts
from shear.hosted_bootstrap.artifacts import Artifact
from shear.hosted_bootstrap.restricted import RestrictedExecutor, _PinnedResolver
from tests.constraint_functions_specialization_cases import prepare


def _profile(call, expected):
    elapsed = Counter()
    counts = Counter()
    active = ["other"]

    def instrument(stack, owner, method, label):
        original = getattr(owner, method)

        @wraps(original)
        def timed(*args, **kwargs):
            stage = label or active[-1] + "_verify"
            counts[stage] += 1
            active.append(stage)
            start = perf_counter_ns()
            try:
                return original(*args, **kwargs)
            finally:
                duration = perf_counter_ns() - start
                active.pop()
                elapsed[stage] += duration
                elapsed[active[-1]] -= duration

        stack.enter_context(patch.object(owner, method, timed))

    with ExitStack() as stack:
        instrument(stack, RestrictedExecutor, "_check_deployment", "deployment")
        instrument(stack, RestrictedExecutor, "_execution_proof", "proof")
        instrument(stack, machine, "_execute", "vm")
        instrument(stack, _PinnedResolver, "for_version", "node")
        instrument(stack, _PinnedResolver, "for_definition", "definition")
        instrument(stack, Artifact, "verify", None)
        start = perf_counter_ns()
        result = call()
        total = perf_counter_ns() - start
        elapsed["other"] += total
    if result != expected or counts["deployment"] != 1 or not counts["node"]:
        raise RuntimeError((result, expected, counts))
    if sum(elapsed.values()) != total or min(elapsed.values()) < 0:
        raise RuntimeError(elapsed)
    return dict(total=total, stages=elapsed, counts=counts)


def _identity_profile(rows):
    """Time direct artifact-module calls without wrapping recursive encoding."""
    def timer(original, name):
        @wraps(original)
        def timed(*args, **kwargs):
            start = perf_counter_ns()
            value = original(*args, **kwargs)
            times[name] += perf_counter_ns() - start
            counts[name] += 1
            return value

        return timed

    rng = random.Random(123)
    with ExitStack() as stack:
        for name in ("canonicalize", "canonical_serialize", "artifact_id", "sha256"):
            wrapped = timer(getattr(artifacts, name), name)
            stack.enter_context(patch.object(artifacts, name, wrapped))
        for block in range(16):
            rng.shuffle(rows)
            for row in rows:
                times = Counter()
                counts = Counter()
                result = row["calls"]["specialized"]()
                if result != row["expected"] or len(counts) != 4 or len(set(counts.values())) != 1:
                    raise RuntimeError((result, row["expected"], counts))
                print(json.dumps(dict(block=block, workload=row["name"],
                                      times=times, counts=counts)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", action="store_true")
    args = parser.parse_args()
    rows, _ = prepare()
    if args.identity:
        return _identity_profile(rows)
    cases = [(row, path) for row in rows
             for path in ("generic", "handwritten", "specialized")]
    rng = random.Random(123)
    for block in range(24):
        rng.shuffle(cases)
        for row, path in cases:
            call = row["calls"][path]
            expected = row["expected"]
            record = dict(block=block, workload=row["name"], path=path)
            for measured in (block % 2, 1 - block % 2):
                if measured:
                    record.update(_profile(call, expected))
                else:
                    start = perf_counter_ns()
                    result = call()
                    record["control"] = perf_counter_ns() - start
                    if result != expected:
                        raise RuntimeError((result, expected))
            print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
