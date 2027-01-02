"""GH-277 executable acceptance: python3 -B -m tests.native_compiler_acceptance

One native image of the node compiler compiles every compiler descriptor. The
interface of tests/native_functions_acceptance.py (GH-274) still holds, with
these additions to experiments/native_functions.py:

Tags 8 and 9 are version and state IDs, stored like entity IDs and distinct from
them. Where an error names a kind, use the name the hosted machine gives it.

``image.limited`` maps every function to a third symbol with the signature of
``call``. It behaves like ``call`` but never compares the predicted size with
``capacity``. Every storage write in both entries first checks the end of
storage, and both share the code that writes. ``limited`` must fail at the write
that does not fit, never beforehand from the predicted size. That write returns
status 6 without writing outside storage; storage may then be partly written,
the root cell is not written and inputs are unchanged.

A prefix recursion, ``concat(prefix, f(..))`` with a proven step, runs as a loop.
One of more than DEEPEST calls returns 2. One that can reach another prefix
recursion is refused at translation, because waiting calls add up.

--unseen FILE uses the format of GH-274, except that ``extent`` may be omitted.
Then the predicted size must equal the bytes written.
"""
import argparse
import random
import runpy
import secrets
import signal
import struct
import sys
import time
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from shear import EntityID as ID, StateID, VersionID, bytecode
from shear.canonical import CanonicalNode
from shear.examples.compiler_source import (
    CHILD, COMPILE_NODE, LOWER_OP, NAMED_TAIL, SEQ_CODE, compiler_entities, first_compiler_state)
from shear.hosted_bootstrap.descriptors import SUPPORTED_KINDS, decode_chunk, describe
from shear.hosted_bootstrap.seed import derive
from shear.lang import CallDepthExceeded, Function, links
from tests import native_functions_acceptance as base
from tests import native_functions_harness as native
from tests.test_lang import make_state

NAMES = "compile_node", "lower_op", "upper", "evals", "child", "seq_code", "named_tail"
DEEPEST = bytecode.CALL_DEPTH_LIMIT - 64
LIMIT = 900  # seconds for one whole run
KINDS = sorted(SUPPORTED_KINDS | {"label"})


def plain(value):
    """Canonical tuples and identities as the values the harness encodes."""
    if isinstance(value, CanonicalNode):
        kinds = {"entity_id": ID, "version_id": VersionID, "state_id": StateID}
        if value[1] in kinds:
            return kinds[value[1]](value[2])
        if value[1] == "tuple":
            return tuple(map(plain, value[2]))
    return tuple(map(plain, value)) if type(value) is tuple else value


# -- cases ---------------------------------------------------------------------

def seed_descriptors(state):
    """``(node, descriptor, the chunk Python lowering gives)`` for each node of a compiler."""
    return [node_of(state, node.entity, node.owner) for node in derive(state).code_nodes]


def node_of(state, entity, owner=None):
    """``(node, descriptor, chunk)`` of one node. ``owner`` is its function, which only an error would name."""
    owner = owner or entity
    return entity, plain(describe(state, entity, owner).value), bytecode.lower_value(state.values[entity], entity, owner)


def operand(rng):
    pick = rng.randrange(12)
    if pick < 6:
        return ID(f"n/0.{rng.randrange(99)}")
    if pick < 9:
        return tuple(ID(f"m/{n}") for n in range(rng.randrange(4)))
    if pick == 9:
        return rng.choice(("name", "é", ""))
    return base.value(rng, 2) if pick == 10 else rng.choice((None, 7, VersionID("v"), StateID("s")))


def expression(rng, op):
    """An operation with a plausible, missing or surplus number of operands."""
    count = {"trial": 6, "activate": 3, "closure": 3, "let": 3, "if": 3, "slice": 3}.get(op, 2)
    count = rng.choice((count, count, count, 0, 1, 2, 3, rng.randrange(9), rng.randrange(40)))
    values = [operand(rng) for _ in range(count)]
    if op in ("activate", "trial"):  # groups are usually tuples of matching length
        size = rng.randrange(5)
        for index in range(count):
            if rng.random() < .9 and not (op == "trial" and index in (2, 3)):
                extra = rng.randrange(3) if (op == "trial" and index == 4) or rng.random() < .1 else 0
                values[index] = tuple(ID(f"g{index}/{n}") for n in range(size + extra))
    if op == "label" and count > 1 and rng.random() < .8:
        values[1] = expression(rng, rng.choice(KINDS))
    return (op, *values)


