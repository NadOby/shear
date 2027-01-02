"""What was found about the values in each function, checked by ``shapes.sr`` (GH-406)."""

from __future__ import annotations

import random
import re
import unittest
from collections import Counter
from collections.abc import Iterator
from functools import cache
from itertools import product
from pathlib import Path
from typing import Any
from unittest import mock

from shear import EntityID, Runtime, canonicalize, contracts, facts
from shear.constraints import (
    KINDS, AllOf, ConstraintResult, EvaluationContext, IntRange, IsKind, Length, Not, OneOf, Part, Rest, constraint_of,
)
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
                AllOf(Length(0, 2), Part(0, IsKind("int"))),
                AllOf(IsKind("tuple"), Part(1, IsKind("int")), Rest(1, IsKind("str")))):
            with self.subTest(one=one), self.assertRaises(Inexact):
                types.union(one)

    def test_random_types_of_lists(self) -> None:
        types = Types(load(parse("fn f(a):\n    a\n")))
        trial, context = Trial(random.Random(1), (tuple(types.table), (), ()), (), ()), EvaluationContext()
        values = [*(one for size in range(5) for one in product((0, "a"), repeat=size)), 0, None, "a", True]
        number, nothing, compared = IsKind("int"), OneOf(), 0

        for low, high, parts, rest in product(
                (None, 0, 1, 2, 3), (None, 0, 1, 2, 3),
                ((), (Part(0, number),), (Part(1, number),), (Part(0, number), Part(2, number)), (Part(0, nothing),)),
                ((), (Rest(0, number),), (Rest(1, number),), (Rest(3, number),), (Rest(1, nothing),))):
            if low is not None and high is not None and high < low:
                continue

            length = () if low is high is None else (Length(low or 0, high),)
            one = AllOf(IsKind("tuple"), *length, *parts, *rest)

            try:
                union = types.union(one)
            except Inexact:
                continue

            compared += 1

            for value in values:
                wanted = one.evaluate(value, context) is ConstraintResult.SATISFIED
                self.assertEqual(wanted, trial.has(union, value), (one, union, value))

        self.assertGreater(compared, 200)

    def test_every_kind_has_a_shape(self) -> None:
        self.assertEqual(KINDS | {"function"}, {*PLAIN, "none", "bool", "int", "tuple"})

    def test_a_cell_has_each_shape_of_its_type(self) -> None:
        state = load(parse("cell total: int | none = 0\nfn f():\n    total\n"))
        self.assertEqual(("gives", (("exact", None, "none"), ("range", None, None)), ()), question(state, EntityID("f"))[1])

    def test_a_name_that_is_in_scope(self) -> None:
        """The machine refuses a second `let` with the name, before it works out the value."""

        bodies = {
            "a parameter": ("let a = 1\n    a", True), "a let": ("let b = a\n    let c = b\n    let b = c\n    b", True),
            "one after the other": ("if a < 1:\n        let b = 1\n        b\n    else:\n        let b = 2\n        b", False)}

        for name, (body, refused) in bodies.items():
            with self.subTest(name=name):
                text = f"fn f(a: int) -> int:\n    {body}\n"
                one = checked(text)
                self.assertEqual(refused, "fails" in kinds_in(one.question[1]))
                self.assertTrue(one.holds())

                if refused:
                    with self.assertRaisesRegex(LanguageError, "already in scope"):
                        run(Runtime(load(parse(text))), EntityID("f"), 1)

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
    what ``evidence.py`` works out. ``shapes_fuzz`` takes other cases, and more of them. It runs only this class. New
    programs are taken by ``native_shapes_acceptance``."""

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
                ("covers", (pair,), ((one,),), ("lengths", (0,), (1,)), self.types, 0),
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


def value(number: int) -> Any:
    return "gives", (("range", number, number),), ()


def name(of: str) -> Any:
    return "arg", of


def op(kind: str, *parts: Any) -> Any:
    return "op", kind, parts


def seen(union: Any, *parts: Any) -> Any:
    return "plain", union, parts


def bound(before: Any, **names: Any) -> Any:
    """Names with a range from and to one number, or with a shape and the code of the value."""

    for one, held in names.items():
        union, meaning = held if isinstance(held, tuple) else ((("range", held, held),), None)
        before = "bound", one, union, meaning, before

    return before


EMPTY, SAME, ONLY_TRUE, ANYTHING = ("empty",), ("same",), (TRUE,), (("any",),)


def is_now(number: int) -> Any:
    return ("range", number, number),


class Refusals(unittest.TestCase):
    """Evidence that is wrong in one place, which random changes do not find. For each there is a neighbour that is right."""

    def ask(self, name: str, *args: Any) -> bool:
        return run(shapes_runtime(), EntityID(name), *args)

    def ground(self, *contracts: Any, result: Any = ANYTHING, guarantees: Any = None) -> Any:
        return (EVERYTHING,), contracts, (EntityID("f"), (), (), result, None, guarantees)

    def check(self, node: Any, found: Any, names: Any = EMPTY, outer: Any = SAME, ground: Any = None, tail: bool = False) -> bool:
        return self.ask("check", node, found, names, outer, ground or self.ground(), tail, 200)

    def test_evidence_in_the_wrong_form(self) -> None:
        """For each kind of code: evidence for other code, without a part, with a wrong part, or for another result."""

        one, two = (value(1), seen(is_now(1))), (value(2), seen(is_now(2)))
        no = value(1), seen(is_now(2))  # false
        both = ("gives", (TRUE, FALSE), ()), seen((TRUE, FALSE))
        pair = (("list", (2, (), (is_now(1), is_now(2)))),)
        names = bound(EMPTY, a=1, b=(is_now(3), op("add", value(1), value(2))), t=(pair, None))
        g, free = EntityID("g"), EntityID("free")
        contract = g, ("x", "y"), (is_now(1), (("range", 0, 9),)), is_now(7), op("lt", name("x"), name("y")), op("eq", name("result"), value(7))
        ground = self.ground(contract)
        less = "shown", seen(ONLY_TRUE, seen(is_now(1)), seen(is_now(2)))

        def goes(part: Any) -> Any:
            return "goes", part[1], ()

        # The code, its evidence from that of its parts, the parts, and another result.
        made = [
            (lambda: name("a"), lambda: seen(is_now(1)), (), lambda: seen(is_now(2))),
            (lambda: name("b"), lambda: seen(is_now(3), seen(is_now(3), one[1], two[1])), (),
             lambda: seen(is_now(3), seen(is_now(3), one[1], one[1]))),
            (lambda x, y: ("let", "c", x[0], y[0]), lambda x, y: seen(is_now(2), x[1], y[1]), (one, two),
             lambda x, y: seen(is_now(1), x[1], y[1])),
            (lambda x, y: ("seq", (x[0], y[0])), lambda x, y: seen(is_now(2), x[1], y[1]), (one, two),
             lambda x, y: seen(is_now(1), x[1], y[1])),
            (lambda x, y: op("add", x[0], y[0]), lambda x, y: seen(is_now(3), x[1], y[1]), (one, two),
             lambda x, y: seen(is_now(2), x[1], y[1])),
            (lambda x, y: op("tuple", x[0], y[0]), lambda x, y: seen(pair, x[1], y[1]), (one, two),
             lambda x, y: seen((("list", (2, (), (is_now(2), is_now(1)))),), x[1], y[1])),
            (lambda x: ("gives", is_now(5), (x[0],)), lambda x: seen(is_now(5), x[1]), (one,), lambda x: seen(is_now(4), x[1])),
            (lambda x: ("kept", (("range", 1, 5),), x[0]), lambda x: seen(is_now(1), x[1]), (one,), lambda x: seen(is_now(5), x[1])),
            (lambda x: ("fails", (x[0],)), lambda x: seen((), x[1]), (one,), None),
            (lambda x, y, z: ("if", x[0], y[0], z[0]), lambda x, y, z: ("branch", (("range", 1, 2),), x[1], goes(y), goes(z)),
             (both, one, two), lambda x, y, z: ("branch", is_now(1), x[1], goes(y), goes(z))),
            (lambda x, y: ("call", g, (x[0], y[0])), lambda x, y: ("calls", is_now(7), (False, False), less, ("open",), (x[1], y[1])),
             (one, two), lambda x, y: ("calls", is_now(8), (False, False), less, ("open",), (x[1], y[1]))),
            (lambda x: ("call", free, (x[0],)), lambda x: ("calls", ANYTHING, (False,), ("open",), ("open",), (x[1],)), (one,),
             lambda x: ("calls", is_now(1), (False,), ("open",), ("open",), (x[1],))),
        ]
        right = [(code(*parts), found(*parts)) for code, found, parts, _ in made]

        for (code, found, parts, other), (node, evidence) in zip(made, right):
            with self.subTest(node=node):
                self.assertTrue(self.check(node, evidence, names, ground=ground))

                # Any shape is true for code without a value.
                for _, strange in right if node[0] != "fails" else ():
                    if strange[0] != evidence[0] or len(strange[-1]) != len(evidence[-1]):
                        self.assertFalse(self.check(node, strange, names, ground=ground), strange)

                if other is not None:
                    self.assertFalse(self.check(node, other(*parts), names, ground=ground))

                for at in range(len(parts)):
                    changed = [*parts[:at], (parts[at][0], no[1] if parts[at] is one else one[1]), *parts[at + 1:]]
                    self.assertFalse(self.check(node, found(*changed), names, ground=ground), at)

                if isinstance(evidence[-1], tuple) and parts and evidence[0] != "branch":
                    self.assertFalse(self.check(node, (*evidence[:-1], evidence[-1][:-1]), names, ground=ground))

        self.assertFalse(self.check(("seq", ()), seen(()), names))
        self.assertFalse(self.check(("kept", (("range", 1, 5),), value(1)), seen(is_now(2), no[1]), names))
        self.assertFalse(self.check(name("b"), seen(is_now(4), right[1][1][2][0]), names))
        self.assertFalse(self.check(value(1), ("end", no[1], False, ("open",)), names, tail=True))
        self.assertTrue(self.check(*right[2], names))
        self.assertFalse(self.check(*right[2], names, EMPTY))  # a condition has no `let`

        # The claims of a call.
        call, (_, out, open_, needed, _, parts) = right[10]

        for changed in (
                ("calls", out, open_, ("shown", seen(ONLY_TRUE, seen(is_now(0)), seen(is_now(2)))), ("open",), parts),
                ("calls", out, (False,), needed, ("open",), parts), ("calls", out, (), needed, ("open",), parts)):
            self.assertFalse(self.check(call, changed, names, ground=ground))

        for args, open_, answer in (((two, two), (False, False), False), ((two, two), (True, False), True), ((two, two), (False, True), False)):
            found = "calls", out, open_, ("open",), ("open",), tuple(part for _, part in args)
            self.assertEqual(answer, self.check(("call", g, tuple(code for code, _ in args)), found, names, ground=ground), open_)

        short = (*contract[:2], contract[2][:1], *contract[3:])
        self.assertFalse(self.check(*right[10], names, ground=self.ground(short)))

    def test_reasons(self) -> None:
        """Why a condition has one answer, or a name its new shape."""

        names = bound(EMPTY, a=((("range", 0, 2),), None), b=1)
        low, high = (("range", 0, 1),), is_now(2)
        less = op("lt", name("a"), value(3))

        def shown(union: Any, answer: Any = ONLY_TRUE, limit: int = 3) -> Any:
            return "shown", seen(answer, seen(union), seen(is_now(limit)))

        def cases(unions: Any, proofs: Any, of: str = "a") -> Any:
            return "cases", of, False, WHOLE, unions, proofs

        whole = (("range", 0, 2),)

        for answer, proof, wanted, of, shape in (
                (True, shown(whole), True, None, None), (False, shown(whole), False, None, None), (False, shown(whole, (FALSE,)), False, None, None),
                (False, shown(whole, (TRUE, FALSE)), True, None, None), (False, ("open",), True, None, None),
                (False, ("stays",), True, None, None), (True, ("stays",), True, "a", whole), (True, ("stays",), True, "b", low),
                (False, ("stays",), True, "a", low), (False, ("stays",), True, "nobody", whole),
                (True, cases((whole,), (shown(whole),)), True, None, None), (False, cases((low,), (shown(low),)), True, None, None),
                (False, cases((whole,), ()), True, None, None), (False, cases((whole, whole), (shown(whole), ("open",))), True, None, None),
                (False, cases((whole, whole), (("open",), shown(whole))), True, None, None),
                (False, cases((whole, whole), (shown(whole),)), True, None, None), (False, cases((whole,), (shown(whole),), "nobody"), True, None, None),
                (False, cases((), ()), True, None, None)):
            found = self.ask("proven", less, wanted, False, proof, of, shape, names, SAME, self.ground(), 200)
            self.assertEqual(answer, found, (proof, wanted, of, shape))

        # A way through an `if` that is never taken, and one in which a name has a smaller shape.
        ask, one = op("lt", name("a"), value(2)), seen((TRUE, FALSE), seen(whole), seen(is_now(2)))
        never = cases((low, high), (shown(low, limit=2), shown(high, (FALSE,), 2)))
        split = lambda yes: ("cases", "a", False, WHOLE, (whole,), (yes,))

        for answer, cond, yes, no in (
                (True, one, ("goes", seen(whole), ()), ("goes", seen(whole), ())),
                (False, one, ("goes", seen(low), ()), ("goes", seen(whole), ())), (False, one, ("goes", seen(whole), ()), ("goes", seen(high), ())),
                (False, one, ("never", ("open",)), ("goes", seen(whole), ())), (False, one, ("goes", seen(whole), ()), ("never", never)),
                (False, one, ("goes", seen(low), (("a", low, ("open",)),)), ("goes", seen(whole), ())),
                (False, one, ("goes", seen(low), (("a", low, ("stays",)),)), ("goes", seen(whole), ())),
                (False, one, ("goes", seen(low), (("a", low, split(shown(whole, (FALSE,), 2))),)), ("goes", seen(whole), ()))):
            found = "branch", whole, cond, yes, no
            self.assertEqual(answer, self.check(("if", ask, name("a"), name("a")), found, names), (yes, no))

    def test_when_a_condition_has_a_value(self) -> None:
        both, any_ = (TRUE, FALSE), ANYTHING
        a, good, stops = name("a"), ("gives", both, ()), ("gives", both, (("fails", ()),))
        yes, maybe = seen(both), ("goes", seen(both), ())

        def total(node: Any, found: Any) -> bool:
            return self.ask("is_total", node, found, (EVERYTHING,), 99)

        for answer, parts in ((True, (good, good, good)), (False, (stops, good, good)), (False, (good, stops, good)), (False, (good, good, stops))):
            self.assertEqual(answer, total(("if", *parts), ("branch", both, yes, maybe, maybe)), parts)
            self.assertEqual(answer or parts[2] is stops, total(op("eq", *parts[:2]), seen(both, yes, yes)))

        # A way that is not taken can stop.
        self.assertTrue(total(("if", good, stops, good), ("branch", both, seen((FALSE,)), maybe, maybe)))
        self.assertTrue(total(("if", good, good, stops), ("branch", both, seen(ONLY_TRUE), maybe, maybe)))
        self.assertFalse(total(op("eq", a, a), seen(both, yes)))
        number, listed = (("range", None, None),), (("list", (None, any_, (any_,))),)
        types = EVERYTHING, listed

        for answer, kind, *parts in (
                (True, "len", listed), (True, "len", (("kind", "map"),)), (False, "len", number), (False, "len", any_), (False, "power", listed),
                (True, "add", number, number), (False, "add", number, any_), (False, "add", any_, number), (True, "lt", number, number),
                (True, "concat", listed, listed), (False, "concat", any_, listed), (False, "concat", listed, any_),
                (True, "item", listed, is_now(0)), (False, "item", listed, is_now(1)), (False, "item", listed, number), (False, "item", any_, is_now(0)),
                (True, "item", (("name", 1),), is_now(0)), (False, "item", (("name", 1),), is_now(1)), (False, "item", (("name", 7),), is_now(0)),
                (False, "item", listed * 2, is_now(0)), (False, "item", listed, is_now(0), is_now(0)),
                (False, "slice", number, number, number), (True, "eq", any_, any_), (True, "tuple", any_), (True, "inspect", any_)):
            self.assertEqual(answer, self.ask("has_value", kind, tuple(map(seen, parts)), types, 99), (kind, parts))

    def test_no_steps_left(self) -> None:
        """Each rule gives the careful answer, whatever it is asked about."""

        number, nothing, code = is_now(1), seen(()), value(1)
        listed = (None, ANYTHING, ())
        samples = {
            "Union": (), "Shape": ("list", listed), "Types": (), "Items": listed, "Change": ("put", (0,), number[0]), "Split": WHOLE,
            "Path": (0,), "Code": code, "Codes": (code,), "Env": EMPTY, "Seen": nothing, "Parts": (nothing,), "Way": ("goes", nothing, ()),
            "Lessons": (), "Proof": ("open",), "Ground": self.ground(), "Contract": self.ground()[2], "": "a", "str": "eq", "bool": True,
            "int": 0}
        careful = {"may_equal": True, "equals_some": True, "may_meet": True, "lists_meet": True, "items_meet": True,
                   "origin": code, "at_end": ANYTHING}
        asked = 0

        for name_, types in functions_with_steps():
            with self.subTest(name=name_):
                args = [samples[one.split(" ")[0]] for one in types[:-1]]
                self.assertEqual(careful.get(name_, False), plain(canonicalize(self.ask(name_, *args, 0))))
                asked += 1

        self.assertGreater(asked, 40)

    def test_a_local_name_like_the_result(self) -> None:
        """`result` in a guarantee is the value of the function, also if the code has a local name `result`."""

        code = op("sub", value(9), name("result"))
        names = bound(EMPTY, result=5)
        inner = seen(is_now(4), seen(is_now(9)), seen(is_now(5)))

        for number, again, answer in ((4, inner, True), (5, seen(is_now(5), seen(is_now(9)), seen(is_now(4))), False)):
            ground = self.ground(guarantees=op("eq", name("result"), value(number)))
            shown = "shown", seen(ONLY_TRUE, seen(is_now(number), again), seen(is_now(number)))
            self.assertEqual(answer, self.check(code, ("end", inner, False, shown), names, ground=ground, tail=True))

    def test_a_result_without_an_end(self) -> None:
        names = bound(EMPTY, a=1)
        call = ("call", EntityID("g"), ()), ("calls", ANYTHING, (), ("open",), ("open",), ())
        one = value(1), seen(is_now(1))

        for node, found in (
                one, (name("a"), seen(is_now(1))), call, (op("tuple"), seen((("list", (0, (), ())),))),
                (("kept", ANYTHING, value(1)), seen(is_now(1), seen(is_now(1)))),
                (("seq", (one[0],)), seen(is_now(1), one[1])), (("let", "b", one[0], one[0]), seen(is_now(1), one[1], one[1])),
                (("if", ("gives", (TRUE, FALSE), ()), one[0], one[0]),
                 ("branch", is_now(1), seen((TRUE, FALSE)), ("goes", one[1], ()), ("goes", one[1], ())))):
            with self.subTest(node=node):
                self.assertTrue(self.check(node, found, names))
                self.assertFalse(self.check(node, found, names, tail=True))
                self.assertTrue(self.check(node, ("end", found, False, ("open",)), names, tail=True))
                self.assertFalse(self.check(node, ("end", found, False, ("open",)), names))

        self.assertFalse(self.check(one[0], ("end", one[1], False, ("open",)), ground=self.ground(result=is_now(2)), tail=True))

    def requires(self, condition: Any, found: Any, **names: Any) -> bool:
        return self.ask("kept", condition, ("shown", found), bound(EMPTY, **names), SAME, self.ground(), 200)

    def test_a_condition_without_a_value(self) -> None:
        """A condition holds only if it has a value."""

        mixed = (("range", 0, 0), ("text", "x")), None
        less = op("lt", name("a"), value(1))
        found = seen(ONLY_TRUE, seen(mixed[0]), seen(is_now(1)))
        self.assertFalse(self.requires(less, found, a=mixed))
        self.assertTrue(self.requires(less, seen(ONLY_TRUE, seen(is_now(0)), seen(is_now(1))), a=0))

        # It certainly does not have the other answer.
        self.assertTrue(self.ask("proven", less, True, False, ("shown", found), None, None, bound(EMPTY, a=mixed), SAME, self.ground(), 200))

        yes = "gives", ONLY_TRUE, ()
        ways = ("goes", seen(ONLY_TRUE), ()),
        both = "if", name("a"), yes, yes

        for union, answer in (((TRUE, FALSE), True), (is_now(3), False), ((TRUE, ("range", 3, 3)), False)):
            self.assertEqual(answer, self.requires(both, ("branch", ONLY_TRUE, seen(union), *ways * 2), a=(union, None)), union)

        stops = "gives", ONLY_TRUE, (("fails", ()),)
        self.assertTrue(self.requires(yes, seen(ONLY_TRUE)))
        self.assertFalse(self.requires(stops, seen(ONLY_TRUE, seen(()))))

    def call(self, params: Any, requires: Any, args: Any, parts: Any, proof: Any, names: Any, out: Any = ANYTHING) -> bool:
        contract = EntityID("g"), params, (ANYTHING,) * len(params), ANYTHING, requires, None
        found = "calls", out, (False,) * len(args), proof, ("open",), parts
        return self.check(("call", EntityID("g"), args), found, names, ground=self.ground(contract))

    def test_the_number_of_arguments(self) -> None:
        for count in range(4):
            self.assertEqual(count == 2, self.call(("a", "b"), None, (value(1),) * count, (seen(is_now(1)),) * count, ("open",), EMPTY))

    def test_the_names_of_the_callee_and_of_the_caller(self) -> None:
        """The caller calls `g(b + 1, 5)`. The second parameter of `g` has the name `b` too."""

        names, args = bound(EMPTY, b=0, c=7), (op("add", name("b"), value(1)), value(5))

        for of_b, answer in ((0, True), (5, False)):
            first = seen(is_now(of_b + 1), seen(is_now(of_b)), seen(is_now(1)))
            condition = op("eq", name("a"), value(of_b + 1))
            shown = "shown", seen(ONLY_TRUE, seen(is_now(of_b + 1), first), seen(is_now(of_b + 1)))
            parts = seen(is_now(1), seen(is_now(0)), seen(is_now(1))), seen(is_now(5))

            # A case of a name of the caller leaves the other names as they are.
            far = "cases", "c", True, WHOLE, (is_now(7),), (shown,)

            for proof in (shown, far):
                with self.subTest(of_b=of_b, proof=proof[0]):
                    self.assertEqual(answer, self.call(("a", "b"), condition, args, parts, proof, names))

    def test_a_name_again_in_the_value_of_another(self) -> None:
        """`let b = (let c = a; c)` and then `let c = 5`: the code of b is worked out again where c is known."""

        code = "let", "c", name("a"), name("c")
        names = bound(EMPTY, a=1, b=(is_now(1), code), c=5)

        for number in (1, 5, 8):
            again = seen(is_now(number), seen(is_now(1)), seen(is_now(number)))
            self.assertEqual(number == 1, self.check(name("b"), seen(is_now(number), again), names))

    def test_the_length_of_another_value(self) -> None:
        """The same code twice has the same value only if it is a place."""

        several = ("list", (None, ANYTHING, (ANYTHING, ANYTHING))),
        read = "gives", several, ()
        listed = bound(EMPTY, a=(several, None), i=(INT_FROM_0, None))
        pairs = ("list", (None, several, ())),
        known = bound(listed, p=(pairs, None))

        for whole, answer in (
                (name("a"), True), (read, False), (op("item", name("p"), value(0)), True), (op("item", name("p"), name("i")), False),
                (op("item", name("p"), ("gives", INT_FROM_0, ())), False)):
            codes = whole, value(0), op("len", whole)
            parts = seen(several), seen(is_now(0)), seen(INT_FROM_0)
            self.assertEqual(answer, self.ask("operation_in", "slice", codes, parts, several, known, (EVERYTHING,), 99), whole)

    def test_what_is_a_place(self) -> None:
        """A place has the same value each time. A number that is read from a cell, or a length of something else, has not."""

        a, read = name("a"), ("gives", ANYTHING, ())

        for node, answer in (
                (a, True), (read, False), (value(1), False), (("fails", ()), False),
                (op("len", a), True), (op("len", read), False), (op("len"), False), (op("len", a, a), False), (op("inspect", a), False),
                (op("item", a, value(0)), True), (op("item", op("item", a, value(0)), value(1)), True), (op("len", op("item", a, value(0))), True),
                (op("item", read, value(0)), False), (op("item", a, a), False), (op("item", a), False), (op("item", a, value(0), a), False),
                (op("item", a, ("gives", INT_FROM_0, ())), False), (op("item", a, ("gives", is_now(0), (read,))), False),
                (op("concat", a, value(0)), False), (op("eq", a, value(0)), False)):
            self.assertEqual(answer, self.ask("is_place", node, 99), node)

        for stop, answer in (
                (op("len", a), True), (op("len", name("b")), False), (op("len"), False), (op("len", a, a), False), (op("inspect", a), False),
                (op("item", a, value(0)), False), (a, False), (value(3), False), (read, False)):
            self.assertEqual(answer, self.ask("is_length", stop, a, EMPTY, 99), stop)

        # Names stand for places, but not for other values.
        for meaning, answer in ((op("len", a), True), (None, False), (op("add", op("len", a), value(0)), False)):
            self.assertEqual(answer, self.ask("is_length", name("n"), a, bound(EMPTY, n=(INT_FROM_0, meaning)), 99), meaning)

    def test_lists_that_are_joined(self) -> None:
        number, text, other = is_now(1), (("text", "a"),), (("text", "b"),)
        longer, closed = (None, number, (number,)), (1, (), (text,))
        several = number + text

        for answer, a, b, big in (
                (True, longer, closed, (None, several, (number,))),
                (False, longer, closed, (None, several, (number, text))),  # the second item can be a number
                (False, longer, closed, (None, several, (number, several, text))),
                (False, longer, closed, (None, number, (number,))), (False, longer, closed, (None, number + other, (number,))),
                (False, longer, closed, (5, several, (number,))),
                (True, closed, closed, (2, (), (text, text))), (False, closed, closed, (2, (), (text, other))),
                (False, closed, closed, (3, several, (text, text, text))), (False, closed, closed, (1, (), (text,)))):
            parts = seen((("list", a),)), seen((("list", b),))
            self.assertEqual(answer, self.ask("operation_in", "concat", (), parts, (("list", big),), EMPTY, (EVERYTHING,), 99), (a, b, big))

    def test_parts_of_a_list(self) -> None:
        one, two, three, text = is_now(1), is_now(2), is_now(3), (("text", "a"),)
        closed, longer = (3, (), (one, two, three)), (None, text, (one, two, three))
        numbers, several = (("range", 1, 3),), (("range", 1, 3), *text)
        some = ("range", 0, 2),  # not one number
        end = None

        for answer, whole, first, last, out in (
                # from a number to a number
                (True, closed, one, three, (2, (), (two, three))), (False, closed, one, three, (2, (), (one, three))),
                (False, closed, one, three, (2, (), (two, one))), (False, closed, one, three, (2, (), (two, three, text))),
                (False, closed, one, three, (1, numbers, ())), (True, closed, one, two, (1, (), (two,))),
                (False, closed, one, two, (1, (), (three,))), (True, longer, two, is_now(5), (3, (), (three, text, text))),
                (False, longer, two, is_now(5), (3, (), (three, text, one))), (True, closed, two, two, (0, (), ())),
                (True, closed, one, is_now(4), (0, (), ())),  # there is no such slice
                (True, closed, two, one, (0, (), ())), (False, longer, one, is_now(4), (0, (), ())),
                # to the end
                (True, closed, one, end, (2, (), (two, three))), (False, closed, one, end, (2, (), (one, three))),
                (False, closed, one, end, (2, (), (two, one))), (False, closed, one, end, (1, numbers, (two,))),
                (False, closed, one, end, (2, numbers, (two, three, three))), (False, closed, one, end, (None, two, ())),
                (True, closed, one, end, (None, numbers, ())), (True, longer, one, end, (None, text, (two, three))),
                (False, longer, one, end, (None, one, (two, three))), (False, longer, one, end, (None, several, (two, three, text))),
                (False, longer, one, end, (2, text, (two, three))), (True, closed, is_now(4), end, (0, (), ())),
                # from a number that may be negative
                (True, closed, is_now(-1), three, (0, (), ())), (False, closed, (*is_now(-1), *one), three, (0, (), ())),
                (False, closed, (("range", None, 1),), three, (0, (), ())),
                # from or to somewhere
                (True, closed, some, three, (3, numbers, ())), (False, closed, some, three, (3, two, ())),
                (False, closed, some, three, (2, numbers, ())), (False, closed, some, three, (3, numbers, (numbers,))),
                (True, longer, one, some, (None, several, ())), (False, longer, one, some, (None, numbers, ())),
                (True, longer, some, end, (None, several, ())), (False, longer, some, end, (None, numbers, ()))):
            names = bound(EMPTY, a=((("list", whole),), None))
            codes = name("a"), value(0), op("len", name("a")) if last is end else value(0)
            parts = seen((("list", whole),)), seen(first), seen(last or INT_FROM_0)
            found = self.ask("operation_in", "slice", codes, parts, (("list", out),), names, (EVERYTHING,), 99)
            self.assertEqual(answer, found, (whole, first, last, out))

    def test_parts_of_what_is_no_known_list(self) -> None:
        """Each shape of the value counts, also one behind the name of a type."""

        number, any_list = (("range", None, None),), ("list", (None, ANYTHING, ()))
        listed, texts = ("list", (None, number, ())), ("list", (None, (("text", "a"),), ()))
        types = EVERYTHING, (listed,), (("name", 1), texts)

        for answer, whole, out in (
                (True, (("name", 1),), (listed,)), (False, (("name", 1),), (texts,)), (False, (("name", 1), texts), (listed,)),
                (False, (("name", 2),), (listed,)), (True, (("name", 2),), (listed, texts)), (False, (("name", 3),), (listed,)),
                (False, (("name", 3),), ANYTHING), (False, (listed, texts), (listed,)), (False, (texts, listed), (listed,)),
                (False, ANYTHING, (any_list,)), (True, ANYTHING, ANYTHING),
                (True, (("kind", "str"),), (("kind", "str"),)), (False, (("kind", "str"),), (any_list,)),
                (False, (("text", "ab"),), (("text", "ab"),)), (False, (("kind", "str"), ("kind", "bytes")), (("kind", "str"),)),
                (False, (("kind", "bytes"), ("kind", "str")), (("kind", "str"),)),
                (True, (("kind", "map"),), (any_list,)), (False, (("kind", "map"),), (listed,)),
                (False, (("kind", "map"), ("kind", "str")), (any_list,)), (False, (("kind", "map"), listed), (texts, ("kind", "map"))),
                (True, (("range", 0, 1),), ()), (False, (("range", 0, 1), listed), ())):
            parts = seen(whole), seen(is_now(1)), seen(is_now(2))
            self.assertEqual(answer, self.ask("operation_in", "slice", (value(0),) * 3, parts, out, EMPTY, types, 99), (whole, out))

        one = is_now(1)

        for answer, list_, first, last in (
                (True, (3, (), (one,) * 3), 1, 3), (False, (3, (), (one,) * 3), 1, 4), (False, (None, one, ()), 2, 1), (True, (None, one, ()), 1, 9),
                (False, (3, (), (one,) * 3), 4, "end"), (True, (3, (), (one,) * 3), 3, "end"), (True, (3, (), (one,) * 3), None, 9),
                (True, (3, (), (one,) * 3), 9, None)):
            self.assertEqual(answer, self.ask("can_cut", list_, first, last), (list_, first, last))

    def test_a_length_from_around_a_call(self) -> None:
        """The caller calls `g(x, len(y))`, and the parameters of `g` are `y` and `n`. Then `n` is not the length of `y` in `g`."""

        several = ("list", (None, ANYTHING, (ANYTHING, ANYTHING))),
        names = bound(EMPTY, x=(several, None), y=(ANYTHING, None))
        inner = bound(EMPTY, y=(several, name("x")), n=(INT_FROM_0, op("len", name("y"))))
        code = op("slice", name("y"), value(0), name("n"))
        parts = seen(several), seen(is_now(0)), seen(INT_FROM_0)
        self.assertFalse(self.check(code, seen(several, *parts), inner, names))
        self.assertTrue(self.check(code, seen((("list", (None, ANYTHING, ())),), *parts), inner, names))
        self.assertTrue(self.check(code, seen(several, *parts), bound(EMPTY, y=(several, None), n=(INT_FROM_0, op("len", name("y"))))))

    def test_shapes_that_are_not_compared(self) -> None:
        one, two = (("range", 0, 1),), (("range", 0, 1), ("range", 5, 6))
        text, number = (("text", "a"),), (("range", None, None),)

        for answer, name_, *args in (
                (False, "both_in", (("range", 0, 9),), two, one), (True, "both_in", (("range", 0, 9),), two, two),
                (False, "both_in", (("range", 0, 9),), (("range", -5, 3), ("range", 5, 6)), (("range", 0, 3),)),
                (False, "changed", two, two, ("put", (0,), ("text", "a")), 0),
                (False, "numbers_in", "power", one[0], one[0], ANYTHING),
                (True, "items_in", (1, text, (number,)), 0, 3, number), (False, "items_in", (2, text, (number,)), 0, 3, number)):
            more = (0,) if name_ in ("both_in", "items_in") else ()
            self.assertEqual(answer, self.ask(name_, *args, (EVERYTHING,), *more, 99), (name_, args))

        # A name of a type is opened to look at the change in it.
        types = EVERYTHING, (("list", (None, number, (number,))),)
        named, change = (("name", 1),), ("put", (0,), ("text", "a"))
        self.assertTrue(self.ask("changed", named, (("list", (None, (*number, *text), ())),), change, 0, types, 99))
        self.assertFalse(self.ask("changed", named, types[1], change, 0, types, 99))
        self.assertFalse(self.ask("changed", (("name", 2),), types[1], change, 0, types, 99))

        made = seen(is_now(1)), seen(text)

        for answer, top, *items in (
                (True, 2, is_now(1), text), (False, 2, text, text), (False, 2, is_now(1), number), (False, 1, is_now(1)),
                (False, None, is_now(1), text, text), (True, None), (False, 1)):
            out = ("list", (top, ANYTHING, tuple(items))),
            self.assertEqual(answer, self.ask("operation_in", "tuple", (), made, out, EMPTY, (EVERYTHING,), 99), out)

        for answer, left, right, out in (
                (True, is_now(1), is_now(1), ONLY_TRUE), (False, is_now(1), is_now(1), (FALSE,)), (True, is_now(1), text, (FALSE,)),
                (False, number, number, ONLY_TRUE), (False, number, number, (FALSE,)), (True, number, number, (TRUE, FALSE))):
            self.assertEqual(answer, self.ask("operation_in", "eq", (), (seen(left), seen(right)), out, EMPTY, (EVERYTHING,), 99), (left, right, out))

        for kind, codes, count in (("add", 2, 0), ("add", 2, 3), ("slice", 2, 3), ("slice", 3, 2), ("slice", 3, 4)):
            args = (value(1),) * codes, (seen(is_now(1)),) * count
            self.assertFalse(self.ask("operation_in", kind, *args, ANYTHING, EMPTY, (EVERYTHING,), 99), (kind, codes, count))

        types = EVERYTHING, is_now(1), text, is_now(1)

        for answer, left, right in ((True, 1, 1), (False, 1, 2), (False, 2, 1), (True, 1, 3)):
            self.assertEqual(answer, self.ask("inside", (("name", left),), (("name", right),), types, 0, 99))

        for answer, one_ in (
                (True, is_now(1)), (False, number), (False, INT_FROM_0), (False, (("range", None, 0),)), (False, ()), (False, two),
                (True, (("list", (1, (), (is_now(1),))),)), (False, (("list", (None, text, (is_now(1),))),)),
                (False, (("list", (2, (), (is_now(1), number))),)), (False, (("list", (2, (), (number, is_now(1)))),))):
            self.assertEqual(answer, self.ask("is_single", one_, 99), one_)

        # The shape of a block is the shape of its last part.
        for node, *parts in ((("seq", (value(1),)),), (("let", "b", value(2), value(1)), seen(is_now(2)))):
            self.assertTrue(self.check(node, seen(is_now(1), *parts, seen(is_now(1)))))
            self.assertFalse(self.check(node, seen(is_now(5), *parts, seen(is_now(1)))))

    def test_the_length_of_what_is_no_list(self) -> None:
        lists = ("list", (2, ANYTHING, ())), ("list", (4, ANYTHING, (ANYTHING,) * 3))
        ways = "lengths", (0,), (2,)
        pair = lambda inner: (("list", (1, (), (inner,))),)
        cases = pair((("list", (2, ANYTHING, ())),)), pair((("list", (None, ANYTHING, (ANYTHING,) * 3)),))

        for answer, inner in ((True, (("list", (None, ANYTHING, ())),)), (False, lists), (False, (("range", 0, 1),))):
            self.assertEqual(answer, self.ask("covers", pair(inner), cases, ways, (EVERYTHING,), 0, 99), inner)

    def test_what_inspect_gives(self) -> None:
        texts = (("text", "int"),)

        for answer, top, items in (
                (True, 2, (texts, is_now(1))), (True, None, (texts,)), (False, 2, (texts, is_now(2))), (False, 1, (texts,)),
                (False, 3, (texts, is_now(1), ANYTHING)), (False, 0, ())):
            out = ("list", (top, ANYTHING, items)),
            self.assertEqual(answer, self.ask("operation_in", "inspect", (), (seen(is_now(1)),), out, EMPTY, (EVERYTHING,), 99), out)


def functions_with_steps() -> Iterator[tuple[str, list[str]]]:
    """The functions of ``shapes.sr`` that first look whether a step is left, with the types of their parameters."""

    for name_, params, body in re.findall(r"^fn (\w+)\((.*?)\) -> .*?:\n(.*?)(?=^\S|\Z)", SOURCE.read_text(encoding="utf-8"), re.M | re.S):
        if re.match(r"(    let .*\n)*    if deep < 1( or .*)?:\n", body):
            yield name_, [one.partition(":")[2].strip() for one in params.split(",")]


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
