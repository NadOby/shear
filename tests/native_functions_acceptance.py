"""GH-274 executable acceptance: python3 -B -m tests.native_functions_acceptance

Interface of experiments/native_functions.py, written by the implementer.

``translate(functions) -> image`` takes one argument and runs in a fresh process.
``functions`` maps each function's EntityID to ``(params, body, chunks)``: parameter
names, the root node and ``{node: admitted chunk}``. Entity and parameter names are
opaque. A CALL target absent from ``functions`` is an untranslated callee.
``image.ir`` is LLVM IR text; the harness compiles it with pinned flags.
``image.symbols`` maps every function to ``(size symbol, call symbol)``; symbols are
distinct and match ``native_[A-Za-z0-9_]+``.
``Refused`` is an exception with ``function`` and ``node``: the untranslatable
instruction, or the instruction whose growth cannot be sized. Import helper modules at
the top level: every file outside the standard library and committed shear/ is frozen.
The translator must not read any other file, the environment, or start a process;
`check` may read only `library`.

``check(library, functions) -> int`` compares the digest embedded in the compiled
library (a path) with ``functions`` and returns 0 or 5 (stale) before any call.
The image embeds these 32 raw bytes once: sha256 over
``canonical_serialize(canonicalize(x))``, where x is the tuple of
``(function, params, body, ((node, chunk), ...))``, functions and nodes sorted.

    typedef struct { uint64_t tag, payload; } cell;
    uint32_t size(const cell *args, uint64_t *bytes, error *err);
    uint32_t call(const cell *args, void *storage, uint64_t capacity, cell *root, error *err);
    typedef struct { cell origin, kind, function, node; uint64_t count;
                     struct { cell name, value; } detail[4]; } error;

Tags: 1 None (payload 0), 2 bool (0 or 1), 3 int64, 4 string, 5 entity ID, 6 tuple,
7 any value outside the supported domain. Strings and entity IDs point to a u64 byte
length and bytes, tuples to a u64 count and cells, all aligned to 8. A tuple holding an
unsupported value anywhere is itself tag 7, so no deep scan is needed. A tag 7 argument
returns 2 before every other outcome, even a language error or an unread argument. A
string is supported, but reading its length or an item returns 2.

Status: 0 success, 1 language error, 2 unsupported, 3 untranslated callee, 4 capacity,
5 stale. ``size`` returns every outcome known before growth and otherwise the exact
bytes; where an untranslated callee will be reached it may return 3 or those bytes.
``call`` returns 1, 2 or 3 in preference to 4. Status 1 fills ``err`` with the hosted
error, detail in hosted order, function and node as entity ID cells. Status 3 fills
``function`` and ``node`` with the exact CALL site. Only status 0 writes the root cell.
Size arithmetic that overflows is unsupported. ``args`` and all inputs are read-only.
All nested native frames together must fit a 16 KiB stack. A translate or check
request may take 120 s, one native case 20 s and a whole run 600 s.
Each frame is static and at most 4096 bytes. The object has no writable data and no
.data section; .data.rel.ro is allowed.

--unseen FILE compares functions supplied later. FILE defines PROGRAMS, a list of dicts:
``entities`` (input-format program), ``functions`` (names to translate) and either
``refused`` (the EntityID value of the node the refusal must name) or ``cases`` (a
list, or a callable taking a random.Random) of ``(function, args)``, optionally with a
third item "unsupported", and ``extent(function, args) -> bytes``.
It needs at least one hosted comparison and one refusal.
"""
import argparse
import random
import runpy
import secrets
import shutil
import signal
import sys
import time
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from shear import EntityID as ID
from shear.examples.compiler_source import CHILD, EVALS, LOWER, UPPER, compiler_entities
from shear.hosted_bootstrap.seed import compiler_source_state
from shear.lang import Function
from tests import native_functions_harness as native
from tests.test_lang import make_state

NAMES = "upper", "evals", "child"
WIDE = 2**63
LIMIT = 600  # seconds for one whole run
STEP, ADD = ("lit", 1), ("lit", "add")