def operation_cases(rng, rounds):
    cases = []
    for op in (*KINDS, "nothing", "", "ADD", ID("add"), None, 1, ("add",)):
        for index in range(rounds):
            e = expression(rng, op)
            cases.append(("compile_node", ((e, ("s", ID("n"))),)))
            cases.append(("lower_op", (e, (1, 0, True, 0, None, 2, "1", 1)[index % 8])))
            cases.append(("named_tail", (e, index % 3)))
    deep = ("lit", 5)
    for _ in range(40):
        deep = "label", "name", deep
    for e in (deep, (), None, 3, "text", ID("e"), VersionID("e"), StateID("e"), ("label",),
              ("label", "n", None), b"x", ("lit", b"x"), ("lit", StateID("s"))):
        cases += [("lower_op", (e, 1)), ("compile_node", (e,)), ("compile_node", ((e,),)),
                  ("named_tail", (e, 0)), ("named_tail", (e, 1))]
    # One well-formed case for each kind and for each disagreement about lengths.
    n, some = ID("n/0"), (ID("a"), ID("b"))
    shapes = {"trial": (some, some, 0, None, some, some), "activate": (some, some, some),
              "closure": (("x",), (), n)}
    whole = [(op, *shapes.get(op, (n, n, n))) for op in KINDS]
    whole += [("catch", n), ("catch", n, "k"), ("seq",), ("tuple",), ("activate", some, some, ()),
              ("trial", some, some, 0, None, some, ())]
    cases += [("lower_op", (e, mode)) for e in whole for mode in (1, 0)]
    # A string is supported, but reading its length or an item is not (GH-274).
    return [marked(case) for case in cases]


def marked(case):
    """Mark the cases in which the hosted run indexes or measures a string."""
    name, args = case
    e = args[0]
    if name == "compile_node":
        if type(e) is str:
            return (*case, "unsupported")
        e = e[0] if type(e) is tuple and e else None
    while type(e) is tuple and len(e) > 2 and e[0] == "label" and name != "named_tail":
        e = e[2]
    if type(e) is str and not (name == "named_tail" and args[1] == 0):
        return (*case, "unsupported")
    return case


def groups_hold_strings(case):
    """Whether an operand that the compiler measures or walks is a string."""
    name, args, *_ = case
    e = args[0]
    if name == "compile_node":
        e = e[0] if type(e) is tuple and e else None
    while type(e) is tuple and len(e) > 2 and e[0] == "label":
        e = e[2]
    if name == "named_tail" or type(e) is not tuple or not e or e[0] not in ("activate", "trial"):
        return False
    return any(type(item) is str for item in e[1:])


def sequence_cases(rng, rounds):
    cases = []
    for e in ((), ("seq",), ("seq", ID("a")), ("seq", ID("a"), ID("b"), 3), None, 5, ID("e"), "ab"):
        for i in (0, 1, 2, 3, 4, -1, -2, True, "1", None):
            for mode in (1, 0, False, None):
                cases.append(("seq_code", (e, i, mode), *(("unsupported",) if type(e) is str else ())))
    for _ in range(rounds):
        e = base.values(rng, rng.choice((1, 2, 5, rng.randrange(1, 300))))
        i = rng.choice((0, 1, len(e) - 1, len(e), rng.randrange(len(e)), -1, base.WIDE - 1, -base.WIDE))
        cases.append(("seq_code", (e, i, rng.choice((1, 1, None, 0)))))
    return cases


def large_cases(rng):
    many = tuple(ID(f"n/{n}") for n in range(10_000))
    return [("seq_code", (many, 0, 1)), ("lower_op", (("seq", *many), 1)),
            ("compile_node", ((("tuple", *many), None),)),
            ("lower_op", (("trial", many, 1, 2, 3, many[:77], many), 1))]


# -- one case with a measured size ---------------------------------------------

