"""Random programs, hosted machine against native code: python3 -B -m tests.native_functions_fuzz

    [SEED] [PROGRAMS] [--program N] [--jobs N] [--shapes fixed,loop] [--module NAME]

A program is a ``main`` function and the helpers it calls. ``--program N`` replays
program N of a seed alone. Programs that the translator refuses are counted and
skipped; the others are compared through tests/native_functions_harness.py, many to
an image. Their chunks come from Python lowering, which is faster than hosted
compilation and gives the same chunks (GH-277 criterion 2).

The hosted machine is the oracle. ``Evaluator`` runs the input expressions
independently: it knows when native code must answer "unsupported", checks the hosted
answer and records which shapes a case reached. The run fails on a mismatch, which is
reduced and printed as SHEAR text, or if no matching case reached a selected shape.

``--module experiments.native_programs`` adds the shape ``counted``: loops that nothing
proven ends. Cases of more than 3000 steps are dropped. Every program that the strict
translator accepts must then give the same code in both, except a loop whose steps build nothing
or always stop at a function that native code does not know:
only the wider module knows that its result has a fixed size (GH-316, GH-317).
"""
import argparse
import random
import struct
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from shear import EntityID as ID, StateID, VersionID, bytecode
from shear.lang import Function, links
from shear.syntax import render_program
from tests import native_compiler_acceptance as acceptance
from tests import native_functions_harness as native
from tests.test_lang import make_state

# What a case can reach. ``changed`` loops pass on new values, ``nested`` ones call
# another when they end and ``append`` concatenates the result of a loop.
# ``slice`` takes some items of a tuple.
# ``refusing`` programs call a function that is not translated.
SHAPES = "fixed", "loop", "changed", "nested", "prefix", "append", "slice", "descent", "ids", "refusing", "limited"
COUNTED, STRICT, OPEN = "counted", "experiments.native_functions", "experiments.native_programs"
RECURSIVE = "loop", "prefix", "descent", COUNTED
HOSTED = "hosted"  # the helper that is never translated
BATCH, CASES, SHOWN = 40, 16, 2  # programs of an image, cases of a program, failures reduced
KINDS = {"e": "T", "y": "T", "i": "I", "k": "I", "x": "A", "last": "A", "d": "D", "out": "O"}
LEAVES = None, True, 0, 1, 2, 5, "s", "", ID("s"), (), (1,), (3, (4,))
IDS = VersionID("s"), StateID("s")
E, I, D, OUT = (("arg", name) for name in ("e", "i", "d", "out"))
ITEM = "item", E, I


def lit(value):
    return "lit", value


def below(tree):
    """The places and subtrees of an expression's operands."""
    return [] if tree[0] in ("arg", "lit") else [
        (at, kid) for at, kid in enumerate(tree) if type(kid) is tuple]


def called(tree):
    return ({tree[1]} if tree[0] == "call" else set()).union(*(called(kid) for _, kid in below(tree)))


def builds(tree):
    return tree[0] in ("tuple", "concat", "slice") or any(builds(kid) for _, kid in below(tree))


def stops(tree):
    """Whether native code always gives up here, at a call of the function that it does not know."""
    if tree[0] == "if":
        return stops(tree[1]) or stops(tree[2]) and stops(tree[3])
    return tree[:2] == ("call", HOSTED) or any(stops(kid) for _, kid in below(tree))


def steps_build(name, tree):
    """Whether the loop ``name`` builds something and then calls itself again."""
    if name not in called(tree):
        return False
    op, *kids = tree
    if op in ("if", "let") and stops(kids[op == "let"]) or op == "call" and stops(tree):
        return False
    if op == "call" and tree[1] == name:
        return builds(tree)
    if op == "if":
        return builds(kids[0]) or any(steps_build(name, kid) for kid in kids[1:])
    return op != "let" or builds(kids[1]) or steps_build(name, kids[2])


# -- generated programs --------------------------------------------------------

