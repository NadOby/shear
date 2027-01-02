"""What the host cannot print or nest is ordinary data for a program (GH-383)."""

from __future__ import annotations

import random
import unittest
from typing import Any

from shear import EntityID, Runtime
from shear.canonical import CanonicalNode, canonicalize
from shear.hosted_bootstrap import HostedSession
from shear.lang import LanguageError, _decode, load, run
from shear.syntax import parse

PROGRAM = """
fn power(n, x):
    x if n == 0 else power(n - 1, x * x)

fn compared():
    let a = power(13, 10)
    [[a] == [a], [a] == [a + 1], a == a + 1]

fn kept(x):
    x

fn changed():
    let a = power(13, 10)
    activate(kept = function(["x"], quote(literal(a))))

fn after():
    changed()
    kept(1) == power(13, 10)

fn small(x: int in 0..10) -> int:
    x

fn one(x: 1 | 2) -> int:
    x

fn refused():
    apply(ref(small), [power(13, 10)])

fn not_one():
    apply(ref(one), [power(13, 10)])

fn caught():
    catch(refused())[0]

fn nested(n: int in 0.., l):
    l if n == 0 else nested(n - 1, ["link", l])

fn deeper(n: int in 0..):
    let l = nested(n, 1)
    activate(kept = function(["x"], quote(literal(l))))

fn deep(n: int in 0..):
    deeper(n)
    kept(1) == nested(n, 1)
"""


def routes() -> Any:
    yield "python", lambda name, *args: run(Runtime(load(parse(PROGRAM))), EntityID(name), *args, may_activate=True)

    def hosted(name: str, *args: Any) -> Any:
        session = HostedSession(Runtime(load(parse(PROGRAM))))
        session.prepare()
        return session.run(EntityID(name), *args, may_activate=True)

    yield "hosted", hosted


class LargeDataTests(unittest.TestCase):
    def test_integers_that_the_host_does_not_print(self) -> None:
        for route, call in routes():
            with self.subTest(route):
                self.assertEqual(canonicalize((True, False, False)), canonicalize(call("compared")))
                self.assertIs(True, call("after"))
                self.assertEqual("failed", call("caught"))

                for name, text in (("refused", "x of small needs int in 0..10"), ("not_one", "x of one needs 1 | 2")):
                    with self.assertRaises(LanguageError) as caught:
                        call(name)

                    self.assertIn(text, str(caught.exception))

    def test_wrong_code_with_a_part_that_the_host_does_not_print(self) -> None:
        program = PROGRAM + """
fn built(body):
    let done = catch(activate(kept = function(["x"], body)))
    [done[0], catch(kept(1))[0]]
"""
        large = 10**5000
        deep: Any = 1

        for _ in range(5000):
            deep = [deep]

        runtime = Runtime(load(parse(program)))
        hosted = HostedSession(Runtime(load(parse(program))))
        hosted.prepare()

        for part in (large, deep):
            for code in ((part,), ("let", part, 1, 2), ("read", part), ("write", part, 1), ("ref", part), ("call", part),
                         ("label", part, 1), ("tuple", part), ("raise", part, 1), ("quote", ("unquote", part)), part):
                name = type(part).__name__, code[0] if isinstance(code, tuple) and isinstance(code[0], str) else "other"

                with self.subTest(name):
                    found = [call(EntityID("built"), code, may_activate=True)
                             for call in (lambda *args, **more: run(runtime, *args, **more), hosted.run)]
                    self.assertEqual(canonicalize(found[0]), canonicalize(found[1]))

            # The hosted route refuses such a name before the update (GH-389).
            self.assertEqual(
                canonicalize(("ok", "failed")),
                canonicalize(run(runtime, EntityID("built"), ("arg", part), may_activate=True)))

    def test_an_update_with_a_deep_literal(self) -> None:
        for route, call in routes():
            with self.subTest(route):
                self.assertIs(True, call("deep", 3000))


def decoded(node: Any) -> Any:
    """``_decode`` as its meaning says it, with the stack of the host."""

    if not isinstance(node, CanonicalNode) or node[1] not in ("tuple", "list", "map"):
        return node

    if node[1] == "map":
        return {decoded(key): decoded(part) for key, part in node[2]}

    return (tuple if node[1] == "tuple" else list)(map(decoded, node[2]))


class DecodeTests(unittest.TestCase):
    def value(self, rng: random.Random, levels: int) -> Any:
        if not levels or rng.random() < 0.3:
            return rng.choice((1, True, None, "a", b"a", EntityID("a")))

        parts = [self.value(rng, levels - 1) for _ in range(rng.randrange(4))]
        return rng.choice((tuple, list, lambda found: {(at, ()): part for at, part in enumerate(found)}))(parts)

    def test_random_values(self) -> None:
        rng = random.Random(383)

        for _ in range(3000):
            content = canonicalize(self.value(rng, 5))
            self.assertEqual(repr(decoded(content)), repr(_decode(content)))

    def test_deep_values(self) -> None:
        value: Any = 1

        for _ in range(20_000):
            value = (value,)

        found = _decode(canonicalize(value))

        for _ in range(20_000):
            self.assertIs(tuple, type(found))
            (found,) = found

        self.assertEqual(1, found)


if __name__ == "__main__":
    unittest.main()