def held(image, root, start, end):
    """Bytes of the distinct tuples in storage that the result reaches."""
    seen, todo = {}, [root]
    while todo:
        tag, at = struct.unpack("<QQ", todo.pop())
        if tag == native.TUPLE and start <= at < end and at not in seen:
            count = native.ctypes.c_uint64.from_address(at).value
            seen[at] = 8 + 16 * count
            cells = native.ctypes.string_at(at + 8, 16 * count)
            todo += [cells[i:i + 16] for i in range(0, len(cells), 16)]
    return sum(seen.values())


def check(image, name, args, expected, twice=False, limits=False):
    """The GH-274 case check with the size taken from the image, then bounded."""
    inputs = native.place(args)
    cells, (size, call) = inputs[-1].start, image.symbols[ID(name)]
    error, root, count = (image.out.start + n for n in (
        0, native.ERROR_BYTES, native.ERROR_BYTES + 16))
    status, out = image.call(size, cells, count, error)
    extent = struct.unpack("<Q", out[native.ERROR_BYTES + 16:])[0] if status == native.OK else 0
    assert extent < 1 << 30, f"implausible size {extent}"
    image.check(name, args, expected, extent)
    if expected[0] != "ok":
        return
    store = native.Region(extent)
    status, out = image.call(call, cells, store.start, extent, root, error)
    assert status == native.OK
    used = held(image, out[native.ERROR_BYTES:native.ERROR_BYTES + 16], store.start, store.end)
    if twice:
        assert extent <= 2 * used, f"size {extent} for a result of {used} bytes"
    if limits:
        for room in range(0, extent, 8):
            limited(image, name, args, room, room, room == extent - 8 and name == "compile_node")
        limited(image, name, args, extent, extent)
        # A retry in the same, partly written storage succeeds.
        status, _ = image.call(image.limited[ID(name)], cells, store.start, max(extent - 8, 0),
                               root, error)
        assert status == (native.LIMIT if extent else native.OK), f"status {status}"
        status, out = image.call(call, cells, store.start, extent, root, error)
        assert status == native.OK, f"retry gave status {status}"
        regions = [*((r.start, r.end) for r in inputs), (store.start, store.end), *image.image]
        value = image.decode(out[native.ERROR_BYTES:native.ERROR_BYTES + 16], regions)
        assert native.exact(value) == expected[1], "retry gave a different result"
    for region in (*inputs, store):
        region.release()


def limited(image, name, args, room, claimed, partly=False):
    """Run the limited entry with ``room`` bytes before a protected page.

    ``partly`` requires a write before the refusal: every compile_node result has
    at least two tuples, so an entry that compares sizes first is caught.
    """
    inputs = native.place(args)
    before = [region.bytes() for region in inputs]
    store = native.Region(room)
    store.fill(native.FILLS[0])
    slack = store.bytes()[:store.length - room]
    status, out = image.call(image.limited[ID(name)], inputs[-1].start, store.start, claimed,
                             image.out.start + native.ERROR_BYTES, image.out.start)
    assert store.bytes()[:store.length - room] == slack, "wrote before storage"
    assert [region.bytes() for region in inputs] == before, "input changed"
    size, = struct.unpack("<Q", image.call(
        image.symbols[ID(name)][0], inputs[-1].start,
        image.out.start + native.ERROR_BYTES + 16, image.out.start)[1][native.ERROR_BYTES + 16:])
    wanted = native.OK if claimed >= size else native.LIMIT
    assert status == wanted, f"{claimed} of {size} bytes: status {status}, expected {wanted}"
    if wanted == native.LIMIT:
        root = out[native.ERROR_BYTES:native.ERROR_BYTES + 16]
        assert root == bytes([native.FILLS[0]]) * 16, "status 6 wrote the root cell"
        written = store.bytes().count(native.FILLS[0]) < store.length
        assert written or not partly, "status 6 came before any write"
    for region in (*inputs, store):
        region.release()


