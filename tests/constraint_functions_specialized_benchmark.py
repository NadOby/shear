"""One-process exploratory comparison of declaration-specialized VM evaluation.

Run as a fresh Python process and redirect stdout to retain the JSONL records.
The default timed VM path uses the test-only fused artifact encoder.
"""

import argparse
from contextlib import nullcontext
from functools import partial
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter_ns
from unittest.mock import patch

from shear import canonical_serialize, canonicalize
from shear.examples._support import program
from shear.hosted_bootstrap import artifacts
from shear.hosted_bootstrap.restricted import RestrictedExecutor
from shear.lang import load
from tests import constraint_functions_comparative_benchmark as b
from tests import constraint_functions_complete_candidate as candidate
from tests.constraint_functions_complete_acceptance import candidate_execution_guard
from tests.constraint_functions_encoding_experiment import _identity, check_encodings
from tests.constraint_functions_specialization_benchmark import _calibrate, _time_batch
from tests.constraint_functions_snapshot_experiment import snapshots

BLOCKS = 24
BATCHES = {"incumbent": 2048, "candidate": 1}
BOOTSTRAP_REPLICATES = 2000
SEED = 123


def _emit(kind, **fields):
    print(json.dumps(dict(kind=kind, **fields), sort_keys=True), flush=True)


def _incumbent(constraint, subject, context):
    return constraint.evaluate(subject, context).value


def _prepare(cases, entities, entry):
    deployments = {}
    prepared = []
    for case in cases:
        constraint = candidate._constraint(case["expression"])
        declaration = canonical_serialize(canonicalize(constraint))
        declaration_digest = sha256(declaration).hexdigest()
        if declaration not in deployments:
            start = perf_counter_ns()
            executor = RestrictedExecutor()
            deployment = executor.deploy(load(program(entities(constraint))))
            preparation_ns = perf_counter_ns() - start
            deployments[declaration] = executor, deployment
            _emit(
                "deployment", workload=case["name"],
                declaration_digest=declaration_digest,
                state=deployment.source_state_id.value,
                artifact_count=len(deployment.artifacts),
                cold_preparation_ns=preparation_ns,
            )
        executor, deployment = deployments[declaration]

        subject = candidate._materialize_subject(case["subject"])
        budget = case["budget"]
        registrations = case["externals"]
        context = b._context(registrations, budget)
        prepared.append(dict(
            workload=case["name"], expected=case["expected"],
            declaration_digest=declaration_digest,
            input_digest=b._digest((constraint, subject, budget, registrations)),
            calls={
                "incumbent": partial(_incumbent, constraint, subject, context),
                "candidate": partial(
                    executor.run, deployment, entry, subject, budget, registrations,
                ),
            },
        ))
    return prepared


def _check_candidate(row, entry, verifier):
    call = row["calls"]["candidate"]
    executor = call.func.__self__
    with candidate_execution_guard({entry}) as opened:
        # Bind inside the guard so the traced RestrictedExecutor.run is used.
        live_call = partial(executor.run, *call.args)
        b._checked_call(live_call, row["expected"])
    if not opened:
        raise RuntimeError(f"{row['workload']} failed admitted VM witness under {verifier}")


def _measure(row, worker=None):
    metadata = {key: value for key, value in row.items() if key != "calls"}
    pairs = []
    batches = BATCHES
    blocks = BLOCKS
    if worker is not None:
        blocks = 40
        batches = {}
        for path, call in row["calls"].items():
            for _ in range(30):
                b._checked_call(call, row["expected"])
            batches[path], elapsed = _calibrate(call, row["expected"])
            _emit("calibration", process=worker, workload=row["workload"],
                  path=path, elapsed_ns=elapsed, batch=batches[path])
    for block in range(blocks):
        order = tuple(batches)
        if (block + (worker or 0)) % 2:
            order = order[::-1]
        pair = dict(process=worker or 0, block=block, order=order, **metadata)
        for path in order:
            batch = batches[path]
            wall_ns, cpu_ns = _time_batch(row["calls"][path], batch, row["expected"])
            pair[path] = dict(
                batch=batch, wall_ns=wall_ns, cpu_ns=cpu_ns,
                wall_per_call_ns=wall_ns / batch, cpu_per_call_ns=cpu_ns / batch,
            )
        pairs.append(pair)
        _emit("paired_block", **pair)
    if worker is not None:
        return
    summary = b._summary(pairs, BOOTSTRAP_REPLICATES, SEED, False)
    _emit("summary", **metadata, **summary)


