"""Opt-in differential and failure checks for declaration-specialized SHEAR."""

from collections import defaultdict
from dataclasses import replace
from unittest.mock import patch

from shear import machine
from shear.examples._support import program
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.restricted import RestrictedExecutor
from shear.lang import load
from tests import constraint_functions_complete_candidate as candidate
from tests import constraint_functions_comparative_benchmark as benchmark
from tests.constraint_function_oracle import Vector, generated_budget_vector, generated_vector
from tests.constraint_functions_complete_acceptance import (
    EvaluatorMachineFault, candidate_execution_guard,
)
from tests.constraint_functions_encoding_experiment import _identity
from tests.constraint_functions_specialized_source import ENTRY, entities
from shear.hosted_bootstrap import artifacts


def _must_raise(error, call):
    try:
        call()
    except error:
        return
    raise AssertionError(f"expected {error.__name__}")


def _authority(executor, deployment, call, expected):
    with candidate_execution_guard({ENTRY}, fault=True):
        _must_raise(EvaluatorMachineFault, call)
    backing = deployment._artifact_set._artifacts
    key, original = next(iter(backing.items()))
    try:
        backing[key] = replace(original)
        with patch.object(machine, "run") as vm:
            _must_raise(AdmissionRejected, call)
            vm.assert_not_called()
    finally:
        backing[key] = original
    benchmark._checked_call(call, expected)
    executor.invalidate(deployment)
    _must_raise(AdmissionRejected, call)


def main():
    grouped = defaultdict(list)
    for generator in (generated_vector, generated_budget_vector):
        for seed in range(24):
            vector = generator(seed)
            grouped[candidate._constraint(vector.expression)].append(vector)
    collision = {b"a": 1, ("__type__", "bytes", "61"): 2}
    vector = Vector("typed_keys", ("one_of", (collision,)), collision, "satisfied")
    grouped[candidate._constraint(vector.expression)].insert(0, vector)
    count = 0
    for constraint, vectors in grouped.items():
        executor = RestrictedExecutor()
        deployment = executor.deploy(load(program(entities(constraint))))

        def invoke():
            return executor.run(deployment, ENTRY, subject, budget, registrations)

        with patch.object(artifacts, "artifact_id", _identity):
            for vector in vectors:
                subject = candidate._materialize_subject(vector.subject)
                registrations = vector.externals
                budget = vector.budget
                with candidate_execution_guard({ENTRY}) as opened:
                    benchmark._checked_call(invoke, vector.expected)
                    if not opened:
                        raise AssertionError(vector.name)
                count += 1
            for subject in (True, 5, {"item": 5}, {"item": -1}):
                for budget in (0, 1, 2, 3, 4, None):
                    for registrations in ((), (("sat", "violated"), ("vio", "satisfied"))):
                        expected = constraint.evaluate(
                            subject, benchmark._context(registrations, budget)
                        ).value
                        with candidate_execution_guard({ENTRY}) as opened:
                            benchmark._checked_call(invoke, expected)
                            if not opened:
                                raise AssertionError("no specialized opening")
                        count += 1
            _authority(executor, deployment, invoke, expected)
        print(f"{count} verdicts checked through {vector.name}", flush=True)
    print(f"{len(grouped)} declarations passed failure and recovery probes")


if __name__ == "__main__":
    main()
