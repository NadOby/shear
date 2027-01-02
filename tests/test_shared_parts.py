"""A part that a value uses in several places is handled once (GH-382).

``doubled(n)`` has n pairs but 2**n places. The tests count calls and not time: if the work follows
the places, twice the depth needs hundreds of times the calls.
"""

from __future__ import annotations

import random
import sys
import unittest
from typing import Any, Callable

from shear import EntityID, Runtime
from shear.canonical import (
    CanonicalNode,
    canonical_digest,
    canonical_equal,
    canonical_serialize,
    canonicalize,
)
from shear.closures import Closure, closure_value
from shear.constraints import ConstraintResult, OneOf
from shear.equality import semantic_equal
from shear.hosted_bootstrap import HostedSession
from shear.lang import LanguageError, load, run
from shear.syntax import parse
from shear.values import Value
from shear import facts

PROGRAM = """
cell held: tuple = []

type T =
    Leaf(n: int)
    Node(a: T, b: T)

fn doubled(n, x):
    x if n == 0 else doubled(n - 1, [x, x])

fn tree(n, x):
    x if n == 0 else tree(n - 1, Node(x, x))

fn same(n):
    let a = doubled(n, 1)
    a == a

fn two(n):
    doubled(n, 1) == doubled(n, 1)

fn differ(n):
    doubled(n, 1) == doubled(n, 2)

fn written(n):
    held = doubled(n, 1)
    len(held)

fn size(t: T) -> int:
    1

fn typed(n):
    apply(ref(size), [tree(n, Leaf(1))])

fn refused(n):
    apply(ref(size), [tree(n, Leaf("a"))])

fn nested(n, f, g):
    if n == 0:
        f
    else:
        nested(n - 1, closure(x) captures(f, g): f(g(x)), closure(x) captures(f, g): g(f(x)))

fn identity(n):
    nested(n, closure(x) captures(): x, closure(x) captures(): x)

fn closures(n):
    identity(n) == identity(n)

fn captured(n):
    let a = doubled(n, 1)
    let f = closure(x) captures(a): a
    held = [f, a]
    let g = held[0]
    [f == g, len(g(1))]
"""

EXPECTED = {
    "same": True, "two": True, "differ": False, "written": 2, "typed": 1, "closures": True, "captured": (True, 2),
}


def work(call: Callable[[], Any]) -> tuple[int, Any]:
    """The number of Python and built-in calls that ``call`` makes, and its result."""

    calls = 0

    def count(frame: Any, event: str, arg: Any) -> None:
        nonlocal calls
        calls += event in ("call", "c_call")

    before = sys.getprofile()
    sys.setprofile(count)

    try:
        result = call()
    finally:
        sys.setprofile(before)

    return calls, result


def doubled(n: int, value: Any) -> Any:
    for _ in range(n):
        value = (value, value)

    return value


class SharedPartsTests(unittest.TestCase):
    def follows_parts(self, make: Callable[[int], Callable[[], Any]]) -> Any:
        make(2)()  # what is prepared only once
        small, _ = work(make(7))
        large, result = work(make(14))
        self.assertLess(large, 4 * small + 200)
        return result

    def test_programs(self) -> None:
        for name, expected in EXPECTED.items():
            with self.subTest(name):
                runtime = Runtime(load(parse(PROGRAM)))
                result = self.follows_parts(lambda n: lambda: run(runtime, EntityID(name), n))
                self.assertEqual(canonicalize(expected), canonicalize(result))

    def test_a_refused_value(self) -> None:
        runtime = Runtime(load(parse(PROGRAM)))

        def refused(n: int) -> str:
            with self.assertRaises(LanguageError) as caught:
                run(runtime, EntityID("refused"), n)

            return str(caught.exception)

        self.assertIn("t of size needs T", self.follows_parts(lambda n: lambda: refused(n)))

    def test_the_hosted_route(self) -> None:
        for name in ("two", "written", "typed"):
            with self.subTest(name):
                session = HostedSession(Runtime(load(parse(PROGRAM))))
                session.prepare()
                result = self.follows_parts(lambda n: lambda: session.run(EntityID(name), n))
                self.assertEqual(result, EXPECTED[name])

    def test_canonical_functions(self) -> None:
        one, other = canonicalize(doubled(14, b"a")), canonicalize(doubled(14, b"a"))
        self.assertIs(one[2][0], one[2][1])
        self.assertTrue(self.follows_parts(lambda n: lambda: canonicalize(doubled(n, [1])) is not None))
        self.assertTrue(self.follows_parts(lambda n: lambda: canonical_equal(
            canonicalize(doubled(n, 1)), canonicalize(doubled(n, 1)))))
        self.assertEqual(canonical_digest(one), canonical_digest(other))
        self.follows_parts(lambda n: lambda: canonical_digest(canonicalize(doubled(n, 1))))
        self.follows_parts(lambda n: lambda: facts.value(doubled(n, 1)))
        self.assertTrue(self.follows_parts(lambda n: lambda: (
            Value(EntityID("a"), doubled(n, 1)) == Value(EntityID("a"), doubled(n, 1)))))
        self.assertNotEqual(Value(EntityID("a"), 1), Value(EntityID("b"), 1))
        self.assertTrue(self.follows_parts(lambda n: lambda: (
            Closure(EntityID("f"), EntityID("f/0"), (), (("y", doubled(n, 1)),))
            == Closure(EntityID("f"), EntityID("f/0"), (), (("y", doubled(n, 1)),)))))
        self.assertTrue(self.follows_parts(lambda n: lambda: semantic_equal(
            Value(EntityID("a"), doubled(n, 1)), Value(EntityID("b"), doubled(n, 1)))))
        self.assertIs(
            self.follows_parts(lambda n: lambda: OneOf((1, 2)).evaluate(doubled(n, 1))),
            ConstraintResult.VIOLATED,
        )

    def test_shared_records_and_lists_stay_shared(self) -> None:
        closure = Closure(EntityID("f"), EntityID("f/0"), ("x",), (("y", 1),))
        for part in (closure, [1], {"a": 1}):
            result = canonicalize((part, [part], {"k": part}))[2]
            self.assertIs(result[0], result[1][2][0])
            self.assertIs(result[0], result[2][2][0][1])

    def test_captures_that_share_stay_shared(self) -> None:
        part = doubled(3, 1)
        closure = Closure(EntityID("f"), EntityID("f/0"), ("x",), (("y", part), ("z", part)))
        self.assertIs(closure.captures[0][1], closure.captures[1][1])
        read = closure_value(canonicalize(closure))
        self.assertEqual(read, closure)
        self.assertIs(read.captures[0][1], closure.captures[0][1])

    def test_a_node_without_captures_to_read_is_no_closure(self) -> None:
        owner, body, params, captures = Closure(EntityID("f"), EntityID("f/0"), (), ()).canonical_node()[2]
        self.assertIsNotNone(closure_value(CanonicalNode(("__type__", "closure", (owner, body, params, captures)))))

        for wrong in (None, canonicalize(("y",)), canonicalize((("y",),)), canonicalize([("y", 1), 2])):
            with self.subTest(wrong):
                node = CanonicalNode(("__type__", "closure", (owner, body, params, wrong)))
                self.assertIsNone(closure_value(node))


    def test_a_node_of_a_host_with_other_containers_is_read_as_before(self) -> None:
        pair = ("y", (1, 2))
        closure = Closure(EntityID("f"), EntityID("f/0"), ("x",), (pair,))
        owner, body, params, captures = closure.canonical_node()[2]

        for names in (params, canonicalize(["x"]), canonicalize({"x": 1}), ("x",)):
            for held in (captures, canonicalize([pair]), canonicalize({pair: 0}), (pair,)):
                with self.subTest(names=names, held=held):
                    node = CanonicalNode(("__type__", "closure", (owner, body, names, held)))
                    self.assertEqual(closure, closure_value(node))


