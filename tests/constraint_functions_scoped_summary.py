"""Recompute warm statistics from GH-123 three-worker directories.

python3 -m tests.constraint_functions_scoped_summary DIR [DIR ...] > summary.json
The specialized driver always labels reports exploratory. Verify its stored
sampling evidence separately. This does not certify terminal acceptance.
"""
from collections import defaultdict
import json
from pathlib import Path
import sys

from tests.constraint_functions_comparative_benchmark import _summary, PROTOCOL


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def read(directory):
    groups = defaultdict(list)
    paths = ["incumbent", "candidate"]
    environments = []
    for worker in range(3):
        file = directory / f"worker-{worker}.jsonl"
        records = [json.loads(line) for line in file.read_text().splitlines()]
        env, end = records[0], records[-1]
        environments.append(env)
        require(env["kind"] == "environment" and env["scope"]
                and env["timing_verifier"] == "native" and env["worker"] == worker
                and env["hash_seed"] == "0" and env["blocks"] == 40
                and env["bootstrap_seed"] == 123 and end["kind"] == "complete"
                and env["workloads"] == end["workloads"], file)
        calibration = {}
        for row in records[1:-1]:
            name = row["workload"]
            if row["kind"] == "deployment":
                continue
            require(row["process"] == worker, file)
            if row["kind"] == "calibration":
                key = name, row["path"]
                require(key not in calibration and row["batch"] > 0
                        and row["elapsed_ns"] >= PROTOCOL["target_block_ns"], key)
                calibration[key] = row["batch"]
                continue
            require(row["kind"] == "paired_block", row["kind"])
            order = paths[::-1] if (worker + row["block"]) % 2 else paths
            require(row["order"] == order, name)
            for path in paths:
                block = row[path]
                require(block["batch"] == calibration[name, path]
                        and block["wall_per_call_ns"] == block["wall_ns"] / block["batch"]
                        and block["wall_ns"] > 0, (name, path))
            groups[name].append(row)
        require(len(groups) == env["workloads"] and len(calibration) == 2 * len(groups), file)
    for field in ("suite", "head", "platform", "python"):
        require(len({env[field] for env in environments}) == 1, field)
    result = {}
    for name, pairs in groups.items():
        require([(row["process"], row["block"]) for row in pairs]
                == [(w, i) for w in range(3) for i in range(40)], name)
        require(len({(r["input_digest"], r["expected"]) for r in pairs}) == 1, name)
        result[name] = dict(
            _summary(pairs, 2000, 123, qualifying=False),
            input_digest=pairs[0]["input_digest"], expected=pairs[0]["expected"],
            below_target={p: sum(r[p]["wall_ns"] < PROTOCOL["target_block_ns"]
                                 for r in pairs) for p in paths},
        )
    return dict(workers=environments, workloads=result)


if __name__ == "__main__":
    if not sys.argv[1:]:
        raise SystemExit(__doc__)
    print(json.dumps([read(Path(d)) for d in sys.argv[1:]], indent=2))
