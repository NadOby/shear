"""GH-123 Linux cold diagnostic. Run python3 tests/constraint_functions_scoped_cold.py.

Set GH123_LIVE_LEAF=1 to repeat only live on the integrated leaf revision.

One process per pair. Inputs and imports precede timing. The incumbent has
no compiler, so its public evaluation is the entire first call. Candidate
total includes adapter work, lazy preparation and execution. Boundary
wrappers include minor clock overhead. Post-admission time starts at
deploy return, including cache publication and first proof checks. Scope
entry and exit are separate. Transition changes compiler generation only,
keeping the original deployment alive. No warm observations.
"""
import io
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import tarfile
import tempfile
from time import perf_counter_ns as clock
from unittest.mock import patch

SHA = "3aeb0c4818bf63455f45e10055444fead5ce1412"


CASES = ("8", "64", "256", "live")
if os.getenv("GH123_LIVE_LEAF") == "1":
    SHA = "1bede064da469e407aadff11be71c1a6e63a736b"
    CASES = ("live",)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def inputs(name, *, witness=False):
    from shear import ConstraintResult, EvaluationContext, Evaluator, External
    from tests.constraint_functions_specialized_benchmark import b, candidate, _scaling_cases

    calls = []
    if name == "live":
        def check(subject):
            return ConstraintResult.SATISFIED

        def observed(subject):
            calls.append(subject)
            return ConstraintResult.SATISFIED

        callback = observed if witness else check

        declaration = External("check")
        context = EvaluationContext({"check": Evaluator(callback)}, budget=None)
        digest = b._digest((declaration, 7, None, "live check(7) -> satisfied"))
        return (lambda: declaration.evaluate(7, context).value,
                lambda: candidate.evaluate_external("check", 7, None, callback),
                digest, "satisfied", calls)

    row = next(r for r in _scaling_cases() if r["constraint_nodes"] == int(name))
    incumbent, _ = b._prepare(row)
    case = b.CandidateInput(row["expression"], row["subject"], row["budget"], row["externals"])
    return (incumbent, lambda: candidate.semantic(case), row["canonical_input_digest"],
            row["expected"], calls)


def measure_candidate(name, invoke, expected, out):
    from tests import constraint_functions_complete_candidate as candidate
    from tests import constraint_functions_specialized_source as specialized

    module, attr = ((candidate, "continuation_entities") if name == "live"
                    else (specialized, "entities"))
    if name == "live" and hasattr(candidate, "_external_leaf_entities"):
        attr = "_external_leaf_entities"
    generate = getattr(module, attr)
    load = candidate.load
    deploy = candidate.RestrictedExecutor.deploy
    marks = []

    def source(*args, **kwargs):
        marks.append(clock())
        return generate(*args, **kwargs)

    def loaded(*args, **kwargs):
        result = load(*args, **kwargs)
        marks.append(clock())
        return result

    def admitted(*args, **kwargs):
        marks.append(clock())
        result = deploy(*args, **kwargs)
        marks.append(clock())
        return result

    with (patch.object(module, attr, source), patch.object(candidate, "load", loaded),
          patch.object(candidate.RestrictedExecutor, "deploy", admitted)):
        start = clock()
        with candidate.specialization_scope(exact_artifact_snapshots=True) as cache:
            out["scope_entry_ns"] = clock() - start
            for generation, phase in ((1, "cold"), (2, "transition")):
                marks.clear()
                with patch.object(candidate, "_PRIVATE_COMPILER_GENERATION", generation):
                    start = clock()
                    observation = invoke()
                    end = clock()
                require(observation.outcome == expected and not observation.incumbent_calls,
                        "wrong candidate result")
                require(len(cache) == generation and len(marks) == 4, "unexpected preparation")
                source_start, source_end, deploy_start, deploy_end = marks
                out[phase] = dict(
                    compiler_generation=generation,
                    source_ns=source_end - source_start,
                    compile_admit_ns=deploy_end - deploy_start,
                    through_preparation_ns=deploy_end - start,
                    post_admission_ns=end - deploy_end,
                    total_ns=end - start,
                    artifacts=len(next(reversed(cache.values()))[1].artifacts),
                )
            start = clock()
        out["scope_exit_ns"] = clock() - start
        require(not cache, "scope did not clear")


def worker(name, index):
    sys.path.insert(0, str(Path.cwd()))
    incumbent, invoke, digest, expected, _ = inputs(name)
    out = dict(case=name, sample=index, revision=SHA, pid=os.getpid(), input_digest=digest,
               expected=expected, python=sys.version, platform=platform.platform(),
               cpu=next(line for line in Path("/proc/cpuinfo").read_text().splitlines()
                        if line.startswith("model name")), affinity=sorted(os.sched_getaffinity(0)),
               hash_seed=os.environ["PYTHONHASHSEED"],
               limits={key: resource.getrlimit(getattr(resource, key))
                       for key in ("RLIMIT_CPU", "RLIMIT_AS", "RLIMIT_STACK")},
               candidate_first=bool(index % 2))
    if out["candidate_first"]:
        measure_candidate(name, invoke, expected, out)
    start = clock()
    result = incumbent()
    out["incumbent_ns"] = clock() - start
    require(result == expected, "wrong incumbent result")
    if not out["candidate_first"]:
        measure_candidate(name, invoke, expected, out)

    print(json.dumps(out, sort_keys=True), flush=True)


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        worker(sys.argv[2], int(sys.argv[3]))
        return
    require(len(sys.argv) == 1, "run without arguments")
    image = subprocess.check_output(["git", "archive", "--format=tar", SHA])
    with tempfile.TemporaryDirectory(prefix="shear-cold-") as root:
        with tarfile.open(fileobj=io.BytesIO(image)) as archive:
            archive.extractall(root, filter="data")
        del image
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        for index in range(10):
            for name in CASES:
                subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker",
                                name, str(index)], check=True, env=env, cwd=root)


if __name__ == "__main__":
    main()
