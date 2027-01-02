"""What was found about the values in each function, checked by ``shapes.sr`` (GH-406)."""

from __future__ import annotations

import random
import unittest
from collections import Counter
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any
from unittest import mock

from shear import EntityID, Runtime, canonicalize, contracts, facts
from shear.constraints import AllOf, ConstraintResult, EvaluationContext, IntRange, IsKind, Length, Not, Part, constraint_of
from shear.constraints import kind_of as real_kind
from shear.contracts import check_state, program_of
from shear.evidence import STAYS, WHOLE, Shapes, Unfound, Writer
from shear.examples._support import program
from shear.lang import Function, LanguageError, links, load, run
from shear.operations import CODE_ROLES
from shear.shapes import EVERYTHING, FAILED, FALSE, GIVES, PLAIN, TRUE, WORKED_OUT, Described, Inexact, Types, question
from shear.state import State
from shear.syntax import parse
from tests.shapes_values import TEXTS, Other, Stopped, Trial, Wrong, forged, is_range, is_union, places, put, same
from tests.test_claims import each_kind, functions_of, programs, random_programs

SOURCE = Path(__file__).resolve().parents[1] / "shear" / "shapes.sr"
INT_FROM_0 = ("range", 0, None),
DEEP = 3000  # steps of shapes.sr that can be inside each other


@cache
def shapes_runtime() -> Runtime:
    return Runtime(load(parse(SOURCE.read_text(encoding="utf-8"))))


class Checked:
    """One function with what was found about it."""

    def __init__(self, described: Described, entity: EntityID) -> None:
        self.entity = entity
        writer = Writer(described, entity)
        self.question = writer.ground, writer.node

        try:
            self.way = writer.write()
        except Unfound:  # a claim of this function cannot be confirmed
            self.way = None

        failed = Counter("argument" if one.parameter else "result" if one.clause == "guarantees" and one.condition is None
                         else one.clause for one in writer.search.failures)
        self.miscounted = failed["arity"] > 0  # a call with too many arguments has no evidence, and can never be right
        # A call that is checked when it happens has no proof.
        self.open = Counter(one[0] for one in writer.left_open if one[1] not in writer.search.checks)
        self.lost = dict(self.open - failed)  # claims that contracts.py proves with kinds and shapes alone

    def arguments(self, way: Any = None) -> tuple[Any, ...]:
        return *self.question, self.way if way is None else way, ("empty",), 0, DEEP

    def holds(self, way: Any = None, deep: int = DEEP) -> bool:
        return run(shapes_runtime(), EntityID("holds"), *self.arguments(way)[:-1], deep)


def questions(state: State) -> Iterator[Checked]:
    """Each function whose code makes claims."""

    described, known = Described(state), program_of(state)

    for entity in functions_of(state):
        if known.concerned(entity):
            yield Checked(described, entity)


def checked(text: str, name: str = "f") -> Checked:
    return Checked(Described(load(parse(text))), EntityID(name))


def plain(content: Any) -> Any:
    """A value of the machine as one of ``Trial``."""

    kind = real_kind(content)

    if kind == "tuple":
        return tuple(map(plain, content[2]))

    return content if kind in ("none", "bool", "int", "str") else Other(kind, content)


# A function that contracts.py refuses because of kinds or shapes, one for each way in which that can happen.
REFUSED = {
    "a result": "fn f(a: int) -> str:\n    a\n",
    "one end": "fn f(a: int) -> int:\n    a if a < 3 else none\n",
    "an argument": "fn g(a: int):\n    a\nfn f(a: str):\n    g(a)\n",
    "a limit": "fn g(a: int in 0..):\n    a\nfn f(a: int in -1..):\n    g(a)\n",
    "a limit after a test": "fn g(a: int in 0..):\n    a\nfn f(a: int):\n    g(a) if 0 - 2 < a else 0\n",
    "the other branch": "fn g(a: int in 0..):\n    a\nfn f(a: int):\n    0 if 0 < a else g(a)\n",
    "a part": "type T =\n    A(x: int)\n    B(x: str)\nfn g(a: int):\n    a\nfn f(t: T):\n    g(t[1])\n",
    "a part after a test": "type T =\n    A(x: int)\n    B(x: str)\nfn g(a: int):\n    a\nfn f(t: T):\n    g(t[1]) if t[0] == \"b\" else 0\n",
    "a length": "record R(a: int, b: int)\nfn f(a: int) -> R:\n    [a]\n",
    "a condition": "fn g(a: int):\n    with { requires: 0 < a }\n    a\nfn f(a: int in 0..):\n    g(a)\n",
    "a promise": "fn f(a: int in 0..) -> int:\n    with { guarantees: 0 < result }\n    a\n",
}