class Generator:
    """Functions of one program; each may call the earlier ones."""

    def __init__(self, rng, shapes):
        self.rng, self.pick, self.shapes, self.functions, self.lets = rng, rng.choice, shapes, {}, 0
        kinds = [s for s in ("fixed", *RECURSIVE, "append") if s in shapes] or ["loop"]
        kinds += [COUNTED] * (4 * (COUNTED in shapes))
        main = self.pick(kinds)
        helpers = [k for k in kinds if k in RECURSIVE and not k == main == "prefix"]
        self.add("h", "fixed")
        for name in "pq"[:rng.randrange(1, 3) if main == "append" else rng.randrange(3)]:
            if helpers:
                self.add(name, self.pick(helpers))
        self.add("main", main)

    def add(self, name, shape):
        needed = {"loop": ("e", "i", "out"), "prefix": ("e", "i"), "descent": ("d",)}.get(shape, ())
        if shape == COUNTED:
            needed = self.pick((("i",), ("e", "i"), ("i", "out"), ("e", "i", "out")))
        names = [n for n in KINDS if n in needed or n not in ("out", "d") and self.rng.random() < .45]
        self.rng.shuffle(names)
        self.name, self.params = name, tuple(names) or ("x",)
        self.functions[name] = self.params, getattr(self, shape)([n for n in self.params if n != "out"])

    def atom(self, kinds, env):
        known = [n for n in env if KINDS.get(n, "A") in kinds]
        if known and self.rng.random() < .75:
            return "arg", self.pick(known)
        if "ids" in self.shapes and self.rng.random() < .05:
            return lit(self.pick(IDS))
        return lit(self.pick({"I": (0, 1, 2), "T": ((), (5,), (1, (2,)))}.get(kinds[0], LEAVES)))

    def number(self, env):
        return self.pick((self.atom("I", env), self.atom("I", env), ("len", self.atom("T", env)), (
            self.pick(("add", "sub")), self.atom("I", env), lit(self.pick((1, 2, 3))))))

    def test(self, env):
        return self.pick((("eq", self.atom("AT", env), self.atom("AI", env)),
                          ("eq", self.atom("I", env), self.atom("I", env)),
                          ("lt", self.number(env), self.number(env)),
                          ("lt", self.atom("I", env), ("len", self.atom("T", env)))))

    def bind(self, env, bound, body):
        self.lets += 1
        name = f"v{self.lets}"
        return "let", name, bound, body([*env, name])

    def call(self, env, recursive, otherwise):
        """A call of an earlier function, whose arguments are not built here."""
        found = [n for n in self.functions if n != HOSTED and (n != "h") == recursive]
        if not found:
            return otherwise
        name = self.pick(found)

        def given(name):
            if KINDS[name] == "A" and {"e", "i"} <= {*env} and self.rng.random() < .3:
                return ITEM
            return self.atom({"O": self.pick("TTA"), "D": "AT"}.get(KINDS[name], KINDS[name]), env)
        return "call", name, *map(given, self.functions[name][0])

    def value(self, env, depth=2):
        """Any value of fixed size, so that it may be read."""
        if "refusing" in self.shapes and self.rng.random() < .02:
            self.functions.setdefault(HOSTED, (("x",), ("arg", "x")))
            return "call", HOSTED, self.atom("AIT", env)
        if COUNTED in self.shapes and self.rng.random() < .05:
            return self.call(env, True, lit(0))  # refused if the loop takes storage
        pick = self.rng.randrange(12 if depth else 5)
        if pick < 3:
            return self.atom("AIT", env)
        if pick < 5:
            return ITEM if pick == 4 and {"e", "i"} <= {*env} else self.number(env)
        if pick < 8:
            return "tuple", *(self.value(env, depth - 1) for _ in range(self.rng.randrange(4)))
        if pick == 8:
            return "if", self.test(env), self.value(env, depth - 1), self.value(env, depth - 1)
        if pick == 9:
            return self.bind(env, self.value(env, depth - 1), lambda env: self.value(env, depth - 1))
        return self.call(env, False, lit(()))

    def row(self, env, depth=2):
        """A tuple; with "append" its parts may have unknown lengths."""
        pick = self.rng.randrange(9 if depth else 3)
        if "append" in self.shapes and self.rng.random() < .15:
            return self.atom("T", env)
        if "slice" in self.shapes and self.rng.random() < .1:
            return self.part(env, depth)
        if pick < 3 or pick < 6 and "append" not in self.shapes:
            return "tuple", *(self.value(env, 1) for _ in range(self.rng.randrange(4)))
        if pick < 6:
            part = self.atom("T", env) if pick == 3 else self.call(env, True, lit(()))
            return "concat", *self.rng.sample((part, self.row(env, depth - 1)), 2)
        if pick == 6:
            return "if", self.test(env), self.row(env, depth - 1), self.row(env, depth - 1)
        if pick == 7:
            return self.bind(env, self.row(env, depth - 1), lambda inner: (
                "concat", ("arg", inner[-1]), self.row(env, depth - 1)))
        return "concat", self.row(env, depth - 1), self.row(env, depth - 1)

    def part(self, env, depth):
        """Some items of a tuple, seldom with an end that it does not have."""
        whole = self.row(env, depth - 1) if depth and self.rng.random() < .3 else self.atom("T", env)
        start, stop = self.pick((lit(0), lit(0), lit(1), self.number(env))), self.pick((("len", whole), ("len", whole), self.number(env)))
        return "slice", whole, start, stop

    def fixed(self, env):
        if self.rng.random() < .5:  # the size often depends on an argument
            return "if", self.test(env), self.value(env), self.value(env)
        return self.value(env, 3)

    def append(self, env):
        body = "concat", *self.rng.sample((self.row(env, 3), self.call(env, True, lit(()))), 2)
        return self.pick((body, body, ("tuple", body, self.atom("A", env))))

    def again(self, env, **new):
        """A self call; a parameter without a new value stays, or changes if allowed."""
        keep = self.pick((1, .8, .4)) if "changed" in self.shapes else 1

        def other(name):
            if self.rng.random() < keep or name == "e":
                return "arg", name
            if KINDS[name] == "I":
                return self.number([n for n in env if KINDS.get(n) == "I"])
            return ITEM if name in ("x", "last") and {"e", "i"} <= {*env} else self.atom("TA", env)
        return "call", self.name, *(new[p] if p in new else other(p) for p in self.params)

    def advance(self):
        return "add", *self.rng.sample((I, lit(self.pick((1, 1, 1, 2, 3)))), 2)

    def loop(self, env):
        """In half of the loops branches seldom depend on the step, so that the
        translator can prove a constant-time size."""
        alike = self.rng.random() < .5
        # Some loops carry an item from step to step and often return the last one.
        carried = [n for n in env if n in ("last", "x")] if "changed" in self.shapes else []
        new = {self.pick(carried): ITEM} if carried and self.rng.random() < .5 else {}

        def steady(env):
            return [n for n in env if n in ("e", "y", "x", "k")] if alike and self.rng.random() < .9 else env

        def grown(env):
            if self.rng.random() < .3:
                return "concat", OUT, ("tuple", self.call(env, False, I))
            return "concat", OUT, self.row(env, 0 if alike else self.pick((0, 1)))

        def step(env, depth=2):
            pick = self.rng.randrange(6) if depth else 6
            if pick < 2:
                other = step(env, depth - 1) if self.rng.random() < .6 else end(env)
                return "if", self.test(steady(env)), *self.rng.sample((step(env, depth - 1), other), 2)
            if pick == 2:
                return self.bind(env, self.value(env, 1), lambda env: step(env, depth - 1))
            return self.again(env, i=self.advance(), out=grown(env), **new)

        def end(env):
            if new and self.rng.random() < .5:
                return "arg", *new
            start = [*new, "e"] if new and self.rng.random() < .5 else env
            inner = self.call(start, True, OUT) if "nested" in self.shapes else OUT
            return self.pick((OUT, OUT, grown(env), self.value(env), self.atom("A", env), inner,
                              OUT if inner == OUT else ("tuple", inner, self.atom("A", env))))
        body = step(env)
        if "y" in env and self.rng.random() < .3:  # the shorter of two tuples ends the loop
            body = "if", ("lt", I, ("len", ("arg", "y"))), body, end(env)
        return "if", ("lt", I, ("len", E)), body, end(env)

    def counted(self, env):
        """A loop that builds a tuple or nothing and ends when a number is small, if it does."""
        built = "out" in self.params

        def step(env, depth=2):
            pick = self.rng.randrange(5) if depth else 4
            if pick == 0:
                return "if", self.test(env), step(env, depth - 1), step(env, depth - 1)
            if pick == 1:
                return "if", self.test(env), *self.rng.sample((step(env, depth - 1), end(env)), 2)
            if pick == 2:
                return self.bind(env, self.value(env, 1), lambda env: step(env, depth - 1))
            new = {"i": self.pick((("sub", I, lit(1)), ("sub", I, lit(2)), self.advance(), self.number(env)))}
            if "e" in env and self.rng.random() < .3:
                new["e"] = self.atom("T", env)
            if built:
                new["out"] = "concat", OUT, self.row(env, 1)
            return self.again(env, **new)

        def end(env):
            return self.pick(((OUT if built else I), self.value(env), self.call(env, True, I)))
        down, stop = ("lt", lit(0), I), ("lt", I, lit(self.pick((1, 2))))
        up = "lt", I, lit(self.pick((3, 6)))
        test = self.pick((down, down, up, stop))
        sides = step(env), end(env)
        return "if", test, *(sides[::-1] if test == stop else sides)

    def prefix(self, env):
        def step(env, depth=1):
            pick = self.rng.randrange(7)
            if depth and pick < 2:
                return "if", self.test(env), step(env, 0), step(env, 0)
            if pick == 2:
                return self.bind(env, ITEM, lambda env: (
                    "concat", self.row(env), self.again(env, i=self.advance())))
            row = "concat", *self.rng.sample((("tuple", ITEM, I), self.row(env)), 2)
            return "concat", self.pick((("tuple", ITEM), row)), self.again(env, i=self.advance())
        base = "concat", self.row(env), self.row(env, 0)
        if self.rng.random() < .2:
            return "if", ("eq", ITEM, self.atom("A", env)), base, step(env)
        return "if", ("lt", I, ("len", E)), step(env), base

    def descent(self, env):
        inner = self.again(env, d=("item", D, lit(self.pick((0, 0, 1)))))
        if self.rng.random() < .4:
            last = "item", D, ("sub", ("len", D), lit(1))
            inner = "if", self.test(env), inner, self.again(env, d=last)
        stop = self.pick((("eq", D, lit(())), ("lt", ("len", D), lit(2)), ("eq", ("item", D, lit(0)), lit(1))))
        return "if", stop, self.pick((self.row(env), self.value(env))), inner


