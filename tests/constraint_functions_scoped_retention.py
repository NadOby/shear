"""Run python3 tests/constraint_functions_scoped_retention.py from the repo root.

Set GH123_LIVE_LEAF=1 to repeat only live on the integrated leaf revision.

Fresh Linux workers from the same archive as scoped_resources. Fixed-key
measurements count new event objects and their instance dictionaries plus
the change in list capacity. Referents are excluded to avoid counting shared
objects. Tracemalloc separately measures all surviving new Python allocations
since warmup, including instrumentation noise. Only the many-key worker's
RSS and process high water marks are free of tracemalloc overhead.
"""
import gc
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

from constraint_functions_scoped_resources import SHA, prepare, require, rss

CASES = ("live",) if os.getenv("GH123_LIVE_LEAF") == "1" else ("8", "live", "many")


def sample(case, phase, **fields):
    gc.collect()
    gc.collect()
    if tracemalloc.is_tracing():
        fields["traced_bytes"] = tracemalloc.get_traced_memory()[0]
    print(json.dumps(dict(case=case, phase=phase, rss_kib=rss(), peak_kib=rss("VmHWM"),
                          **fields), sort_keys=True), flush=True)


def fixed(cache, case, prepared):
    fn, expected, entries, digest, callbacks = prepared
    for _ in range(4):
        require(fn() == expected, "warmup failed")
    ((executor, deployment, entry),) = cache.values()
    require(entry == entries[0], "unexpected entry")
    events = executor._trace._events
    start = len(events)
    capacity = sys.getsizeof(events)
    sample(case, "warm", events=start, digest=digest)
    tracemalloc.start(1)
    previous = 0
    for count in (0, 1, 16, 128, 1024):
        for _ in range(previous, count):
            require(fn() == expected, "warm verdict mismatch")
        previous = count
        require(len(cache) == 1 and len(events) == start + count * len(entries),
                "unexpected cache or trace growth")
        if callbacks is not None:
            require(callbacks[0] == count + 4, "callback mismatch")
        shallow = sum(sys.getsizeof(events[i]) + sys.getsizeof(vars(events[i]))
                      for i in range(start, len(events)))
        sample(case, "warm_calls", calls=count, added_events=len(events) - start,
               event_bytes=shallow, list_delta_bytes=sys.getsizeof(events) - capacity)
    tracemalloc.stop()


def many(cache, candidate):
    for n in range(1, 129):
        request = candidate.CandidateInput(("int_range", 0, n), 0, None, ())
        require(candidate.semantic(request).outcome == "satisfied", "wrong verdict")
        require(len(cache) == n, "unexpected deployment count")
        if n in (1, 8, 16, 32, 64, 96, 128):
            sample("many", "deployed", keys=n)


def worker(case):
    sys.path.insert(0, str(Path.cwd()))
    from tests import constraint_functions_complete_candidate as candidate

    prepared = prepare(case) if case != "many" else None
    sample(case, "baseline", revision=SHA, python=sys.version, platform=platform.platform(),
           hash_seed=os.environ["PYTHONHASHSEED"], pid=os.getpid())
    with candidate.specialization_scope() as cache:
        if case == "many":
            many(cache, candidate)
        else:
            fixed(cache, case, prepared)
        refs = [weakref.ref(obj) for ex, dep, _ in cache.values()
                for obj in (ex, dep, ex._trace)]
    require(not cache, "cache not cleared")
    gc.collect()
    gc.collect()
    alive = sum(ref() is not None for ref in refs)
    sample(case, "released", keys=len(cache), checked=len(refs), alive=alive)
    require(not alive, "executor, deployment or trace retained")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker" and sys.argv[2] in CASES:
        worker(sys.argv[2])
        return
    require(len(sys.argv) == 1, "run without arguments")
    image = subprocess.check_output(["git", "archive", "--format=tar", SHA])
    with tempfile.TemporaryDirectory(prefix="shear-retention-") as root:
        with tarfile.open(fileobj=io.BytesIO(image)) as archive:
            archive.extractall(root, filter="data")
        del image
        env = dict(os.environ, PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
        env.pop("PYTHONPATH", None)
        for case in CASES:
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker", case],
                           check=True, env=env, cwd=root)


if __name__ == "__main__":
    main()