class Description(unittest.TestCase):
    """What ``shapes.py`` says is believed, so it is compared with the machine."""

    def test_a_type_has_the_same_values(self) -> None:
        rng, compared, both = random.Random(406), 0, Counter[bool]()

        for name, state in programs():
            types = Types(state)
            held = [(entity, value) for entity, value in state.values.items() if constraint_of(value) is not None]

            for entity, _ in held:
                types.number(entity)

            trial = Trial(rng, (tuple(types.table), (), ()), (), ())
            context = EvaluationContext()
            unions = [types.table[types.numbers[entity]] for entity, _ in held]

            for (entity, value), union in zip(held, unions):
                for other in (*[union] * 8, *rng.choices(unions, k=8), types.table[0]):
                    try:
                        one = trial.draw(other)
                    except Stopped:
                        continue

                    if any(isinstance(part, Other) for part in parts_of(one)):
                        continue  # it stands for a value of its kind

                    wanted = constraint_of(value).evaluate(one, context, state) is ConstraintResult.SATISFIED
                    self.assertEqual(wanted, trial.has(union, one), (name, entity, one))
                    both[wanted] += 1

        self.assertGreater(min(both[True], both[False]), 300)

    def test_a_type_that_no_shape_says(self) -> None:
        types = Types(load(parse("fn f(a):\n    a\n")))

        for one in (
                Not(IsKind("int")),
                AllOf(IntRange(0, 3), Length(1, 2)),
                AllOf(IsKind("int"), Length(0, 2)),
                AllOf(Length(0, 2), Part(0, IsKind("int")))):
            with self.subTest(one=one), self.assertRaises(Inexact):
                types.union(one)


    def test_what_operations_give(self) -> None:
        """Each operation on values of each kind, in the machine and in ``Trial``."""

        text = {
            "add": "a + b", "sub": "a - b", "mul": "a * b", "lt": "a < b", "eq": "a == b", "tuple": "[a, b]", "len": "len(a)",
            "item": "a[b]", "slice": "slice(a, b, 2)", "concat": "a ++ b", "inspect": "inspect(a)"}
        self.assertEqual(set(text), WORKED_OUT)
        rng, seen = random.Random(1), Counter[tuple[str, bool]]()
        values = [0, 1, 2, -1, 3, True, False, None, "a", "", "ok", (), (1,), (1, 2, 3), ((1,), "a")]
        trial = Trial(rng, ((), (), ()), (), ())

        for kind, code in text.items():
            runtime = Runtime(load(parse(f"fn f(a, b):\n    {code}\n")))

            for _ in range(150):
                a, b = rng.choice(values), rng.choice(values)
                parts = [a] if kind in ("len", "inspect") else [a, b, 2] if kind == "slice" else [a, b]

                try:
                    wanted = plain(canonicalize(run(runtime, EntityID("f"), a, b)))
                except LanguageError:
                    wanted = Stopped

                try:
                    found = trial.operation(kind, parts)
                except Stopped:
                    found = Stopped

                self.assertTrue(found is wanted or same(found, wanted), (kind, a, b, wanted, found))
                seen[kind, wanted is Stopped] += 1

        self.assertTrue(all(seen[kind, False] for kind in text))

    def test_what_other_operations_give(self) -> None:
        g, made = EntityID("g"), ("function", ("lit", ()), ("quote", ("lit", 1)))
        bodies = {
            "ref": ("ref", "g"), "code": ("code", "g"), "linksof": ("linksof", "g"), "function": made,
            "closure": ("closure", (), (), ("lit", 1)), "activate": ("activate", "g", made),
            "record": ("record", ("lit", "constraint"), ("lit", ("is_kind", ("int",))))}
        self.assertEqual(set(bodies), set(GIVES))
        trial = Trial(random.Random(1), ((), (), ()), (), ())

        for kind, body in bodies.items():
            with self.subTest(kind=kind):
                runtime = Runtime(load(program({g: Function((), ("lit", 1)), EntityID("f"): Function((), body), EntityID("f.links"): links(EntityID("f"), g=g)})))
                found = canonicalize(run(runtime, EntityID("f"), may_activate=True))
                self.assertTrue(trial.has(GIVES[kind], plain(found)), found)

        found = run(Runtime(load(parse("fn f():\n    catch(raise(\"odd\", 1))\n"))), EntityID("f"))
        self.assertTrue(trial.has(FAILED, plain(canonicalize(found))), found)

    def test_the_first_type_has_every_kind(self) -> None:
        types = Types(load(parse("fn f(a):\n    a\n")))
        trial = Trial(random.Random(1), (tuple(types.table), (), ()), (), ())

        for one in (None, True, False, 5, "text", (), (1, ("a",)), *map(Other, PLAIN)):
            self.assertTrue(trial.has(types.table[0], one), one)

    def test_each_kind_of_code(self) -> None:
        kinds = {kind for _, state in each_kind() for entity in functions_of(state) for kind in kinds_in(question(state, entity)[1])}
        self.assertEqual({"arg", "let", "seq", "if", "call", "op", "gives", "kept", "fails"}, kinds)
        self.assertEqual(set(), WORKED_OUT - set(CODE_ROLES) - {"tuple"})


