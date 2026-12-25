"""Measure a generic evaluator with budget charging and dispatch in one function."""

import argparse
import json
from statistics import median
from contextlib import contextmanager
from unittest.mock import patch

from shear import EntityID
from shear.lang import Function, links
from tests import constraint_functions_complete_candidate as candidate
from tests import constraint_functions_comparative_benchmark as benchmark
from tests.constraint_functions_specialization_benchmark import _time_batch
from tests import constraint_functions_snapshot_experiment as snapshot
from tests.constraint_function_oracle import all_fixed_vectors
from tests.constraint_functions_complete_acceptance import candidate_execution_guard
from tests.constraint_functions_indexed_experiment import indexed


_ORIGINAL_ENTITIES = candidate._registered_entities


def _charged_body(expression: tuple) -> tuple:
    if expression == ("arg", "remaining"):
        return ("arg", "charged")
    if expression[0] == "lit":
        return expression
    return tuple(
        _charged_body(operand) if isinstance(operand, tuple) else operand
        for operand in expression
    )


def compact_entities():
    entities = _ORIGINAL_ENTITIES()
    evaluate = candidate.REGISTERED_EVALUATE
    node = candidate.REGISTERED_NODE
    remaining = ("arg", "remaining")
    body = (
        "if", ("eq", remaining, ("lit", 0)),
        ("tuple", ("lit", "unknown"), ("lit", 0)),
        (
            "let", "charged",
            (
                "if", ("eq", remaining, ("lit", None)),
                ("lit", None), ("sub", remaining, ("lit", 1)),
            ),
            _charged_body(entities[node].body),
        ),
    )
    evaluate_links = EntityID(f"{evaluate.value}.links")
    node_links = EntityID(f"{node.value}.links")
    targets = {
        label: target
        for label, target in entities[node_links].roles.items()
        if label != "function"
    }
    entities[evaluate] = Function(entities[evaluate].params, body)
    entities[evaluate_links] = links(evaluate, **targets)
    return candidate._projection_static_closure(entities, candidate.REGISTERED_ENTRY)


@contextmanager
def compact_source():
    candidate._generic_ordinary_deployment.cache_clear()
    candidate._generic_registered_deployment.cache_clear()
    try:
        with patch.object(candidate, "_registered_entities", compact_entities):
            yield
    finally:
        candidate._generic_ordinary_deployment.cache_clear()
        candidate._generic_registered_deployment.cache_clear()


def check_oracle() -> int:
    vectors = all_fixed_vectors()
    forms = {vector.expression[0] for vector in vectors}
    if forms != {
        "is_kind", "int_range", "length", "one_of", "all_of", "any_of",
        "not", "role", "external",
    }:
        raise RuntimeError(f"unexpected fixed oracle coverage: {forms}")
    executor, deployment, entry = candidate._private_semantic_preparation(
        candidate._constraint(vectors[0].expression), vectors[0].budget,
        candidate._PRIVATE_COMPILER_GENERATION, (),
        candidate._PRIVATE_SEMANTIC_AUTHORITY,
    )
    first = vectors[0]
    executor.run(deployment, entry, candidate._materialize_subject(first.subject),
                 candidate._constraint(first.expression), first.budget, first.externals)
    with indexed(deployment), candidate_execution_guard({entry}) as opened:
        for vector in vectors:
            before = len(opened)
            result = executor.run(
                deployment, entry, candidate._materialize_subject(vector.subject),
                candidate._constraint(vector.expression), vector.budget, vector.externals,
            )
            if len(opened) == before or result != vector.expected:
                raise RuntimeError(
                    f"{vector.name}: expected {vector.expected!r}, got {result!r}; "
                    f"opened {len(opened) - before} evaluator roots"
                )
    return len(vectors)


def representative():
    """Smoke test the complete adapter on all 15 pinned cases."""
    for row in benchmark._cases("representative"):
        calls = benchmark._prepare(row)
        expected = row["expected"]
        benchmark._checked_call(calls[1], expected)
        _, deployment, entry = candidate._generic_registered_deployment(
            row["externals"], candidate._PRIVATE_COMPILER_GENERATION,
            candidate._PRIVATE_SEMANTIC_AUTHORITY,
        )
        with indexed(deployment):
            with candidate_execution_guard({entry}) as opened:
                benchmark._checked_call(calls[1], expected)
                if not opened:
                    raise RuntimeError(row["name"])
            timings = [[], []]
            for block in range(24):
                for path in (block % 2, 1 - block % 2):
                    count = 2048 if path == 0 else 1
                    elapsed, _ = _time_batch(calls[path], count, expected)
                    timings[path].append(elapsed / count)
            print(json.dumps(dict(
                name=row["name"], digest=row["canonical_input_digest"],
                ratio=median(timings[1]) / median(timings[0]),
                artifacts=len(deployment.artifacts), timings=timings,
            )), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--representative", action="store_true")
    args = parser.parse_args()
    with compact_source():
        checked = check_oracle()
        if args.check_only:
            print(f"Checked {checked} fixed vectors across nine forms")
            return
        if args.representative:
            return representative()
        snapshot.run(indexed)


if __name__ == "__main__":
    main()