def compare(program, built, cases, **options):
    rows, checks = [], []
    for name, args, *override in cases:
        if override or not all(map(native.supported, args)):
            expected, opened = ("unsupported",), set()
        else:
            expected, opened = program.hosted(name, args)
        rows.append((expected, opened))
        checks.append(partial(check, name=name, args=args, expected=expected, **options))
    messages = native.run(built, program, checks)
    bad = [f"{case[0]}{case[1]!r:.200}: {message}" for case, message in
           zip(cases, messages, strict=True) if message]
    assert not bad, f"{len(bad)} of {len(cases)} cases differ\n    " + "\n    ".join(bad[:6])
    tally = {}
    for expected, _ in rows:
        tally[expected[0]] = tally.get(expected[0], 0) + 1
    return set().union(*(opened for _, opened in rows)), tally


def deepest(built):
    """Bytes of LLVM's reported frames and return addresses on the deepest path."""
    def depth(name):
        return built.frames.get(name, 0) + 8 + max(map(depth, built.calls.get(name, ())), default=0)
    return max(map(depth, built.frames))


# -- criteria ------------------------------------------------------------------

class Acceptance(base.Acceptance):
    def build(self, program):
        built = super().build(program)
        assert set(built.limited) == set(built.symbols), "limited must name every function"
        total = deepest(built)
        assert total <= native.STACK, f"frames on the deepest path take {total} bytes"
        return built

    def descriptors(self, program, built, rows):
        assert len(rows) == 948, f"{len(rows)} seed descriptors"
        started, cases = time.monotonic(), []
        for node, value, chunk in rows:
            cases.append(("compile_node", (value,)))
            assert decode_chunk(native.machine.run(
                program.runtime, COMPILE_NODE, value,
                resolver=lambda _state, at, owner: program.functions[owner][2][at])) == chunk, node
        hosted = time.monotonic() - started
        nodes, tally = compare(program, built, cases, twice=True)
        assert tally == {"ok": 948}, tally
        return nodes, f"{tally}, {hosted:.1f}s hosted, {self.timed(program, built, cases)}"

    @staticmethod
    def timed(program, built, cases):
        """Native time for all cases in one storage area, reported in the message."""
        def measure(image):
            placed = [native.place(args)[-1].start for _, args in cases]
            store, call = native.Region(1 << 20), image.symbols[COMPILE_NODE][1]
            entry = getattr(image.library, call)
            entry.argtypes = [native.ctypes.c_void_p] * 2 + [native.ctypes.c_uint64] + [
                native.ctypes.c_void_p] * 2
            root, error = image.out.start + native.ERROR_BYTES, image.out.start
            started = time.perf_counter()
            for args in placed:
                assert entry(args, store.start, 1 << 20, root, error) == native.OK
            raise RuntimeError(f"{(time.perf_counter() - started) * 1000:.2f}ms native")
        message, = native.run(built, program, [measure])
        assert message.startswith("RuntimeError: "), message
        return message.removeprefix("RuntimeError: ")

    def recursion_limit(self, program, built):
        """The hosted run is quadratic here, so its result is computed instead."""
        def outcome(count):
            chunk = tuple(row for _ in range(count - 1) for row in (("EVAL", node), ("POP",)))
            return "ok", native.exact((*chunk, ("GOTO", node)))
        node, name = ID("n"), "seq_code"
        assert program.hosted(name, ((node,) * 50, 0, 1))[0] == outcome(50), "wrong formula"
        # Each operand takes one waiting call, and the last one also calls child.
        for limit, wanted in ((51, True), (50, False)):
            try:
                native.machine.run(program.runtime, SEQ_CODE, (node,) * 50, 0, 1,
                                   resolver=lambda _state, at, owner: program.functions[owner][2][at],
                                   call_depth_limit=limit)
                fits = True
            except CallDepthExceeded:
                fits = False
            assert fits == wanted, f"hosted depth {limit} gave {fits}"
        whole, over = (node,) * DEEPEST, (node,) * (DEEPEST + 1)
        messages = native.run(built, program, [
            partial(check, name=name, args=(whole, 0, 1), expected=outcome(DEEPEST)),
            partial(check, name=name, args=(over, 1, 1), expected=outcome(DEEPEST)),
            *(partial(check, name=name, args=args, expected=("unsupported",))
              for args in ((over, 0, 1), (over * 2, 0, 1)))], seconds=120)
        assert not any(messages), messages
        return f"{DEEPEST} calls run, one more is unsupported"

    def limits(self, program, built, rows, rng):
        cases = [("compile_node", (value,)) for _, value, _ in rng.sample(rows, 40)]
        cases += [("evals", (base.values(rng, n), 0, base.values(rng, 3), 1)) for n in range(6)]
        cases += [("seq_code", (base.values(rng, n), 0, 1)) for n in range(1, 7)]
        cases += [("lower_op", (("trial", (1, 2), 0, 0, 0, (ID("a"),) * n, (3, 4)), 1)) for n in range(4)]
        tally = compare(program, built, cases, limits=True)[1]
        # The check itself must notice an entry that trusts a wrong capacity.
        name, args = cases[42]
        message, = native.run(built, program, [
            lambda image: limited(image, name, args, 8, 1 << 20)])
        assert message and "crash" in message, f"writes past storage went unnoticed: {message}"
        return tally

    def changed_compiler(self, original, built, rng):
        source = compiler_entities()
        i = ("arg", "i")
        read = ("tuple", ("lit", "READ"), ("item", ("arg", "e"), ("lit", 1)))
        edits = [(LOWER_OP, ("lit", "EQ"), ("lit", "SAME")),
                 (LOWER_OP, read, ("tuple", read[2], read[1])),
                 (SEQ_CODE, ("add", i, ("lit", 1)), ("add", i, ("lit", 2)))]
        for owner, old, new in edits:
            function = source[owner]
            body = base.swap(function.body, old, new)
            assert body != function.body
            program = native.Program(make_state(source | {owner: Function(function.params, body)}), NAMES)
            fresh = self.build(program)
            assert self.stale(built.library, program) == native.STALE, "old image accepted"
            assert self.stale(fresh.library, original) == native.STALE, "new image accepted"
            cases = [case for case in operation_cases(rng, 8) if not groups_hold_strings(case)]
            compare(program, fresh, [*cases, *sequence_cases(rng, 40)])
        return f"{len(edits)} edits"

    def refusals(self):
        """Loops without a proven step. Each has a control that differs only there."""
        e, i, k = ("arg", "e"), ("arg", "i"), ("arg", "k")
        item, end = ("item", e, i), ("eq", i, ("sub", ("len", e), ("lit", 1)))
        first = ("item", e, ("lit", 0))

        def program(**functions):
            entities = {}
            for name, (params, body) in functions.items():
                entities |= {ID(name): Function(params, body),
                             ID(f"{name}.links"): links(ID(name), **{n: ID(n) for n in functions})}
            return entities, tuple(functions)

        def prefix(row, step, base=("tuple", item), name="f"):
            return ("e", "i"), ("if", end, base, (
                "concat", ("tuple", row), ("call", name, e, ("add", i, ("lit", step)))))

        def descent(value, other):
            return ("e", "i"), ("if", ("eq", e, ("lit", None)), i, ("call", "f", value, other))

        # Every call replaces a parameter by its own item, but the state repeats.
        a, b = ("arg", "a"), ("arg", "b")
        cycle = ("a", "b", "k"), ("if", ("eq", k, ("lit", 0)),
            ("call", "f", ("item", a, ("lit", 0)), a, ("lit", 1)),
            ("call", "f", b, ("item", b, ("lit", 0)), ("lit", 0)))
        # Waiting calls of both recursions add up in the hosted machine.
        called = ("call", "g", e, ("lit", 0))
        relay = ("e",), ("call", "g", e, ("lit", 0))
        inner = prefix(item, 1, name="g")
        nest = {f"n{n}": (("x",), ("tuple", ("call", f"n{n + 1}", ("arg", "x")))) for n in range(64)}
        for label, functions in (("prefix", {"f": prefix(item, 1)}), ("descent", {"f": descent(first, i)})):
            built = self.build(native.Program(make_state((made := program(**functions))[0]), made[1]))
            cases = [("f", (tuple(range(n)), 0)) for n in range(1, 9)] if label == "prefix" else [
                ("f", (value, 7)) for value in (None, (None,), ((None, 1),), (), 3, ((),))]
            compare(native.Program(make_state(made[0]), made[1]), built, cases)
        notes = []
        for functions in (
                {"f": prefix(item, 0)}, {"f": prefix(item, -1)}, {"f": prefix(i, 1)}, {"f": prefix(first, 1)},
                {"f": descent(e, i)}, {"f": descent(e, first)}, {"f": descent(("tuple", e), i)}, {"f": cycle},
                {"f": prefix(item, 1, called), "g": inner}, {"f": prefix(called, 1), "g": inner},
                {"f": prefix(("call", "h", e), 1), "h": relay, "g": inner},
                {**nest, "n64": (("x",), ("arg", "x"))}):
            notes.append(self.refused(*program(**functions)))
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
                cases = entry["cases"]
                cases = cases(random.Random(f"{seed}:{number}")) if callable(cases) else cases
                assert cases, "no cases"
                tally = compare(program, built, cases, limits=entry.get("limits", False))[1]
                if "extent" in entry:
                    base.compare(program, built, cases, entry["extent"])
                compared.extend(tally.keys() - {"unsupported"})
                return tally
            self.step(f"11 unseen program {number} {entry['functions']}", one)

        def both():
            assert compared, "no passing case was compared with a hosted result"
            assert refused, "no expected refusal was checked"
        self.step("11 has a comparison and a refusal", both)

    def standard(self, program, built, rows, seed):
        opened = set()

        def rng(part):
            return random.Random(f"{seed}:{part}")

        def all_descriptors():
            nodes, note = self.descriptors(program, built, rows)
            opened.update(nodes)
            return note

        def group(cases):
            nodes, tally = compare(program, built, cases, twice=True)
            opened.update(nodes)
            return tally

        def branches():
            missing = {node.value for *_, chunks in program.functions.values()
                       for node in chunks} - {node.value for node in opened}
            assert not missing, f"never run by a matching native case: {sorted(missing)}"
            return f"{len(opened)} nodes"

        self.step("2,5 every compiler descriptor", all_descriptors)
        self.step("3,5 every operation", lambda: group(
            [c for c in operation_cases(rng("operations"), 24) if not groups_hold_strings(c)]))
        self.step("4,5 seq_code", lambda: group(sequence_cases(rng("sequence"), 200)))
        self.step("3,5 evals, child and upper", lambda: group(
            [*base.upper_cases(), *base.child_cases(rng("child")), *base.evals_cases(rng("evals"), 60)]))
        self.step("4,5 10,000 operands", lambda: group(large_cases(rng("large"))))
        self.step("4 recursion limit", lambda: self.recursion_limit(program, built))
        self.step("3 every node ran", branches)
        self.step("6 checked writes", lambda: self.limits(program, built, rows, rng("limits")))
        self.step("8 changed compiler", lambda: self.changed_compiler(program, built, rng("changed")))
        self.step("9 refusals", self.refusals)