def random_value(rng: random.Random, made: list[Any]) -> Any:
    choice = rng.randrange(9)

    if choice < 3 and made:
        return rng.choice(made)

    if choice < 5:
        return rng.choice((0, 1, True, False, None, "", "a", b"", b"a", "1", EntityID("a")))

    parts = [random_value(rng, made) for _ in range(rng.randrange(3))]
    value = rng.choice((tuple, list, lambda found: dict(enumerate(found))))(parts)
    made.append(value)
    return value


class ComparisonTests(unittest.TestCase):
    """The comparison and the digest say the same as the canonical bytes."""

    def test_random_values_that_share_parts(self) -> None:
        rng = random.Random(382)
        seen = {True: 0, False: 0}

        for _ in range(3000):
            made: list[Any] = []
            one, other = (canonicalize(random_value(rng, made)) for _ in range(2))

            for left, right in ((one, other), (canonicalize((one, other)), canonicalize((other, one)))):
                expected = canonical_serialize(left) == canonical_serialize(right)
                seen[expected] += 1
                self.assertIs(canonical_equal(left, right), expected)
                self.assertIs(canonical_digest(left) == canonical_digest(right), expected)

        self.assertGreater(min(seen.values()), 500)

    def test_one_part_against_several(self) -> None:
        a, b = canonicalize((1, 2)), canonicalize((1, 2))
        c = canonicalize((1, 3))
        self.assertTrue(canonical_equal(canonicalize((a, a, b)), canonicalize((b, a, a))))
        for left, right in (((a, a), (b, c)), ((a, a), (c, b)), ((a, b, a), (b, a, c)), ((a, c), (c, a))):
            self.assertFalse(canonical_equal(canonicalize(left), canonicalize(right)))
            self.assertFalse(canonical_equal(canonicalize(right), canonicalize(left)))

    def test_kinds_are_different(self) -> None:
        values = [0, False, None, "", b"", (), [], {}, "0", 1, True, (1,), [1], (True,)]
        for at, left in enumerate(values):
            for to, right in enumerate(values):
                left_, right_ = canonicalize(left), canonicalize(right)
                self.assertIs(canonical_equal(left_, right_), at == to, (left, right))

    def test_a_kind_of_integer_that_the_host_made(self) -> None:
        class Number(int):
            pass

        self.assertTrue(canonical_equal(canonicalize((Number(1),)), canonicalize((1,))))
        self.assertIs(canonical_equal(canonicalize((Number(1),)), canonicalize((2,))), False)

    def test_numbers_that_the_host_does_not_print(self) -> None:
        self.assertFalse(canonical_equal(canonicalize(("\ud800",)), canonicalize(("\ud801",))))
        large = 10**5000
        self.assertTrue(canonical_equal(canonicalize((large,)), canonicalize((10**5000,))))
        self.assertFalse(canonical_equal(canonicalize((large,)), canonicalize((large + 1,))))


if __name__ == "__main__":
    unittest.main()