def argument(rng, kind, ids, depth=1):
    leaves = LEAVES + IDS * ids
    if rng.random() < .03:
        return rng.choice((*leaves, 2**63 - 1, -1))
    if kind == "I":
        return rng.choice((0, 0, 0, 1, 2, 3, 7))
    if kind == "D":
        value = rng.choice(((), (), (1,), (1, 2), None))
        for _ in range(rng.randrange(7)):
            value = rng.choice(((value,), (value, value), (value, 1, value)))
        return value
    if kind == "A" and rng.random() < .65:
        return rng.choice(leaves)
    return tuple(argument(rng, "A" if depth else "I", ids, 0) for _ in range(rng.choice((0, 1, 2, 2, 3, 5, 8))))


def generate(seed, number, shapes):
    """The functions of one program and the arguments of its cases."""
    rng = random.Random(f"{seed}:{number}")
    functions = Generator(rng, shapes).functions
    return functions, [tuple(argument(rng, KINDS[p], "ids" in shapes) for p in functions["main"][0])
                       for _ in range(CASES)]


# -- independent evaluation ----------------------------------------------------

class Stop(Exception):
    """Evaluation ends with this status; "endless" cases are dropped."""


class Evaluator:
    def __init__(self, functions):
        self.functions, self.reached, self.steps = functions, set(), 0
        self.recursive = {name for name, (_, body) in functions.items() if name in called(body)}

    def outcome(self, args):
        if any(name in repr(args) for name in ("VersionID", "StateID")):
            self.reached.add("ids")
        if not self.recursive:
            self.reached.add("fixed")
        try:
            return "ok", native.exact(self.call("main", args))
        except Stop as stop:
            return stop.args

    def call(self, name, args):
        if name == HOSTED:
            self.reached.add("refusing")
            raise Stop("untranslated")
        params, body = self.functions[name]
        node, env, first = body, dict(zip(params, args)), args
        while True:  # a self tail call is a loop, as in the hosted machine
            if node[0] == "if":
                node = node[2] if self.typed(node[1], env, bool) else node[3]
            elif node[0] == "let":
                node, env = node[3], env | {node[1]: self.run(node[2], env)}
            elif node[:2] == ("call", name):
                args = [self.run(kid, env) for kid in node[2:]]
                self.step("loop" if "out" in params else "descent")
                if any(a is not b for p, a, b in zip(params, args, first) if p not in ("i", "out", "d")):
                    self.reached.add("changed")
                node, env = body, dict(zip(params, args))
            else:
                if "out" in params and called(node) & self.recursive:
                    self.reached.add("nested")
                return self.run(node, env, name)

    def step(self, shape):
        self.reached.add(shape)
        self.steps += 1
        if self.steps > 3000:
            raise Stop("endless")

    def typed(self, node, env, kind):
        value = self.run(node, env)
        if type(value) is not kind:
            raise Stop("unsupported" if kind is tuple and type(value) is str else "error")
        return value

    def joined(self, node, env, owner):
        if node[:2] == ("call", owner):
            self.step("prefix")
        elif node[0] == "call" and node[1] in self.recursive:
            self.reached.add("append")
        value = self.run(node, env)
        if type(value) is not tuple:
            raise Stop("error")
        return value

    def run(self, node, env, owner=None):
        op, *kids = node
        if op == "lit":
            return kids[0]
        if op == "arg":
            return env[kids[0]]
        if op == "if":
            return self.run(kids[1] if self.typed(kids[0], env, bool) else kids[2], env)
        if op == "let":
            return self.run(kids[2], env | {kids[0]: self.run(kids[1], env)})
        if op == "call":
            return self.call(kids[0], [self.run(kid, env) for kid in kids[1:]])
        if op == "tuple":
            return tuple([self.run(kid, env) for kid in kids])
        if op == "concat":
            return self.joined(kids[0], env, owner) + self.joined(kids[1], env, owner)
        if op == "eq":
            return native.exact(self.run(kids[0], env)) == native.exact(self.run(kids[1], env))
        if op == "len":
            return len(self.typed(kids[0], env, tuple))
        if op == "item":
            items, index = self.typed(kids[0], env, tuple), self.typed(kids[1], env, int)
            if not 0 <= index < len(items):
                raise Stop("error")
            return items[index]
        if op == "slice":
            items, start, stop = (self.typed(kid, env, kind) for kid, kind in zip(kids, (tuple, int, int)))
            if not 0 <= start <= stop <= len(items):
                raise Stop("error")
            self.reached.add("slice")
            return items[start:stop]
        a, b = (self.typed(kid, env, int) for kid in kids)
        result = a < b if op == "lt" else a + b if op == "add" else a - b
        if not -2**63 <= result < 2**63:
            raise Stop("unsupported")
        return result


