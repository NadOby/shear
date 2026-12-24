"""Matched GH-123 success paths. Use specialized_benchmark --runtime --scope --verifier native."""

from shear import (
    CellDeclaration, ConstraintResult, EntityID, EvaluationContext, Evaluator,
    External, IntRange, IsKind, Relation, Role, Runtime,
)
from shear.examples._support import program
from tests import constraint_functions_complete_candidate as candidate
from tests.constraint_functions_complete_acceptance import candidate_execution_guard


WORKLOADS = {
    f"{kind}_{op}": (kind, op)
    for kind in ("cell", "relation", "external")
    for op in ("load", "write", "activate", "trial")
}


def _prepare(kind, operation, constructor):
    cell = EntityID("c")
    empty = program({})
    external = kind == "external"

    def check(subject):
        return ConstraintResult.SATISFIED if subject == 7 else ConstraintResult.VIOLATED

    context = EvaluationContext({"check": Evaluator(check)} if external else {})
    graph = {cell: CellDeclaration(External("check") if external else IsKind("int"), 7)}
    if kind == "relation":
        graph[EntityID("r")] = Relation(
            "checked", {"item": cell}, Role("item", IntRange(0, 10)),
        )
    state = program(graph)

    # Start activation and trial from an empty runtime on both sides.
    # This avoids accumulating history or requiring cell continuity.
    if operation == "write":
        runtime = constructor(state, context)

        def call():
            runtime.write(cell, 7)
            return runtime.read(cell)
    elif operation == "load":
        def call():
            return constructor(state, context).read(cell)
    elif operation == "activate":
        def call():
            runtime = constructor(empty, context)
            runtime.activate(state)
            return runtime.read(cell)
    elif operation == "trial":
        def call():
            return constructor(empty, context).trial(state).read(cell)
    else:
        raise ValueError(operation)
    return state.id.value, call


def rows():
    for name, (kind, operation) in WORKLOADS.items():
        digest, incumbent = _prepare(kind, operation, Runtime)
        other, challenger = _prepare(kind, operation, candidate.open_corpus_runtime)
        if digest != other or incumbent() != 7:
            raise RuntimeError(name)
        entries = (
            {candidate.CONTINUATION_START, candidate.CONTINUATION_RESUME}
            if kind == "external" else {candidate.SPECIALIZED_ENTRY}
        )
        with candidate_execution_guard(entries) as opened:
            if challenger() != 7 or {record[1] for record in opened} != entries:
                raise RuntimeError(f"unverified runtime operation {name}")
            if kind == "relation" and len({record[0] for record in opened}) != 2:
                raise RuntimeError(f"missing cell or relation deployment for {name}")
        yield dict(workload=name, expected=7, input_digest=digest,
                   calls=dict(incumbent=incumbent, candidate=challenger))