def _timed_semantic(case):
    """Keep fallback assertions in the guarded witnesses outside the clock."""
    request = b.CandidateInput(
        case["expression"], case["subject"], case["budget"], case["externals"],
    )

    def invoke():
        return candidate.semantic(request).outcome

    return invoke


def _scope_measurement(cases, entry, verifier, worker=None):
    rows = []
    with candidate.specialization_scope(
        exact_artifact_snapshots=verifier == "native",
    ) as cache:
        for case in cases:
            incumbent, challenger = b._prepare(case)
            expected = case["expected"]
            b._checked_call(incumbent, expected)
            prior = len(cache)
            with candidate_execution_guard({entry}) as opened:
                start = perf_counter_ns()
                b._checked_call(challenger, expected)
                elapsed = perf_counter_ns() - start
            if not opened:
                raise RuntimeError(case["name"])
            if len(cache) > prior:
                executor, deployment, _ = next(reversed(cache.values()))
                native = executor._issued[deployment].snapshots
                if (native is not None) != (verifier == "native"):
                    raise RuntimeError("unexpected verifier selected")
                _emit("deployment", workload=case["name"],
                      state=deployment.source_state_id.value,
                      artifact_count=len(deployment.artifacts),
                      native_snapshots=len(native or ()),
                      guarded_first_call_ns=elapsed)
            rows.append(dict(workload=case["name"], expected=expected,
                             input_digest=case["canonical_input_digest"],
                             calls=dict(incumbent=incumbent, candidate=challenger)))

        issued = dict(cache)
        check_encodings(
            ({"calls": {"vm": partial(executor.run, deployment, entry)}}, "vm")
            for executor, deployment, entry in cache.values()
        )
        for row, case in zip(rows, cases, strict=True):
            constraint = candidate._constraint(case["expression"])
            key = (canonical_serialize(canonicalize(constraint)), case["externals"],
                   candidate._PRIVATE_COMPILER_GENERATION,
                   candidate._PRIVATE_SEMANTIC_AUTHORITY)
            _, deployment, _ = issued[key]
            if verifier == "snapshot":
                context = snapshots(deployment)
            elif verifier == "fused":
                context = patch.object(artifacts, "artifact_id", _identity)
            else:
                context = nullcontext()
            with context:
                with candidate_execution_guard({entry}) as opened:
                    b._checked_call(row["calls"]["candidate"], row["expected"])
                    if not opened or opened[-1][0] != deployment.source_state_id:
                        raise RuntimeError(row["workload"])
                timed = dict(row, calls=dict(row["calls"], candidate=_timed_semantic(case)))
                _measure(timed, worker)
                with candidate_execution_guard({entry}) as opened:
                    b._checked_call(row["calls"]["candidate"], row["expected"])
                    if not opened or opened[-1][0] != deployment.source_state_id:
                        raise RuntimeError(row["workload"])
            if len(cache) != len(issued) or any(
                cache.get(k) is not v for k, v in issued.items()
            ):
                raise RuntimeError("specialized deployments changed during timing")


def _scaling_cases():
    from tests.constraint_functions_size_experiment import _cases

    return [row for row in _cases("representative-scaling") if "constraint_nodes" in row]