def swap(tree, old, new):
    if tree == old and type(tree) is tuple:
        return new
    return tuple(swap(item, old, new) for item in tree) if type(tree) is tuple else tree


def variant(owner=None, old=None, new=None):
    """The three functions with one admitted fragment changed; ``lower`` is a stub."""
    source = compiler_entities()
    kept = {entity: source[entity] for name in (UPPER, EVALS, CHILD)
            for entity in (name, ID(f"{name.value}.links"))}
    kept[LOWER] = Function(("e",), ("lit", None))
    if owner:
        function = kept[owner]
        body = swap(function.body, old, new)
        assert body != function.body
        kept[owner] = Function(function.params, body)
    return native.Program(make_state(kept), NAMES)


def extent(step, name, args):
    if name != "evals" or type(args[0]) is not tuple or type(args[2]) is not tuple:
        return 0
    e, i, acc, _ = args
    k = max(0, -((i - len(e)) // step))
    return 8 + 16 * (len(acc) + k) + 40 * k if k else 0


# -- cases ---------------------------------------------------------------------

def value(rng, depth=3):
    pick = rng.randrange(8 if depth else 6)
    if pick < 6:
        return (None, rng.random() < .5, rng.choice((0, 1, -1, WIDE - 1, -WIDE, rng.getrandbits(40))),
                rng.choice(("", "add", "é漢🙂", "\ud800", "a\0b", "x" * rng.randrange(40))),
                ID(rng.choice(("add", "n/0.1", "é"))), ())[pick]
    return tuple(value(rng, depth - 1) for _ in range(rng.randrange(5)))


def values(rng, count):
    return tuple(value(rng) for _ in range(count))


def upper_cases():
    words = ["add", "sub", "mul", "lt", "", "ad", "addx", "Add", "ADD", " sub", "mul ", "l", "ltt",
             "add\0", "\0add", "ädd", "漢字", "\ud800", "sum", "x" * 5000]
    others = [ID("add"), ID("lt"), None, True, False, 0, 3, (), ("add",), (ID("add"), 1)]
    return [("upper", (item,)) for item in (*words, *others, b"add", ["add"], WIDE, ("add", WIDE))]


def child_cases(rng):
    return [("child", (item, mode)) for item in values(rng, 8)
            for mode in (1, 0, False, True, None, "0", ID("0"), (0,), -1, 2**32, -WIDE)] + [
        ("child", (b"x", 1)), ("child", ((1, [2]), 1)), ("child", (1, WIDE)), ("child", (b"x", 0))]


def evals_cases(rng, rounds):
    cases = []

    def add(e, i, acc, mode):
        # A string has a hosted length and items; the plan refuses it once it is read.
        refused = ("unsupported",) if type(e) is str and type(i) is int else ()
        cases.append(("evals", (e, i, acc, mode), *refused))

    for e in ((), (1, "two"), None, 5, True, ID("e"), "ab", ""):
        for i in (0, 1, 2, -1, True, "1", None, ()):
            for acc in ((), (7, ("EVAL", 1)), "acc", None):
                for mode in (1, False, 0, None):
                    add(e, i, acc, mode)
    for _ in range(rounds):
        count = rng.choice((0, 1, 2, 3, 7, rng.randrange(60), rng.randrange(400)))
        index = rng.choice((0, 0, rng.randrange(count + 1), count, count - 1, count + 5, WIDE - 1,
                            -1, -WIDE))
        acc = rng.choice((values(rng, rng.randrange(9)), values(rng, rng.randrange(90)), value(rng)))
        mode = rng.choice((1, 1, False, 0, value(rng, 1)))
        # Hosted EQ itself cannot compare a tuple holding a lone surrogate.
        add(values(rng, count), index, acc, 1 if "\\ud800" in repr(mode) else mode)
    shared = values(rng, 9)
    add(shared, 2, shared, 1)
    e, acc = (1, 2, 3), (4,)
    for other in (b"xy", [1], {"a": 1}, (1, WIDE), ((b"",),), WIDE):
        cases += [("evals", (other, 0, acc, 1)), ("evals", (e, 0, other, 1)),
                  ("evals", (e, 3, other, 1)), ("evals", (e, 0, acc, other)),
                  # Unsupported wins over an unread argument and over language errors.
                  ("evals", (e, 3, acc, other)), ("evals", (e, -1, acc, other)),
                  ("evals", (other, True, None, 0)), ("evals", (None, "x", other, 0))]
    return cases + [("evals", (e, wide, acc, 1)) for wide in (WIDE, -WIDE - 1, 2**64)]


def large_cases(rng):
    many = values(rng, 10_000)
    return [("evals", (many, 0, (), 1)), ("evals", (many, 4321, many[::-1], False)),
            ("evals", ((), 0, many, 1))]


# -- comparison ----------------------------------------------------------------

def outcomes(program, built, cases, rule):
    """``(case, expected, opened nodes, message or None)`` for each case."""
    rows, checks = [], []
    for name, args, *override in cases:
        if override or not all(map(native.supported, args)):
            expected, opened = ("unsupported",), set()
        else:
            expected, opened = program.hosted(name, args)
        room = rule(name, args) if expected[0] in ("ok", "untranslated") else 0
        rows.append(((name, args), expected, opened))
        checks.append(lambda image, a=(name, args, expected, room): image.check(*a))
    return [(*row, message) for row, message in
            zip(rows, native.run(built, program, checks), strict=True)]


def compare(program, built, cases, rule):
    rows = outcomes(program, built, cases, rule)
    bad = [f"{name}{args!r:.160}: {message}" for (name, args), _, _, message in rows if message]
    assert not bad, f"{len(bad)} of {len(rows)} cases differ\n    " + "\n    ".join(bad[:6])
    tally = {}
    for _, expected, *_ in rows:
        tally[expected[0]] = tally.get(expected[0], 0) + 1
    return set().union(*(row[2] for row in rows)), tally


class Acceptance:
    def __init__(self, translator, root, report):
        self.translator, self.root, self.report = translator, root, report
        self.failed, self.builds = [], 0

    def step(self, label, action):
        started = time.monotonic()
        try:
            note = action()
            print(f"PASS {label} ({time.monotonic() - started:.1f}s)" + (
                f": {note}" if self.report and note else ""), flush=True)
        except AssertionError as error:
            self.failed.append(label)
            print(f"FAIL {label}: {error}", flush=True)
        except native.Refused as error:
            self.failed.append(label)
            print(f"FAIL {label}: refused {error.function.value} at {error.node.value}: {error}",
                  flush=True)

    def build(self, program):
        self.builds += 1
        built = native.translate(self.translator, program, self.root / f"image{self.builds}")
        assert not built.problems, "; ".join(built.problems)
        assert built.library.read_bytes().count(program.digest()) == 1, "digest is not embedded once"
        assert self.stale(built.library, program) == native.OK, "loader refused a current image"
        return built

    def stale(self, library, program):
        return self.translator.request("check", program.opaque, library)[0]

    def same(self, before, built):
        assert built.library.read_bytes() == before, "the image file changed during the run"

    def refused(self, entities, functions, node=None):
        program = native.Program(make_state(entities), functions)
        try:
            native.translate(self.translator, program, self.root / "refused")
        except native.Refused as error:
            assert error.function in program.functions, "refusal names no supplied function"
            assert error.node in program.functions[error.function][2], "refusal names no node"
            assert node in (None, error.node.value), f"refused at {error.node.value}, not {node}"
            return f"{error.node.value}: {error}"
        raise AssertionError("translation was not refused")

    # Criterion 6. The hosted run and the size rule both follow the changed chunk.
    def changed(self, original, built, rng):
        restored = variant()
        assert restored.functions == original.functions, "stub program changed the admitted chunks"
        edits = [(UPPER, ADD, ("lit", "plus"), 1), (UPPER, ("lit", "ADD"), ("lit", "Añadir"), 1),
                 (EVALS, ("lit", "EVAL"), ("lit", 9), 1), (CHILD, ("lit", 0), ("lit", 1), 1),
                 (EVALS, STEP, ("lit", 2), 2), (EVALS, STEP, ("lit", 7), 7)]
        for owner, old, new, step in edits:
            program = variant(owner, old, new)
            fresh = self.build(program)
            assert fresh.hash != built.hash, f"{new}: image did not change"
            assert self.stale(built.library, program) == native.STALE, f"{new}: old image accepted"
            assert self.stale(fresh.library, original) == native.STALE, f"{new}: new image accepted"
            cases = [*upper_cases(), ("upper", ("plus",)), *child_cases(rng), *evals_cases(rng, 40)]
            compare(program, fresh, cases, partial(extent, step))
        again = self.build(restored)
        assert again.hash == built.hash, "restoring the chunks did not restore the hash"
        compare(restored, again, [*upper_cases(), *evals_cases(rng, 40)], partial(extent, 1))
        # The loader must read the image itself: damage only the embedded digest.
        digest, damaged = original.digest(), self.root / "damaged.so"
        shutil.copy(built.library, damaged)
        damaged.write_bytes(damaged.read_bytes().replace(digest, digest[::-1]))
        assert self.stale(damaged, original) == native.STALE, "damaged digest accepted"
        return f"{len(edits)} edits"

    # Criterion 9. Each fault wraps the image under test, so the detection itself is checked.
    def faults(self, program, built, rng):
        cases = [("evals", ((1, "x", None), 0, (4, 5), 1)), ("evals", ((1,), 0, values(rng, 10_000), 1))]
        notes = []
        for number, label, audit, runtime in (
                (1, "extra cell", None, "wrote outside extent"),
                (2, "hidden stack copy", "dynamic", "crash"),
                (3, "modified input", None, "input changed"),
                (4, "wrong size", None, "predicted"),
                (5, "recursive frame", "call cycle", None)):
            planted = native.build(built.ir, built.symbols, self.root / f"fault{number}",
                                   (number, ID("evals")))
            assert bool(planted.problems) == bool(audit) and all(
                audit in p for p in planted.problems), f"{label}: audit said {planted.problems}"
            messages = [m for *_, m in outcomes(program, planted, cases, partial(extent, 1)) if m]
            assert bool(messages) == bool(runtime) and all(
                runtime in m for m in messages), f"{label}: runs said {messages}"
            notes.append(label)
        return ", ".join(notes)

    # Criterion 10 and the refused rows of the storage table.
    def unknown(self):
        source = compiler_entities()
        e, i, acc, mode = (("arg", name) for name in ("e", "i", "acc", "mode"))
        links = source[ID("evals.links")]
        body = source[EVALS].body
        growth = body[2][4]
        assert growth[0] == "concat"
        notes = []
        for old, new in ((growth, ("concat", acc, acc)), (STEP, ("lit", 0)), (STEP, ("lit", -1)),
                         (STEP, i), (STEP, ("len", e))):
            entities = {EVALS: Function(("e", "i", "acc", "mode"), swap(body, old, new)),
                        ID("evals.links"): links, CHILD: source[CHILD],
                        ID("child.links"): source[ID("child.links")],
                        LOWER: Function(("e",), ("lit", None))}
            notes.append(self.refused(entities, ("evals", "child")))
        notes.append(self.refused(
            {ID("dynamic"): Function(("f", "x"), ("apply", ("arg", "f"), ("arg", "x")))},
            ("dynamic",), "dynamic/0.0"))
        return "; ".join(notes)

    def unseen(self, path, seed):
        compared, refused = [], []

        for number, entry in enumerate(runpy.run_path(str(path))["PROGRAMS"]):
            def one(entry=entry, number=number):
                entities, functions = entry["entities"], entry["functions"]
                if entry.get("refused"):
                    refused.append(self.refused(entities, functions, entry["refused"]))
                    return refused[-1]
                program = native.Program(make_state(entities), functions)
                built = self.build(program)
                cases = entry["cases"](random.Random(f"{seed}:{number}")) if callable(entry["cases"]) else entry["cases"]
                assert cases, "no cases"
                tally = compare(program, built, cases, entry["extent"])[1]
                compared.extend(tally.keys() - {"unsupported"})
                return tally
            self.step(f"11 unseen program {number} {entry['functions']}", one)

        def both():
            assert compared, "no passing case was compared with a hosted result"
            assert refused, "no expected refusal was checked"
        self.step("11 has a comparison and a refusal", both)

    def standard(self, program, built, seed):
        rule, opened = partial(extent, 1), set()

        def rng(part):  # replay does not depend on what ran before
            return random.Random(f"{seed}:{part}")

        def group(cases):
            nodes, tally = compare(program, built, cases, rule)
            opened.update(nodes)
            return tally

        def branches():
            missing = {node.value for *_, chunks in program.functions.values()
                       for node in chunks} - {node.value for node in opened}
            assert not missing, f"never run by a matching native case: {sorted(missing)}"
            return f"{len(opened)} nodes"

        def overflow():
            counts = 2**59, 2**60, WIDE - 1, WIDE, 2**64 - 1
            messages = native.run(built, program, [
                partial(native.forged_count, name="evals", count=count) for count in counts])
            assert not any(messages), messages

        self.step("2,3,7 upper", lambda: group(upper_cases()))
        self.step("2,7 child", lambda: group(child_cases(rng("child"))))
        self.step("2,4,7 evals", lambda: group(evals_cases(rng("evals"), 500)))
        self.step("4,7,8 10,000 operands", lambda: group(large_cases(rng("large"))))
        self.step("7 checked size arithmetic", overflow)
        self.step("5 both sides of every branch", branches)
        self.step("6 changed code", lambda: self.changed(program, built, rng("changed")))
        self.step("9 planted faults", lambda: self.faults(program, built, rng("faults")))
        self.step("10 unknown size", self.unknown)


def main():
    parser = argparse.ArgumentParser(description="GH-274 native function acceptance")
    parser.add_argument("--seed", type=int, help="replay the cases of an earlier run")
    parser.add_argument("--report", action="store_true", help="print evidence for each criterion")
    parser.add_argument("--unseen", type=Path, help="run only criterion 11 on this file")
    parser.add_argument("--translator", help="required SHA-256 of the frozen translator")
    parser.add_argument("--module", default="experiments.native_functions", help=argparse.SUPPRESS)
    options = parser.parse_args()

    def expired(*_):
        raise SystemExit(f"FAIL: the run exceeded its overall limit of {LIMIT} seconds")
    signal.signal(signal.SIGALRM, expired)
    signal.alarm(LIMIT)
    translator = native.Translator(options.module)
    print("frozen files", *(f"{digest} {name}" for name, digest in sorted(translator.files.items())),
          sep="\n  ")
    print(f"translator {options.module} sha256 {translator.hash}", flush=True)
    if options.unseen and options.translator != translator.hash:
        raise SystemExit("FAIL: --unseen needs --translator with the frozen SHA-256 above")
    try:
        native.require_tools()
    except native.Inconclusive as error:
        print(f"INCONCLUSIVE: {error}")
        raise SystemExit(2) from error
    with TemporaryDirectory() as directory:
        run = Acceptance(translator, Path(directory), options.report)
        built = []
        if not options.unseen:
            program = native.Program(compiler_source_state(), NAMES)
            run.step("1,8 fixed image, imports, frames, call graph",
                     lambda: built.append(run.build(program)))
            if built:
                print(f"image sha256 {built[0].hash}")
                if options.report:
                    print(f"LLVM {native.LLVM}", *(" ".join(c) for c in native.FLAGS), sep="\n  ")
                    print(f"static frames {built[0].frames}, stack {native.STACK} bytes")
        # The seed is drawn only after the image exists.
        seed = secrets.randbits(32) if options.seed is None else options.seed
        print(f"seed {seed}")
        if options.unseen:
            run.unseen(options.unseen, seed)
        elif built:
            before = built[0].library.read_bytes()
            run.standard(program, built[0], seed)
            run.step("1 image unchanged", lambda: run.same(before, built[0]))
        run.step("translator still frozen", lambda: translator.identify() and None)
    if run.failed:
        raise SystemExit(f"GH-274 native functions: FAILED {run.failed}")
    print("GH-274 native functions: " + ("unseen functions" if options.unseen else
                                         "criteria 1 to 10") + " passed")


if __name__ == "__main__":
    sys.exit(main())