def parts_of(value: Any) -> Iterator[Any]:
    yield value

    for part in value if isinstance(value, tuple) else ():
        yield from parts_of(part)


def kinds_in(node: Any) -> Iterator[str]:
    kind, *more = node
    yield kind
    parts = {"arg": (), "let": more[1:], "if": more, "kept": more[1:]}.get(kind, more[-1])

    for part in parts:
        yield from kinds_in(part)


class Rules(unittest.TestCase):
    """The rules of ``shapes.sr`` one by one, for random shapes. What a rule says must be true of values, and it must not refuse
    what ``evidence.py`` works out. ``shapes_fuzz`` takes other cases, and more of them."""

    seed, times = 406, 1

    def setUp(self) -> None:
        self.rng = random.Random(self.seed)
        tree = ("list", (2, (), ((("text", "a"),), INT_FROM_0))), ("list", (3, (), ((("text", "b"),), (("name", 3),), (("name", 3),))))
        self.types = EVERYTHING, (("range", 0, 2), ("text", "a")), (("list", (None, (("name", 1),), ())),), tree
        self.trial = Trial(self.rng, (self.types, (), ()), (), ())
        self.trial.numbers = [*range(-3, 6)]
        self.shapes = Shapes([*self.types])
        self.short = Counter[str]()  # answers that fewer steps did not find

    def ask(self, name: str, *args: Any) -> bool:
        """The answer of a rule. With fewer steps it may only be the careful one."""

        found = run(shapes_runtime(), EntityID(name), *args)
        careful = name == "may_equal"

        if found is not careful and args[-1] == 99:
            fewer = run(shapes_runtime(), EntityID(name), *args[:-1], self.rng.randrange(8))
            self.short[name] += fewer is careful
        elif args[-1] == 99:
            self.assertIs(careful, run(shapes_runtime(), EntityID(name), *args[:-1], self.rng.randrange(8)), (name, args))

        return found

    def limits(self) -> Any:
        low, high = sorted((self.rng.randrange(-2, 4), self.rng.randrange(-2, 4)))
        return "range", self.rng.choice((low, low, None)), self.rng.choice((high, high, None))

    def shape(self, deep: int = 2) -> Any:
        rng = self.rng
        kind = rng.choice(("range", "range", "text", "exact", "kind", "list", "list", "list", "name", "any"))

        if kind == "list" and deep:
            items = tuple(self.union(deep - 1) for _ in range(rng.randrange(3)))
            longer = rng.choice((0, 0, 1, 2, None))
            return "list", (None if longer is None else len(items) + longer, () if longer == 0 else self.union(deep - 1), items)

        return {"text": ("text", rng.choice(TEXTS[:3])), "exact": rng.choice((("exact", None, "none"), ("exact", True, "bool"))),
                "kind": ("kind", rng.choice(("str", "bytes", "list"))), "name": ("name", rng.randrange(1, 4)),
                "any": rng.choice((("any",), ("range", None, None)))}.get(kind) or self.limits()

    def union(self, deep: int = 2) -> Any:
        return tuple(self.shape(deep) for _ in range(self.rng.choice((1, 1, 1, 2, 3))))

    def near(self, union: Any) -> Any:
        """Something that differs in one place, if there is one."""

        rng, choices = self.rng, []

        for path, one in places(union):
            if is_union(one):
                choices += [(path, one[:at] + one[at + 1:]) for at in range(len(one))]
            elif is_range(one):
                _, low, high = one
                choices += [(path, ("range", 0 if low is None else low + 1, high)), (path, ("range", low, 2 if high is None else high - 1))]
            elif isinstance(one, tuple) and len(one) == 2 and one[0] == "list" and isinstance(one[1], tuple):
                top, rest, items = one[1]
                choices.append((path, ("list", (len(items) if top is None else max(len(items), top - 1), rest, items))))
                choices.append((path, ("list", (top, rest, (*items, rest)))) if rest else (path, one))

        return put(union, *rng.choice(choices)) if choices else union

    def test_inside(self) -> None:
        said = Counter[bool]()

        for _ in range(250 * self.times):
            a = self.union()
            b = self.near(a)
            self.assertTrue(self.ask("inside", a, a, self.types, 0, 99), a)

            for one, other in ((a, b), (b, a), (a, self.union()), (self.union(1), (("any",),))):
                found = self.ask("inside", one, other, self.types, 0, 99)
                said[found] += 1
                self.assertGreaterEqual(found, self.shapes.inside(one, other), (one, other))

                if found:
                    self.values_in(one, other)

        self.assertGreater(min(said.values()), 200)
        self.assertGreater(self.short["inside"], 10)

    def values_in(self, union: Any, other: Any, *why: Any) -> None:
        for _ in range(12):
            try:
                value = self.trial.draw(union)
            except Stopped:
                continue

            self.assertTrue(self.trial.has(other, value), (value, union, other, *why))

    def test_a_type_that_does_not_exist(self) -> None:
        """Nothing is known about it, so nothing is in it, and it may have any value."""

        none, one = ("name", 9), ("range", 0, 1)
        pair = ("list", (None, (none,), ((none,),)))

        for name, *args in (
                ("inside", (none,), (one,), self.types, 0), ("inside", (one,), (none,), self.types, 0),
                ("inside", (pair,), (("list", (None, (one,), ((one,),))),), self.types, 0),
                ("covers", (none,), ((one,),), WHOLE, self.types, 0),
                ("covers", (pair,), ((pair,),), ("lengths", (0,), (1,)), self.types, 0),
                ("covers", (("list", (1, (), ((one,),))),), ((one,),), ("shapes", (0,), (none,)), self.types, 0),
                ("operation_in", "len", (), (("plain", (none,), ()),), (one,), ("empty",), self.types),
                ("operation_in", "item", (), (("plain", (none,), ()), ("plain", (one,), ())), (one,), ("empty",), self.types),
                ("operation_in", "add", (), (("plain", (none,), ()), ("plain", (one,), ())), (one,), ("empty",), self.types),
                ("operation_in", "add", (), (("plain", (one,), ()), ("plain", (none,), ())), (one,), ("empty",), self.types),
                ("operation_in", "concat", (), (("plain", (none,), ()), ("plain", (pair,), ())), (one,), ("empty",), self.types),
                ("operation_in", "inspect", (), (("plain", (none,), ()),), (one,), ("empty",), self.types),
                ("has_value", "item", (("plain", (none,), ()), ("plain", (("range", 0, 0),), ())), self.types)):
            with self.subTest(name=name, args=args):
                self.assertFalse(run(shapes_runtime(), EntityID(name), *args, 99))

        for args in ((none, one), (one, none), (pair, ("list", (1, (), ((one,),))))):
            self.assertTrue(run(shapes_runtime(), EntityID("may_equal"), *args, self.types, 99))

    def test_every_integer(self) -> None:
        """A range can be in several others together."""

        def ask(low: Any, high: Any, *others: Any) -> bool:
            return self.ask("inside", (("range", low, high),), tuple(("range", *one) for one in others), self.types, 0, 99)

        for answer, *case in (
                (True, 0, 5, (3, 5), (0, 2)), (False, 0, 5, (4, 5), (0, 2)), (True, None, None, (None, 0), (1, None)),
                (False, None, None, (None, 0), (2, None)), (False, None, 3, (0, 3)), (False, 0, None, (0, 3)),
                (True, 0, None, (-1, 3), (2, 2), (4, None)), (True, 1, 1, (None, 1)), (False, 1, 2, (None, 1))):
            with self.subTest(case=case):
                self.assertEqual(answer, ask(*case))

    def test_values_that_two_shapes_share(self) -> None:
        said = Counter[bool]()

        for _ in range(300 * self.times):
            a, b = self.union(1), self.union(1)
            a = self.near(b) if self.rng.random() < 0.3 else a
            out = self.rng.choice((a, b, self.near(a), self.near(b), (self.limits(), self.limits())))
            found = self.ask("both_in", a, b, out, self.types, 0, 99)
            said[found] += 1
            self.assertGreaterEqual(found, self.shapes.both_inside(a, b, out), (a, b, out))

            for _ in range(20 if found else 0):
                try:
                    value = self.trial.draw(self.rng.choice((a, b)))
                except Stopped:
                    continue

                self.assertTrue(not self.trial.has(a, value) or not self.trial.has(b, value) or self.trial.has(out, value), (a, b, out, value))

            if len(a) == len(b) == 1 and not self.ask("may_equal", a[0], b[0], self.types, 99):
                for one, other in ((a, b), (b, a)):
                    for _ in range(8):
                        try:
                            value = self.trial.draw(one)
                        except Stopped:
                            continue

                        self.assertFalse(self.trial.has(other, value), (one, other, value))

        self.assertGreater(min(said.values()), 50)

    def parts(self, kind: str) -> list[Any]:
        """Shapes for the parts of an operation, mostly of the right kind."""

        def few() -> Any:
            at = self.rng.randrange(-1, 4)
            return self.rng.choice(((("range", at, at),), (self.limits(),)))

        def some_list() -> Any:
            while (one := self.shape())[0] != "list":
                pass

            return one, *(self.union(1) if self.rng.random() < 0.2 else ())

        if self.rng.random() < 0.15:
            count = {"len": 1, "inspect": 1, "slice": 3, "tuple": self.rng.randrange(4)}.get(kind, 2)
            return [self.union(1) for _ in range(count)]

        match kind:
            case "add" | "sub" | "mul" | "lt":
                return [tuple(self.limits() for _ in range(self.rng.choice((1, 1, 2)))) for _ in range(2)]
            case "eq":
                one = self.union()
                return [one, self.rng.choice((one, self.near(one), self.union()))]
            case "item":
                return [some_list(), few()]
            case "slice":
                return [some_list(), few(), few()]
            case "concat":
                return [some_list(), some_list()]
            case "tuple":
                return [self.union(1) for _ in range(self.rng.randrange(4))]

        return [self.union()]

    def test_operations(self) -> None:
        said = Counter[tuple[str, bool]]()

        for kind in sorted(WORKED_OUT):
            for _ in range(35 * self.times):
                parts = self.parts(kind)

                if () in parts:
                    continue

                to_end = kind == "slice" and self.rng.random() < 0.4
                parts[2:] = [INT_FROM_0] if to_end else parts[2:]
                codes = (("arg", "w"), ("arg", "i"), ("op", "len", (("arg", "w"),)) if to_end else ("arg", "j")) if kind == "slice" else ()
                seen = tuple(("plain", one, ()) for one in parts)
                result = self.shapes.result(kind, parts, to_end)
                self.assertTrue(self.ask("operation_in", kind, codes, seen, result, ("empty",), self.types, 99), (kind, parts, result))
                total = self.ask("has_value", kind, seen, self.types, 99)

                more = self.rng.choice(((FALSE,), (TRUE,))) if kind == "eq" else self.near(self.near(result))

                for out in (self.near(result), more):
                    found = self.ask("operation_in", kind, codes, seen, out, ("empty",), self.types, 99)
                    said[kind, found] += 1

                    for _ in range(25 if found or total else 0):
                        try:
                            values = [self.trial.draw(one) for one in parts]
                        except Stopped:
                            continue

                        if to_end and type(values[0]) in (tuple, str):
                            values[2] = len(values[0])

                        try:
                            value = self.trial.operation(kind, values)
                        except Stopped:
                            self.assertFalse(total, (kind, parts, values))
                            continue

                        self.assertTrue(not found or self.trial.has(out, value), (kind, parts, out, values, value))

        self.assertEqual(set(), {(kind, answer) for kind in WORKED_OUT for answer in (True, False)} - set(said))

    def test_cases(self) -> None:
        said, kinds = Counter[bool](), Counter[str]()
        writer = Writer.__new__(Writer)
        writer.shapes = self.shapes

        for _ in range(60 * self.times):
            one = self.shape()
            ways = [*writer.pieces(one, self.near((one,)), frozenset((1, 2)))][:3] if one[0] in ("range", "list") else []
            whole = self.shapes.opened((one,), True)

            for split, cases in (*ways, (WHOLE, [(part,) for part in whole])):
                kinds[split[0]] += 1
                self.assertTrue(self.ask("covers", (one,), tuple(cases), split, self.types, 0, 99), (one, split, cases))
                at = self.rng.randrange(len(cases)) if cases else 0
                changed = [*cases[:at], *(self.near(case) for case in cases[at:at + 1]), *cases[at + 1:]]
                other = put(split, *self.rng.choice([(path, part + 1) for path, part in places(split) if type(part) is int] or [((), split)]))

                for these, how in ((changed, split), (cases[:at] + cases[at + 1:], split), (cases, other), (changed, other)):
                    found = self.ask("covers", (one,), tuple(these), how, self.types, 0, 99)
                    said[found] += 1

                    for _ in range(15 if found else 0):
                        try:
                            value = self.trial.draw((one,))
                        except Stopped:
                            continue

                        self.assertTrue(any(self.trial.has(case, value) for case in these), (one, these, how, value))

        self.assertGreater(min(said.values()), 50)
        self.assertEqual({"whole", "shapes", "lengths"}, set(kinds))


