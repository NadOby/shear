"""GH-406: shapes.sr as native code checks what was found about every program, and refuses what is forged.

The Python machine needs minutes for the largest functions, so this is where all programs are checked. Replay from the
repository root with the pinned LLVM tools:

    python3 -B -m tests.native_shapes_acceptance --seed 1
"""
import argparse
import random
import struct
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments import native_recursion
from shear import EntityID
from shear.lang import run
from tests import native_functions_harness as native
from tests.native_built_acceptance import made_of
from tests.native_compiler_acceptance import deepest
from tests.shapes_values import Trial, Wrong, forged
from tests.test_claims import each_kind, programs, random_programs
from tests.test_shapes import DEEP, SOURCE, checked, questions, shapes_runtime

FORGED, RUNS = 3, 100  # changes of the evidence for each function, and runs with values for each that is accepted


def answers(made, image, cases):
    """What ``holds`` says about each case. There is no comparison with the Python machine, which would take too long.

    Native code has no length of a text yet (step 9 of the order of work). It says so, and then the Python machine answers.
    """

    def ask(at, args):
        regions = native.place(native_recursion.entrance(args))
        first, (size, call) = regions[-1].start, at.symbols[EntityID("holds")]
        error, root, count = (at.out.start + n for n in (0, native.ERROR_BYTES, native.ERROR_BYTES + 16))
        status, out = at.call(size, first, count, error)
        assert status == native.OK, f"size status {status}"
        need, = struct.unpack("<Q", out[native.ERROR_BYTES + 16:])
        store = native.Region(need)
        status, out = at.call(call, first, store.start, need, root, error)

        if status == native.UNSUPPORTED:
            raise Answer("unsupported")

        assert status == native.OK, f"status {status}"
        answer = at.decode(out[native.ERROR_BYTES:native.ERROR_BYTES + 16], [])

        for region in (*regions, store):
            region.release()

        raise Answer(answer)

    messages = native.run(image, made, [lambda at, a=args: ask(at, a) for args in cases])
    known = {"Answer: True": True, "Answer: False": False, "Answer: unsupported": None}
    assert known.keys() >= {*messages}, [one for one in messages if one not in known][:4]
    left = messages.count("Answer: unsupported")
    print(f"{left} of {len(cases)} answers from the Python machine", flush=True)
    assert left <= max(len(cases) // 50, 2), "native code answers too little"
    return [run(shapes_runtime(), EntityID("holds"), *args) if (answer := known[one]) is None else answer
            for one, args in zip(messages, cases, strict=True)]


class Answer(Exception):
    """The harness passes on only what a check raises."""


def check(seed, count, directory):
    rng, started = random.Random(seed), time.monotonic()
    _, made, image = made_of(SOURCE.read_text(encoding="utf-8"), directory)
    print(f"native code after {time.monotonic() - started:.0f} s, {deepest(image)} bytes of stack", flush=True)
    found = [(name, one) for name, state in (*programs(), *each_kind()) for one in questions(state)]
    found.append(("a text", checked("fn f() -> int in 2..2:\n    len(\"ab\")\n")))
    here = len(found)
    found += [("a random program", one) for state in random_programs(seed, count) for one in questions(state)]
    assert not (lost := [(name, one.entity, one.lost) for name, one in found[:here] if one.lost]), lost
    written = [(name, one) for name, one in found if one.way is not None]
    assert sum(one.way is None and not one.miscounted for _, one in found) <= len(found) // 1000, "too much has no evidence"
    wrong = [(name, one.entity) for (name, one), holds in zip(
        written, answers(made, image, [one.arguments() for _, one in written]), strict=True) if not holds]
    assert not wrong, wrong[:6]
    print(f"{here} functions here and {len(found) - here} random ones, {len(found) - len(written)} without evidence. "
          "The evidence for all others holds", flush=True)
    cases = [(one, forged(rng, one.way)) for _, one in written for _ in range(FORGED)]
    accepted = [case for case, holds in zip(
        cases, answers(made, image, [(*one.question, way, ("empty",), 0, DEEP) for one, way in cases]), strict=True) if holds]
    runs = 0

    for one, way in accepted:
        trial = Trial(rng, *one.question, way)

        try:
            runs += sum(trial.run() for _ in range(RUNS))
        except Wrong as error:
            raise AssertionError(f"{one.entity} with seed {seed}: accepted, but {error}") from error

    print(f"{len(cases)} forged, {len(accepted)} of them accepted and true in {runs} runs", flush=True)
    assert len(accepted) < len(cases) // 2


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--programs", type=int, default=100)
    options = parser.parse_args()
    native.require_tools()
    print(f"GH-406 native shapes: seed {options.seed}", flush=True)

    with TemporaryDirectory() as directory:
        check(options.seed, options.programs, Path(directory))


if __name__ == "__main__":
    sys.exit(main())
