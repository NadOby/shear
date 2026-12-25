"""GH-123 one-process-per-workload resource probe. Run from a SHEAR git checkout.

Set GH123_LIVE_LEAF=1 to repeat only live on the integrated leaf revision.

python3 tests/constraint_functions_scoped_resources.py > /tmp/shear-measure-rerun.jsonl

Use Python 3.14 on Linux with /proc mounted. Run from the repository root.
Each worker uses hash seed 0. For the audit table, take the largest
peak_bytes in warm_python and use maxrss_through_warm_kib for process
peak. Memory observations vary between runs.

Diagnostic only. No timing. Uses an exact git archive of the named revision.
Linux RSS is whole-process including imports, setup and allocator retention.
The initial high water mark precedes tracemalloc and dispatch tracing.
The final RSS includes all diagnostics. Python peaks are incremental traced
bytes for separate single warm calls (including normal adapter checks, trace
events and callback). Payload bytes sum canonical artifact-ID inputs, not
object memory or deployed compiler size. Weakref results cover sampled
ownership classes only. No quantity here establishes resource bounds.
"""
import gc
import hashlib
import inspect
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
import tempfile
import tracemalloc
import weakref
from collections import Counter

SHA = "c1702576c4b4a93aeac1e71f370d65a84a20b210"
NAMES = ("8", "64", "256", "live")
if os.getenv("GH123_LIVE_LEAF") == "1":
    SHA = "1bede064da469e407aadff11be71c1a6e63a736b"
    NAMES = ("live",)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def rss(field="VmRSS"):
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith(field + ":"):
            _, amount, unit = line.split()
            require(unit == "kB", "unexpected Linux VmRSS unit")
            return int(amount)
    raise RuntimeError("Linux VmRSS missing")


def allocations(fn, expected):
    require(not tracemalloc.is_tracing() and sys.gettrace() is None, "instrumentation active")
    gc.collect()
    tracemalloc.start(1)
    try:
        baseline = tracemalloc.get_traced_memory()[0]
        tracemalloc.reset_peak()
        result = fn()
        end, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    require(result == expected, "allocation pass verdict mismatch")
    return dict(peak_bytes=peak - baseline, end_bytes=end - baseline)


def payloads(executor, deployment):
    from shear import canonical_serialize, canonicalize
    from shear.hosted_bootstrap.artifacts import TARGET

    executor._check_deployment(deployment)
    total = 0
    for (entity, version), a in deployment.artifacts.items():
        require(a.domain == TARGET and (entity, version) == (a.entity, a.version)
                and a.state_id == deployment.source_state_id, "unexpected artifact")
        a.verify()
        fields = ("artifact", a.domain, a.generation, a.produced_by, a.state_id,
                  a.entity, a.version, a.owner, a.chunk)
        if a.reused_from is not None:
            fields += (a.reused_from,)
        raw = canonical_serialize(canonicalize(fields))
        require(hashlib.sha256(raw).hexdigest() == a.artifact_id, "payload mismatch")
        total += len(raw)
    native = executor._issued[deployment].snapshots
    require(native is not None, "native snapshots not enabled")
    return dict(admitted_targets=len(deployment.artifacts), target_payload_bytes=total,
                native_snapshot_count=len(native), source_state=deployment.source_state_id.value)


def dispatch(fn, expected, deployment, entries):
    from shear import machine

    require(sys.gettrace() is None and not tracemalloc.is_tracing(), "instrumentation active")
    code = machine._execute.__code__
    lines, base = inspect.getsourcelines(machine._execute)

    def locate(needle):
        found = [i for i, line in enumerate(lines, base) if line.strip() == needle]
        require(len(found) == 1, "VM dispatch loop changed")
        return found[0]

    fetch = locate("instr = chunk[pc]")
    consume = locate("op = instr[0]")
    chunks = {id(a.chunk) for a in deployment.artifacts.values()}
    starts = []
    counts = Counter()
    by_entry = Counter()
    fetched = 0

    def trace(frame, event, arg):
        nonlocal fetched
        if frame.f_code is not code:
            return None
        if event == "call":
            starts.append(frame.f_locals["entry"].value)
        elif event == "line" and frame.f_lineno == fetch:
            fetched += 1
        elif event == "line" and frame.f_lineno == consume:
            here = frame.f_locals
            chunk = here["chunk"]
            instr = here["instr"]
            require(((chunk is machine._RETURN and instr == ("RETURN",))
                     or (id(chunk) in chunks and instr[0] != "RETURN"))
                    and instr is chunk[here["pc"] - 1],
                    "dispatched instruction outside current target deployment")
            counts[instr[0]] += 1
            by_entry[here["entry"].value] += 1
        return trace

    sys.settrace(trace)
    try:
        result = fn()
    finally:
        sys.settrace(None)
    require(result == expected, "dispatch verdict mismatch")
    require(starts == [entry.value for entry in entries], "unexpected machine entries")
    require(fetched == sum(counts.values()) > 0, "fetch/dispatch totals disagree")
    return dict(vm_entries=starts, vm_dispatches=fetched, dispatches_by_entry=by_entry,
                synthetic_returns=counts["RETURN"], target_instructions=fetched - counts["RETURN"],
                dispatched_opcodes=counts, fetch_line=fetch, dispatch_line=consume)