class Evidence(unittest.TestCase):
    def test_it_keeps_its_own_contracts(self) -> None:
        self.assertEqual((), check_state(shapes_runtime().active.state))

    def confirm(self, state: State, name: Any, rng: random.Random, runs: int = 10) -> Counter:
        tally = Counter[str]()

        for one in questions(state):
            if one.way is None:
                self.assertTrue(one.miscounted, (name, one.entity))
                continue

            self.assertEqual({}, one.lost, (name, one.entity))
            self.assertTrue(one.holds(), (name, one.entity))
            trial = Trial(rng, *one.question, one.way)
            tally["runs"] += sum(trial.run() for _ in range(runs))
            tally["functions"] += 1
            tally["open"] += sum(one.open.values())

        return tally

    def test_programs(self) -> None:
        """The larger ones take minutes here. ``native_shapes_acceptance`` checks them all."""

        total = Counter[str]()

        for name, state in programs():
            if not name.startswith(("shapes", "claims", "compiler", "proof", "evaluator", "machine")):
                total += self.confirm(state, name, random.Random(name))

        self.assertGreater(total["functions"], 100)
        self.assertGreater(total["runs"], 1000)

    def test_each_kind_of_code(self) -> None:
        for name, state in each_kind():
            with self.subTest(name=name):
                self.confirm(state, name, random.Random(name))

    def test_random_programs(self) -> None:
        """Always the same ones, so that a mutation run can be repeated. ``shapes_fuzz`` takes new ones each time."""

        total = Counter[str]()

        for at, state in enumerate(random_programs(406, 12)):
            total += self.confirm(state, at, random.Random(at))

        self.assertGreater(total["functions"], 40)
        self.assertGreater(total["open"], 0)

    def test_a_wrong_function_keeps_an_open_claim(self) -> None:
        for name, text in REFUSED.items():
            with self.subTest(name=name):
                one = checked(text)
                self.assertTrue(check_state(load(parse(text))))
                self.assertEqual((1, {}), (sum(one.open.values()), one.lost))
                self.assertTrue(one.holds())

                # Nothing makes the checker say that the claim holds.
                for other in closed(one.way):
                    self.assertFalse(one.holds(other))

                    for deep in range(24):
                        self.assertFalse(one.holds(other, deep), deep)

    def test_forged_evidence(self) -> None:
        """Evidence with something else in one place is refused, or what it says is true."""

        rng, tally = random.Random(5), Counter[bool]()
        found = [one for state in random_programs(7, 6) for one in questions(state)]

        for one in found:
            for _ in range(2):
                way = forged(rng, one.way)
                accepted = one.holds(way)
                tally[accepted] += 1
                trial = Trial(rng, *one.question, way)

                for _ in range(40 if accepted else 0):
                    trial.run()

        self.assertGreater(tally[False], tally[True])

    def test_wrong_evidence_is_seen_with_values(self) -> None:
        """``Trial`` finds a shape that leaves out a value, and a way that is not dead."""

        one = checked("fn f(a: int in 0..3) -> int:\n    a + 1 if a < 2 else 0\n")
        trial = Trial(random.Random(1), *one.question, one.way)
        self.assertTrue(all(trial.run() for _ in range(40)))
        kind, seen, learned = one.way
        smaller = kind, (*seen[:1], (("range", 1, 2),), *seen[2:]), learned
        dead = kind, (*seen[:4], ("never", STAYS)), learned

        for way in (smaller, dead):
            self.assertFalse(one.holds(way))

            with self.assertRaises(Wrong):
                trial = Trial(random.Random(1), *one.question, way)
                [trial.run() for _ in range(40)]

    def test_a_function_that_is_never_entered(self) -> None:
        one = checked("type T =\n    A(x: int)\nfn f(a: int in 1..1) -> str:\n    with { requires: a == 2 }\n    a\n")
        self.assertEqual("never", one.way[0])
        self.assertTrue(one.holds())

    def test_a_mistake_in_contracts(self) -> None:
        """Each of these would let a wrong program pass. Nobody can write evidence for that."""

        walk = contracts._Walk
        learned, operation, judge, claim, call = walk.learned, walk.operation, walk.judge, walk.claim, walk.call

        def other_way(of: Any, node: Any, truth: bool, *more: Any) -> Any:
            return learned(of, node, True if of.node(node).kind == "lt" else truth, *more)

        def too_small(of: Any, node: Any, relation: Any, *more: Any) -> Any:
            fact = operation(of, node, relation, *more)
            return facts.meet(fact, (facts.Range(0, None),)) if relation.kind == "arg" and facts.kinds(fact) == ("int",) else fact

        mistakes = {
            "every type fits": dict(judge=lambda of, *more: False),
            "every condition holds": dict(claim=lambda of, *more: None),
            "the wrong branch": dict(learned=other_way),
            "integers start at zero": dict(operation=too_small),
        }
        found = {}

        for mistake, patches in mistakes.items():
            with mock.patch.multiple(walk, **patches):
                found[mistake] = {name for name, text in REFUSED.items() if self.is_wrong(checked(text))}

        self.assertEqual({
            "every type fits": set(REFUSED) - {"a condition", "a promise"},
            "every condition holds": {"a condition", "a promise"},
            "the wrong branch": {"the other branch"},
            "integers start at zero": {"a limit", "a limit after a test", "the other branch"},
        }, found)

    @staticmethod
    def is_wrong(one: Checked) -> bool:
        return one.way is None or bool(one.lost) or not one.holds()


def closed(way: Any) -> Iterator[Any]:
    """The evidence with each open claim as if it was shown."""

    for path, one in places(way):
        if one is True and path:
            above = way

            for at in path[:-1]:
                above = above[at]

            if above[0] in (True, False, "end"):  # the flags of a call, or of a result
                yield put(way, path, False)


if __name__ == "__main__":
    unittest.main()
