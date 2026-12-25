"""Prepared workloads for the GH-123 specialization comparison."""

from dataclasses import replace
from functools import partial
from time import perf_counter_ns
from unittest.mock import patch

from shear import EntityID, EvaluationContext
from shear.examples._support import program
from shear.hosted_bootstrap.restricted import RestrictedExecutor, _PinnedResolver
from shear.lang import Function, load
from shear.relations import relation_of
from tests import constraint_functions_comparative_benchmark as b
from tests import constraint_functions_complete_candidate as candidate
from tests.constraint_function_oracle import all_fixed_vectors
from tests.constraint_functions_complete_acceptance import candidate_execution_guard
from tests.constraint_functions_specialization import handwritten, specialize


GENERATED_PATHS = {"handwritten": handwritten, "specialized": specialize}


def _vm_call(path, deployment_info, constraint, subject, budget):
    executor, deployment, entry = deployment_info
    if path == "generic":
        return partial(executor.run, deployment, entry, subject, constraint, budget, ())
    return partial(executor.run, deployment, entry, subject, budget)


def _incumbent(constraint, subject, context):
    return constraint.evaluate(subject, context).value


def _check_pair_short_circuit(path, deployment_info, constraint):
    _, deployment, _ = deployment_info
    guard_nodes = []
    for entity, value in deployment._target.state.values.items():
        relation = relation_of(value)
        if relation is not None and relation.kind == "lit" and relation.payload == 2:
            guard_nodes.append(entity)
    if len(guard_nodes) != 1:
        raise RuntimeError(f"{path} expected one budget-2 guard literal, got {guard_nodes}")
    guard_node = guard_nodes[0]
    original = _PinnedResolver.for_version
    opened = []

    def observe(resolver, version, entity, owner):
        chunk = original(resolver, version, entity, owner)
        opened.append(entity)
        return chunk

    with patch.object(_PinnedResolver, "for_version", observe):
        for subject, expected, reaches_guard in (
            (5, "unknown", True),
            (True, "violated", False),
        ):
            opened.clear()
            invoke = _vm_call(path, deployment_info, constraint, subject, 2)
            b._checked_call(invoke, expected)
            if (guard_node in opened) != reaches_guard:
                raise RuntimeError(
                    f"{path} budget-2 guard visitation mismatch for subject {subject!r}"
                )


def prepare():
    wanted = ("int_kind", "pair_three", "pair_two")
    vectors = {v.name: v for v in all_fixed_vectors() if v.name in wanted}
    vectors["pair_short"] = replace(
        vectors["pair_three"],
        name="pair_short",
        subject=True,
        budget=2,
        expected="violated",
    )
    setup = {"artifacts": {}, "states": {}, "preparation_ns": {}}
    deployments = {}
    constraints = {}
    rows = []
    for name in sorted(vectors):
        vector = vectors[name]
        if vector.expression not in constraints:
            constraints[vector.expression] = candidate._constraint(vector.expression)
        constraint = constraints[vector.expression]
        subject, budget, expected = vector.subject, vector.budget, vector.expected
        context = EvaluationContext(budget=budget)
        calls = {"incumbent": partial(_incumbent, constraint, subject, context)}
        b._checked_call(calls["incumbent"], expected)

        for path in ("generic", *GENERATED_PATHS):
            key = path, None if path == "generic" else vector.expression
            metadata_key = f"{name}:{path}"
            if key not in deployments:
                start = perf_counter_ns()
                if path == "generic":
                    deployments[key] = candidate._private_semantic_preparation(
                        constraint, budget, candidate._PRIVATE_COMPILER_GENERATION,
                        (), candidate._PRIVATE_SEMANTIC_AUTHORITY,
                    )
                else:
                    entry = EntityID(f"constraint.{path}")
                    fn = Function(("subject", "budget"), GENERATED_PATHS[path](constraint))
                    executor = RestrictedExecutor()
                    deployment = executor.deploy(load(program({entry: fn})))
                    deployments[key] = executor, deployment, entry
                setup["preparation_ns"][metadata_key] = perf_counter_ns() - start

            deployment_info = deployments[key]
            _, deployment, entry = deployment_info
            with candidate_execution_guard({entry}) as opened:
                invoke = _vm_call(path, deployment_info, constraint, subject, budget)
                result = invoke()
            if not opened or result != expected:
                raise RuntimeError(
                    f"{name}:{path} guarded result {result!r}, "
                    f"expected {expected!r}, opened {len(opened)} evaluator roots"
                )
            calls[path] = _vm_call(path, deployment_info, constraint, subject, budget)
            b._checked_call(calls[path], expected)
            setup["artifacts"][metadata_key] = len(deployment.artifacts)
            setup["states"][metadata_key] = str(deployment.source_state_id)

        rows.append(dict(
            name=name,
            expected=expected,
            digest=b._digest((constraint, subject, budget, ())),
            calls=calls,
        ))

    pair = vectors["pair_three"].expression
    for path in GENERATED_PATHS:
        _check_pair_short_circuit(path, deployments[path, pair], constraints[pair])

    for expression, constraint in constraints.items():
        paths = {
            "generic": deployments["generic", None],
            **{path: deployments[path, expression] for path in GENERATED_PATHS},
        }
        for subject in (True, -1, 0, 10, 11):
            for budget in (None, 0, 1, 2, 3):
                expected = _incumbent(constraint, subject, EvaluationContext(budget=budget))
                for path, deployment_info in paths.items():
                    result = _vm_call(path, deployment_info, constraint, subject, budget)()
                    if result != expected:
                        raise RuntimeError(
                            f"{path} differential mismatch for {expression!r}, "
                            f"subject {subject!r}, budget {budget!r}: "
                            f"expected {expected!r}, got {result!r}"
                        )
    return rows, setup
