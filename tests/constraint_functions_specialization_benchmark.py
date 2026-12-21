"""Fresh-process paired warm latency benchmark for specialization cases."""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import ExitStack
import json
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
from time import perf_counter_ns, process_time_ns
import traceback

from tests import constraint_functions_comparative_benchmark as b

PATHS = ("incumbent", "generic", "handwritten", "specialized")
WORKLOADS = {"int_kind", "pair_three", "pair_two", "pair_short"}
WORKERS = 3
BLOCKS = 40
WARMUPS = 30
TARGET_NS = 20_000_000
MAX_BATCH = 1_000_000
BOOTSTRAP_REPLICATES = 2000
SEED = 123
TIMING_METHOD = (
    "Record elapsed perf_counter_ns and process_time_ns around the loop "
    "calling the prepared path and storing each outcome. Allocate the outcome "
    "list before timing and validate every outcome after both clocks stop."
)


def _time_batch(function, count: int, expected: str) -> tuple[int, int]:
    outcomes = [None] * count
    indices = range(count)
    cpu_start = process_time_ns()
    wall_start = perf_counter_ns()
    for index in indices:
        outcomes[index] = function()
    wall_ns = perf_counter_ns() - wall_start
    cpu_ns = process_time_ns() - cpu_start
    for outcome in outcomes:
        if outcome != expected:
            raise RuntimeError(
                f"semantic mismatch: expected {expected!r}, got {outcome!r}"
            )
    return wall_ns, cpu_ns


def _calibrate(function, expected: str) -> tuple[int, int]:
    count = 1
    while True:
        wall_ns, _ = _time_batch(function, count, expected)
        if wall_ns >= TARGET_NS:
            return count, wall_ns
        if count >= MAX_BATCH:
            raise RuntimeError(
                "timing resolution unavailable: maximum batch too short"
            )
        count = min(MAX_BATCH, count * 2)


def _measure_workload(row: dict, worker: int, head: str, randomizer: random.Random):
    calls = row["calls"]
    expected = row["expected"]
    if set(calls) != set(PATHS):
        raise RuntimeError("unexpected benchmark paths")
    for path in PATHS:
        for _ in range(WARMUPS):
            b._checked_call(calls[path], expected)
    calibration = {path: _calibrate(calls[path], expected) for path in PATHS}
    calibrated_ns = {path: elapsed for path, (_, elapsed) in calibration.items()}

    for start in range(0, BLOCKS, len(PATHS)):
        base_order = list(PATHS)
        randomizer.shuffle(base_order)
        for shift in range(len(PATHS)):
            order = base_order[shift:] + base_order[:shift]
            result = {}
            for path in order:
                count, _ = calibration[path]
                wall_ns, cpu_ns = _time_batch(calls[path], count, expected)
                result[path] = dict(
                    batch=count, wall_ns=wall_ns, cpu_ns=cpu_ns,
                    wall_per_call_ns=wall_ns / count,
                    cpu_per_call_ns=cpu_ns / count,
                )
            yield dict(
                kind="paired_block", process=worker, head=head,
                workload=row["name"], block=start + shift, order=order,
                input_digest=row["digest"], expected=expected,
                calibrated_ns=calibrated_ns, **result,
            )


def _worker(output: Path, worker: int, head: str, fused=False) -> None:
    if b._git_head() != head:
        raise RuntimeError("HEAD changed between controller and worker")
    seed = SEED + worker
    randomizer = random.Random(seed)
    with (output / f"blocks-process-{worker}.jsonl").open("x", encoding="utf-8") as sink, ExitStack() as stack:
        name = None
        try:
            from tests.constraint_functions_specialization_cases import prepare

            rows, setup = prepare()
            if fused:
                from tests.constraint_functions_encoding_experiment import fused_verifier

                stack.enter_context(fused_verifier(rows))
            environment = dict(
                fused_encoding=fused,
                worker=worker, pid=os.getpid(), head=head, setup=setup,
                platform=platform.platform(), python=sys.version,
                hash_seed=os.getenv("PYTHONHASHSEED"), seed=seed,
                timing_method=TIMING_METHOD, paths=PATHS, blocks=BLOCKS,
                warmups=WARMUPS, target_ns=TARGET_NS, max_batch=MAX_BATCH,
                bootstrap_replicates=BOOTSTRAP_REPLICATES, bootstrap_seed=SEED,
            )
            metadata_file = output / f"environment-{worker}.json"
            with metadata_file.open("x", encoding="utf-8") as metadata:
                metadata.write(json.dumps(environment, indent=2, sort_keys=True) + "\n")
            for row in rows:
                name = row["name"]
                for block in _measure_workload(row, worker, head, randomizer):
                    sink.write(json.dumps(block, sort_keys=True) + "\n")
                    sink.flush()
        except BaseException as exc:
            failure = dict(
                kind="failure", process=worker, head=head, workload=name,
                error_type=type(exc).__name__, error=str(exc),
                traceback=traceback.format_exc(),
            )
            sink.write(json.dumps(failure, sort_keys=True) + "\n")
            raise


def _aggregate(output: Path, head: str) -> dict:
    groups = defaultdict(list)
    for worker in range(WORKERS):
        blocks_file = output / f"blocks-process-{worker}.jsonl"
        with blocks_file.open(encoding="utf-8") as source:
            for line in source:
                row = json.loads(line)
                if row.get("kind") == "failure":
                    raise RuntimeError(row)
                if row["process"] != worker or row["head"] != head:
                    raise RuntimeError(f"unexpected process or HEAD in block: {row}")
                if sorted(row["order"]) != sorted(PATHS):
                    raise RuntimeError(f"unexpected measurement order: {row}")
                groups[row["workload"]].append(row)
    if set(groups) != WORKLOADS:
        raise RuntimeError(f"unexpected workload names: {set(groups)}")

    expected_pairs = {
        (worker, block) for worker in range(WORKERS) for block in range(BLOCKS)
    }
    summaries = {}
    for name, entries in groups.items():
        pairs = {(row["process"], row["block"]) for row in entries}
        if len(entries) != len(expected_pairs) or pairs != expected_pairs:
            raise RuntimeError(f"bad sample count or process/block coverage: {name}")
        if len({(row["input_digest"], row["expected"]) for row in entries}) != 1:
            raise RuntimeError(f"inconsistent workload digest or expected verdict: {name}")
        summaries[name] = {}
        for path in PATHS[1:]:
            paired = [dict(row, candidate=row[path]) for row in entries]
            summaries[name][path] = b._summary(
                paired, BOOTSTRAP_REPLICATES, SEED, True
            )
    return summaries


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--worker", type=int, choices=range(WORKERS))
    parser.add_argument("--head")
    parser.add_argument("--fused", action="store_true")
    args = parser.parse_args()
    if args.worker is not None:
        if args.head is None:
            parser.error("--worker requires --head")
        _worker(args.output_dir, args.worker, args.head, args.fused)
        return 0

    try:
        args.output_dir.mkdir(parents=True)
    except FileExistsError:
        parser.error(f"output directory already exists: {args.output_dir}")
    head = b._git_head()
    for worker in range(WORKERS):
        subprocess.run(
            [sys.executable, "-m", "tests.constraint_functions_specialization_benchmark",
             "--output-dir", str(args.output_dir), "--worker", str(worker), "--head", head,
             *(["--fused"] if args.fused else [])],
            check=True, env={**os.environ, "PYTHONHASHSEED": "0"},
        )
    summaries = _aggregate(args.output_dir, head)
    with (args.output_dir / "summary.json").open("x", encoding="utf-8") as sink, ExitStack() as stack:
        sink.write(json.dumps(summaries, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