def _repeat(destination, verifier, scaling, runtime):
    destination.mkdir(parents=True)
    head = b._git_head()
    names = [row["name"] for row in _scaling_cases()] if scaling else b.REPRESENTATIVE
    if runtime:
        from tests.constraint_functions_runtime_benchmark import WORKLOADS
        names = WORKLOADS
    groups = {name: [] for name in names}
    for worker in range(3):
        path = destination / f"worker-{worker}.jsonl"
        with path.open("x", encoding="utf-8") as sink:
            subprocess.run(
                [sys.executable, "-m", "tests.constraint_functions_specialized_benchmark",
                 "--scope", "--verifier", verifier, "--worker", str(worker),
                 *(["--scaling"] if scaling else []),
                 *(["--runtime"] if runtime else [])],
                stdout=sink, check=True, env={**os.environ, "PYTHONHASHSEED": "0"},
            )
        records = [json.loads(line) for line in path.read_text().splitlines()]
        if (records[0]["head"] != head or records[-1]["kind"] != "complete"
                or records[0]["timing_verifier"] != verifier):
            raise RuntimeError("inconsistent worker evidence")
        for record in records:
            if record["kind"] == "paired_block":
                groups[record["workload"]].append(record)
    summaries = {}
    for name, pairs in groups.items():
        if ([(r["process"], r["block"]) for r in pairs]
                != [(w, i) for w in range(3) for i in range(40)]
                or len({(r["input_digest"], r["expected"]) for r in pairs}) != 1):
            raise RuntimeError(name)
        summaries[name] = b._summary(pairs, BOOTSTRAP_REPLICATES, SEED, False)
    (destination / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verifier", choices=("fused", "snapshot", "original", "native"),
                        default="fused", help="select a scoped verification experiment")
    parser.add_argument("--scope", action="store_true", help="time the candidate adapter")
    parser.add_argument("--scaling", action="store_true", help="exact 8/64/256-node graphs")
    parser.add_argument("--runtime", action="store_true", help="real admission and transitions")
    parser.add_argument("--full", action="store_true", help="use all frozen fixed vectors")
    parser.add_argument(
        "--check-only", action="store_true", help="verify all frozen fixed vectors without timing",
    )
    parser.add_argument("--repeat", type=Path, help="three calibrated workers")
    parser.add_argument("--worker", type=int, choices=range(3), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.runtime and (not args.scope or args.verifier != "native" or args.scaling
                         or args.full or args.check_only):
        parser.error("--runtime requires --scope --verifier native and no other suite")
    if args.scaling and (not args.scope or args.check_only or args.full):
        parser.error("--scaling requires --scope and excludes --full and --check-only")
    if args.repeat or args.worker is not None:
        if not args.scope or args.check_only or args.full:
            parser.error("calibrated runs require --scope on the representative or scaling suite")
        if args.repeat:
            _repeat(args.repeat, args.verifier, args.scaling, args.runtime)
            return 0
    if not args.scope and args.verifier != "fused":
        parser.error("--verifier requires --scope")
    if args.scope and args.check_only:
        parser.error("--scope requires timing")
    from tests.constraint_functions_specialized_source import ENTRY, entities

    suite = "full" if args.full or args.check_only else "representative"
    cases = [
        row for row in b._cases(suite)
        if row["origin"] == "Task24 frozen fixed vector"
    ]
    if args.scaling:
        suite, cases = "scaling", _scaling_cases()
    if args.runtime:
        from tests.constraint_functions_runtime_benchmark import WORKLOADS, rows as runtime_rows
        suite, cases = "runtime", WORKLOADS
    _emit(
        "environment", head=b._git_head(), pid=os.getpid(), python=sys.version,
        platform=platform.platform(), hash_seed=os.getenv("PYTHONHASHSEED"),
        scope=args.scope, suite=suite, workloads=len(cases), check_only=args.check_only,
        blocks=40 if args.worker is not None else (0 if args.check_only else BLOCKS),
        batches=BATCHES if args.worker is None else "calibrated", worker=args.worker,
        timing_verifier=args.verifier, bootstrap_seed=SEED,
        timing_method="Preallocate outcomes, time calls and stores, then check every verdict.",
    )
    if args.runtime:
        with candidate.specialization_scope():
            for row in runtime_rows():
                _measure(row, args.worker)
        _emit("complete", workloads=len(cases), check_only=False)
        return 0
    if args.scope:
        _scope_measurement(cases, ENTRY, args.verifier, args.worker)
        _emit("complete", workloads=len(cases), check_only=False)
        return 0
    rows = _prepare(cases, entities, ENTRY)
    for row in rows:
        b._checked_call(row["calls"]["incumbent"], row["expected"])
        _check_candidate(row, ENTRY, "original")
    check_encodings((row, "candidate") for row in rows)
    with patch.object(artifacts, "artifact_id", _identity):
        for row in rows:
            _check_candidate(row, ENTRY, "fused")
            metadata = {key: value for key, value in row.items() if key != "calls"}
            _emit("checked", **metadata, verifiers=("original", "fused"))
        if not args.check_only:
            for row in rows:
                _measure(row)
    _emit("complete", workloads=len(rows), check_only=args.check_only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