def main():
    parser = argparse.ArgumentParser(description="GH-277 native node compiler acceptance")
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
    print(f"translator {options.module} sha256 {translator.hash}", flush=True)
    if options.unseen and options.translator != translator.hash:
        raise SystemExit("FAIL: --unseen needs --translator with the frozen SHA-256 above")
    try:
        native.require_tools()
    except native.Inconclusive as error:
        print(f"INCONCLUSIVE: {error}")
        raise SystemExit(2) from error
    with TemporaryDirectory() as directory:
        run, built = Acceptance(translator, Path(directory), options.report), []
        if not options.unseen:
            state = first_compiler_state()
            program = native.Program(state, NAMES)
            run.step("1,7 fixed image, imports, frames, call graph",
                     lambda: built.append(run.build(program)))
            if built:
                print(f"image sha256 {built[0].hash}, deepest path {deepest(built[0])} bytes")
        # The seed is drawn only after the image exists.
        seed = secrets.randbits(32) if options.seed is None else options.seed
        print(f"seed {seed}")
        if options.unseen:
            run.unseen(options.unseen, seed)
        elif built:
            before = built[0].library.read_bytes()
            run.standard(program, built[0], seed_descriptors(state), seed)
            run.step("1 image unchanged", lambda: run.same(before, built[0]))
        run.step("translator still frozen", lambda: translator.identify() and None)
    if run.failed:
        raise SystemExit(f"GH-277 native node compiler: FAILED {run.failed}")
    print("GH-277 native node compiler: " + ("unseen functions" if options.unseen else
                                             "criteria 1 to 9") + " passed")


if __name__ == "__main__":
    sys.exit(main())
