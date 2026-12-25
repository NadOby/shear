"""Supplemental GH-123 route evidence. Run as a module with isolation or graders."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from shear.hosted_bootstrap.restricted import RestrictedExecutor
from tests.constraint_functions_complete_acceptance import (
    BOUNDARY_CASES, MACHINE_REQUIRED, acceptance_vectors, assess,
    assess_boundaries, candidate_execution_guard, forbid_incumbent,
)
from tests.constraint_functions_external_acceptance import CHILD_SCRIPT, SAT

with forbid_incumbent():
    from tests import constraint_functions_complete_candidate as adapter


def record(**fields):
    print(json.dumps(fields), flush=True)


def blocked_child():
    """Run the unchanged frozen script inside a fresh child-owned scope."""
    run = RestrictedExecutor.run

    def scoped_run(executor, deployment, entry, *args, **kwargs):
        if entry != adapter.CONTINUATION_START or not any(
            owner is executor and target is deployment and root == entry
            for owner, target, root in cache.values()
        ):
            raise AssertionError("expected scope-owned continuation start")
        print("SCOPED_START", flush=True)
        return run(executor, deployment, entry, *args, **kwargs)

    with (
        adapter.specialization_scope() as cache,
        patch.object(RestrictedExecutor, "run", scoped_run),
    ):
        exec(CHILD_SCRIPT, {})


def isolation():
    if not __debug__:
        raise RuntimeError("frozen child requires assertions")
    command = [
        sys.executable, "-u", "-c",
        "from tests.constraint_functions_scoped_routes import blocked_child; "
        "blocked_child()",
    ]
    with subprocess.Popen(
        command, cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as child:
        try:
            stdout, stderr = child.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            stdout, stderr = child.communicate(timeout=5)
        else:
            raise AssertionError(f"child unexpectedly exited: {stdout} {stderr}")
        finally:
            if child.poll() is None:
                child.kill()

    markers = stdout.splitlines()
    sequence = iter(markers)
    expected = (
        "SCOPED_START", "ADMITTED_EVALUATOR_OPENED", "EXTERNAL_CALLBACK_ENTERED",
    )
    if not all(marker in sequence for marker in expected):
        raise AssertionError(f"missing or unordered markers: {stdout} {stderr}")
    record(child=markers, returncode=child.returncode, timeout=5)

    # A fresh parent scope must still suppress, then dispatch and resume.
    with (
        adapter.specialization_scope(),
        candidate_execution_guard(adapter.EVALUATOR_ENTRIES) as opened,
    ):
        calls = []

        def callback(subject):
            calls.append(subject)
            return SAT

        for budget, verdict, subjects in [(0, "unknown", []), (1, "satisfied", [7])]:
            opened.clear()
            result = adapter.evaluate_external("blocking", 7, budget, callback)
            entries = [event[1] for event in opened]
            wanted = [adapter.CONTINUATION_START]
            if budget:
                wanted.append(adapter.CONTINUATION_RESUME)
            if entries != wanted or result.outcome != verdict or calls != subjects:
                raise AssertionError((entries, result, calls))
            record(budget=budget, outcome=result.outcome, calls=calls,
                   entries=[entry.value for entry in entries])


def graders(boundaries_only=False):
    vectors = acceptance_vectors()
    boundaries = iter(BOUNDARY_CASES)
    indexed = iter(enumerate(vectors))
    allowed = {
        adapter.SPECIALIZED_ENTRY, adapter.CONTINUATION_START,
        adapter.CONTINUATION_RESUME,
    }

    def observe(kind, name, evaluate, case, **metadata):
        before = len(opened)
        result = evaluate(case)
        events = opened[before:]
        entries = [event[1] for event in events]
        record(kind=kind, name=name, **metadata,
               entries=[entry.value for entry in entries],
               artifacts=[str(event[4]) for event in events])
        if kind == "semantic":
            if entries != [adapter.SPECIALIZED_ENTRY]:
                raise AssertionError((name, entries))
        elif name == "constraint_identity":
            if set(entries) != {adapter.PROJECT_EQUAL, adapter.CONTINUATION_START,
                                adapter.CONTINUATION_RESUME}:
                raise AssertionError((name, entries))
        elif name == "candidate_version":
            if set(entries) != {adapter.RECONSTRUCT_ENTRY, adapter.PROJECT_EQUAL,
                                adapter.REGISTERED_ENTRY}:
                raise AssertionError((name, entries))
        elif set(entries) - allowed or (name in MACHINE_REQUIRED and not entries):
            raise AssertionError((name, entries))
        return result

    def semantic(case):
        index, (vector, seed) = next(indexed)
        return observe("semantic", vector.name, adapter.semantic, case,
                       index=index, seed=seed, budget=case.budget)

    def boundary(case):
        return observe("boundary", next(boundaries).name, adapter.boundary, case)

    with (
        adapter.specialization_scope() as cache,
        candidate_execution_guard(adapter.EVALUATOR_ENTRIES) as opened,
    ):
        if not boundaries_only:
            report = assess("complete-shear-constraints", semantic)
            if report.checked != len(vectors) or not report.vector_passed:
                raise AssertionError(report.failures[:10])
            record(vectors=report.checked)
        runtime = assess_boundaries("complete-shear-constraints", boundary)
        if not runtime.complete_contract or not runtime.passed:
            raise AssertionError(runtime.failures[:10])
        record(boundaries=len(BOUNDARY_CASES),
               deployments=len(cache))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("isolation", "graders", "boundaries"))
    args = parser.parse_args()
    if args.mode == "isolation":
        isolation()
    else:
        graders(boundaries_only=args.mode == "boundaries")