def prepare(name):
    from shear import ConstraintResult, EvaluationContext, Evaluator, External
    from tests.constraint_functions_specialized_benchmark import b, candidate, _scaling_cases

    cases = _scaling_cases()
    if name != "live":
        row = next(r for r in cases if r["constraint_nodes"] == int(name))
        incumbent, fn = b._prepare(row)
        require(incumbent() == row["expected"], "wrong scaling control")
        return (fn, row["expected"], [candidate.SPECIALIZED_ENTRY],
                row["canonical_input_digest"], None)

    calls = [0]

    def check(subject):
        require(type(subject) is int and subject == 7, "unexpected callback subject")
        calls[0] += 1
        return ConstraintResult.SATISFIED

    declaration = External("check")
    ctx = EvaluationContext({"check": Evaluator(check)}, budget=None)
    require(declaration.evaluate(7, ctx) is ConstraintResult.SATISFIED and calls[0] == 1,
            "wrong callback control")
    calls[0] = 0

    def invoke():
        return candidate.evaluate_external("check", 7, None, check).outcome

    return (invoke, "satisfied", [candidate.CONTINUATION_START, candidate.CONTINUATION_RESUME],
            b._digest((declaration, 7, None, "live check(7) -> satisfied")), calls)


def probe(name, out):
    from tests import constraint_functions_complete_candidate as candidate

    fn, expected, entries, digest, calls = prepare(name)
    out.update(expected=expected, input_digest=digest)
    gc.collect()
    out["rss_before_scope_kib"] = rss()
    with candidate.specialization_scope(exact_artifact_snapshots=True) as cache:
        for _ in range(4):
            require(fn() == expected, "cold or warm verdict mismatch")
        require(len(cache) == 1, "expected one deployment")
        issued = next(iter(cache.values()))
        executor, deployment, entry = issued
        require(entry == entries[0], "unexpected entry")
        gc.collect()
        out["rss_warm_kib"] = rss()
        out["maxrss_through_warm_kib"] = rss("VmHWM")
        before = len(executor._trace._events)
        out["warm_python"] = [allocations(fn, expected) for _ in range(3)]
        out["events_added_by_three_calls"] = len(executor._trace._events) - before
        out.update(payloads(executor, deployment))
        out.update(dispatch(fn, expected, deployment, entries))
        require(len(cache) == 1 and next(iter(cache.values())) is issued, "cache changed")
        if calls is not None:
            require(calls[0] == 8, "wrong callback count")
            out["candidate_callbacks"] = calls[0]
        proofs = executor._proofs[deployment]
        require(len(proofs) == len(entries), "expected warm proof for each entry")
        refs = {
            "executor": [weakref.ref(executor)],
            "deployment": [weakref.ref(deployment)],
            "artifact_set": [weakref.ref(deployment._artifact_set)],
            "target_runtime": [weakref.ref(deployment._target.runtime)],
            "proofs": [weakref.ref(p) for p in proofs.values()],
            "target_artifacts": [weakref.ref(a) for a in deployment.artifacts.values()],
        }
    require(not cache, "scope did not clear")
    return refs


def worker(name):
    sys.path.insert(0, str(Path.cwd()))
    out = dict(revision=SHA, pid=os.getpid(), python=sys.version, platform=platform.platform(),
               case=name, hash_seed=os.environ["PYTHONHASHSEED"])
    refs = probe(name, out)
    gc.collect()
    gc.collect()
    out["rss_after_diagnostics_and_gc_kib"] = rss()
    out["weakrefs_checked"] = {k: len(v) for k, v in refs.items()}
    out["alive_after_gc"] = {k: sum(ref() is not None for ref in v) for k, v in refs.items()}
    print(json.dumps(out, sort_keys=True), flush=True)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker" and sys.argv[2] in NAMES:
        worker(sys.argv[2])
        return
    require(len(sys.argv) == 1, "run without arguments")
    image = subprocess.check_output(["git", "archive", "--format=tar", SHA])
    with tempfile.TemporaryDirectory(prefix="shear-resource-") as root:
        with tarfile.open(fileobj=io.BytesIO(image)) as archive:
            archive.extractall(root, filter="data")
        del image
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        for name in NAMES:
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", name],
                           check=True, env=env, cwd=root)


if __name__ == "__main__":
    main()