# -- comparison ----------------------------------------------------------------

class Lowering:
    """Stands in for the harness's hosted session, with chunks from Python lowering."""

    def __init__(self, runtime):
        self.target_runtime, self.state = SimpleNamespace(active=None), runtime.active.state
        self.prepare = lambda: None

    def admitted(self, _):
        owners = {name: owner for owner in self.state.values if not owner.value.endswith(".links")
                  and "/" not in owner.value for name in self.state.owned_subtree(owner) - {owner}}
        return {node: SimpleNamespace(entity=node, owner=owner, verify=lambda: None,
                                      chunk=bytecode.lower_value(self.state.values[node], node, owner))
                for node, owner in owners.items()}


def state_of(functions, mark=""):
    """The program in graph form, with ``mark`` before each function name."""
    entities = {}
    for name, (params, body) in functions.items():
        entities[ID(mark + name)] = Function(params, body)
        entities[ID(f"{mark}{name}.links")] = links(
            ID(mark + name), **{other: ID(mark + other) for other in sorted(called(body))})
    return entities


def check(image, name, args, expected, rooms):
    """The case, then the entry without a capacity comparison in too little storage."""
    acceptance.check(image, name, args, expected)
    if rooms:
        cells, out = native.place(args), image.out.start
        answer = image.call(image.symbols[ID(name)][0], cells[-1].start, out + native.ERROR_BYTES + 16, out)[1]
        size, = struct.unpack("<Q", answer[native.ERROR_BYTES + 16:])
        for room in {int(size * share) // 8 * 8 for share in rooms} if size else ():
            acceptance.limited(image, name, args, room, room)


def compare(module, programs, limits):
    """Compare ``(functions, cases)`` pairs in one image. The answer for a program is a
    refusal or ``[arguments, expected, shapes reached, mismatch or None]`` per case.
    Every ``limits``-th case also runs in too little storage, or none if it is 0."""
    translator, answers, work = import_module(module), [], []
    strict = import_module(STRICT) if module == OPEN else None
    entities = {k: v for at, (functions, _) in enumerate(programs) for k, v in state_of(functions, f"p{at}").items()}
    with mock.patch.object(native, "HostedSession", Lowering):
        program = native.Program(make_state(entities), [
            f"p{at}{name}" for at, (functions, _) in enumerate(programs) for name in functions if name != HOSTED])
    opaque, program.opaque = program.opaque, {}
    for at, (functions, cases) in enumerate(programs):
        names = {f"p{at}{name}" for name in functions}
        own = {name: code for name, code in opaque.items() if program.names[name].value in names}
        proven = False
        try:
            code = translator.translate(own).ir
        except translator.Refused as error:
            answers.append(str(error))
            code = None
        if strict:
            try:
                same = strict.translate(own).ir == code or any(
                    name in called(body) and not steps_build(name, body) for name, (_, body) in functions.items())
                assert same, f"the strict translator gives other code: {functions}"
                proven = True
            except strict.Refused:
                pass
        if code is None:
            continue
        program.opaque |= own
        answers.append([])
        for index, args in enumerate(cases):
            mine = Evaluator(functions)
            expected = mine.outcome(args)
            if expected == ("endless",):
                continue
            if expected != ("unsupported",):
                hosted = program.hosted(f"p{at}main", args)[0]
                assert expected == hosted[:len(expected)], (expected, hosted, functions, args)
                expected = hosted
            rooms = (0, .3, .6, .999) if limits and index % limits == 0 and expected[0] == "ok" else ()
            mine.reached |= {"limited"} if rooms else set()
            if strict and not proven and mine.reached & {"loop", "descent"}:
                mine.reached.add(COUNTED)
            answers[-1].append([args, expected, mine.reached, None])
            work.append((answers[-1][-1], partial(
                check, name=f"p{at}main", args=args, expected=expected, rooms=rooms)))
    if work:
        image = translator.translate(program.opaque)
        symbols, limited = ({program.names[f]: symbol for f, symbol in table.items()}
                            for table in (image.symbols, getattr(image, "limited", {})))
        with TemporaryDirectory() as directory:
            built = native.build(image.ir, symbols, Path(directory), limited=limited)
            assert not built.problems and acceptance.deepest(built) <= native.STACK, built.problems
            messages = native.run(built, program, [case for _, case in work])
            for (row, _), row_message in zip(work, messages, strict=True):
                row[3] = row_message
    return answers


# -- reduction and the command -------------------------------------------------

def smaller(tree, scope):
    """Expressions one edit simpler: a subtree becomes an operand of itself or a literal."""
    def bound(tree, scope):
        return tree[1] in scope if tree[0] == "arg" else all(
            bound(kid, scope | {tree[1]} if (tree[0], at) == ("let", 3) else scope) for at, kid in below(tree))
    yield from (new for new in (lit(()), lit(0)) if tree[0] != "lit")
    for at, kid in below(tree):
        if bound(kid, scope):
            yield kid
        for new in smaller(kid, scope | {tree[1]} if (tree[0], at) == ("let", 3) else scope):
            yield *tree[:at], new, *tree[at + 1:]


def shorter(value):
    if type(value) is tuple:
        yield from (value[:at] + value[at + 1:] for at in range(len(value)))
        yield from (value[:at] + (new,) + value[at + 1:] for at, item in enumerate(value) for new in shorter(item))
    elif value not in (None, 0):
        yield 0


def reduced(module, functions, row, limits, seconds=120):
    """Greedy: take the first simpler program that fails; one image tries many."""
    end = time.monotonic() + seconds

    def used(functions, names=frozenset(("main",))):
        more = names.union(*(called(functions[name][1]) for name in names))
        return {n: f for n, f in functions.items() if n in names} if more == names else used(functions, more)

    def first():
        args = row[0]
        tries = [(functions, [args[:at] + (new,) + args[at + 1:]
                              for at, item in enumerate(args) for new in shorter(item)])]
        trees = [used(functions | {name: (params, new)}) for name, (params, body) in functions.items()
                 for new in smaller(body, frozenset(params))]
        tries += [(tree, [args]) for tree in sorted(trees, key=lambda tree: len(repr(tree)))]
        for start in range(0, len(tries), BATCH):
            part = tries[start:start + BATCH] if time.monotonic() < end else []
            for (tried, _), rows in zip(part, compare(module, part, limits)):
                for found in rows if type(rows) is list else ():
                    if found[3]:
                        return tried, found
        return None

    while found := first():
        functions, row = found
    return functions, row


def batch(module, seed, numbers, shapes):
    programs = [generate(seed, number, shapes) for number in numbers]
    return [*zip(numbers, programs, compare(module, programs, 4 * ("limited" in shapes)))]


def main():
    parser = argparse.ArgumentParser(description="random programs, hosted machine against native code")
    parser.add_argument("seed", type=int, nargs="?", default=random.randrange(2**32))
    parser.add_argument("programs", type=int, nargs="?", default=480)
    parser.add_argument("--program", type=int, help="replay only this program")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--shapes", help="generate only these; default: all that the module knows")
    parser.add_argument("--module", default=STRICT)
    options = parser.parse_args()
    known = SHAPES + (COUNTED,) * (options.module == OPEN)
    module, seed, shapes = options.module, options.seed, (options.shapes or ",".join(known)).split(",")
    if unknown := {*shapes} - {*known}:
        parser.error(f"unknown shapes {sorted(unknown)}")
    native.require_tools()
    numbers = range(options.programs) if options.program is None else [options.program]
    print(f"seed {seed}, {len(numbers)} programs", flush=True)
    reached, statuses, refusals, bad = Counter(), Counter(), Counter(), []
    with ProcessPoolExecutor(options.jobs) as pool:
        for job in [pool.submit(batch, module, seed, numbers[at:at + BATCH], shapes)
                    for at in range(0, len(numbers), BATCH)]:
            for number, (functions, _), rows in job.result():
                if type(rows) is str:
                    refusals[rows] += 1
                    continue
                for row in rows:
                    statuses[row[1][0]] += 1
                    reached.update(() if row[3] else row[2])
                bad += [(number, functions, row) for row in rows if row[3]][:1]
    print(f"{len(numbers) - refusals.total()} programs, {statuses.total()} cases: {dict(statuses)}\n"
          f"{refusals.total()} programs refused: {dict(refusals.most_common(8))}\n"
          f"shapes in matching cases: {({shape: reached[shape] for shape in shapes})}\n"
          f"programs with a mismatch: {[number for number, *_ in bad]}", flush=True)
    for number, functions, row in bad[:SHOWN]:
        functions, (args, expected, _, actual) = reduced(module, functions, row, "limited" in shapes)
        print(f"\nMISMATCH, replay with {seed} --program {number} --shapes {','.join(shapes)} --module {module}\n"
              f"{render_program(make_state(state_of(functions)))}\n"
              f"main{functions['main'][0]} = {args!r}\nexpected {expected}\nactual   {actual}", flush=True)
    missing = [shape for shape in shapes if not reached[shape]] if options.program is None else []
    if bad or missing:
        raise SystemExit(f"FAIL: {len(bad)} programs differ; shapes never reached: {missing}")
    print("PASS")


if __name__ == "__main__":
    sys.exit(main())
