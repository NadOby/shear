"""Features that work alone, used together (GH-385, from the questions in docs/questions.md)."""

from __future__ import annotations

import itertools
import sys
import unittest
from collections.abc import Iterator
from typing import Any

from shear import EntityID, Runtime, canonicalize
from shear.bytecode import lower
from shear.examples._support import program
from shear.examples import EXAMPLES
from shear.hosted_bootstrap import AdmissionRejected, HostedSession
from shear.hosted_bootstrap.descriptors import SUPPORTED_KINDS, decode_chunk, describe
from shear.hosted_bootstrap.seed import compiler_program
from shear.hosted_bootstrap.validation import validate_chunk
from shear.lang import Function, LanguageError, _shown, load, run
from shear.relations import relation_of
from shear.runtime import ActivationRejected
from shear.state import State
from shear.syntax import parse, parse_files, render_program

UPDATES = """cell count: int in 0.. = 0

fn step(n: int) -> int:
    n

fn loop(n: int in 0.., sum: int, triple: bool) -> int:
    if n == 0:
        sum
    else:
        let done = (activate(step = fn(n): n * 3)) if triple else (activate(step = fn(n): n * 2))
        count += 1
        loop(n - 1, sum + step(n), triple == false)

fn own_code():
    let found = code(itself)
    function(found[0], found[1])

fn itself(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        let done = catch(activate(itself = own_code()))
        count += (1 if done[0] == "ok" else 0)
        1 + itself(n - 1)

fn waiting(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        let done = catch(activate(step = fn(n): n * 3))
        count += (1 if done[0] == "ok" else 0)
        step(n) + waiting(n - 1)

fn replaced(n: int in 0..):
    if n == 0:
        activate(replaced = fn(n): 1000)
        replaced(0)
    else:
        n + replaced(n - 1)

fn change_and_fail():
    activate(step = fn(n): n * 5)
    count += 1
    raise("no", step(1))

fn after_failure():
    let found = catch(change_and_fail())
    [found[0], step(2), count]

fn down(n: int in 0..):
    count += 1
    if n == 0:
        raise("end", count)
    else:
        1 + down(n - 1)

fn counted(n: int in 0..):
    let found = catch(down(n))
    [found[0], count]
"""

FILES = [
    ("a.sr", "type Expr =\n    Num(n: int)\n    Use(call: Call)\n\nfn value(e: Expr) -> int:\n    match e:\n"
             "        Num:\n            e.n\n        Use:\n            called(e.call)\n"),
    ("b.sr", "record Call(args: Args)\n\nfn called(c: Call) -> int:\n    total(c.args)\n"),
    ("c.sr", "record Args(first: Expr, more: More)\n\nfn total(a: Args) -> int:\n    value(a.first) + rest(a.more)\n"),
    ("d.sr", "type More =\n    Last\n    Next(args: Args)\n\nfn rest(m: More) -> int:\n    match m:\n"
             "        Last:\n            0\n        Next:\n            total(m.args)\n\n"
             "fn start():\n    value(Use(Call(Args(Num(1), Next(Args(Use(Call(Args(Num(2), Last))), Last))))))\n"),
]

QUOTED = """cell `the count`: int = 1

fn `add one`(`a number`):
    `a number` + `the count`

fn `if`(x):
    `add one`(x)

fn start():
    let `a b` = `if`(1)
    `a b` + `if`(`a b`)
"""


BUILT = """fn id(x):
    x

fn made(body):
    let done = catch(activate(id = function(["x"], body)))
    [done[0], catch(id(1))]
"""


def both(state: State, name: str, *args: Any) -> list[tuple[Any, Any]]:
    """The result and the cells on the Python machine and on the hosted route."""

    found = []

    for hosted in (False, True):
        runtime = Runtime(state)

        if hosted:
            session = HostedSession(runtime)
            session.prepare()
            result = session.run(EntityID(name), *args, may_activate=True)
        else:
            result = run(runtime, EntityID(name), *args, may_activate=True)

        count = EntityID("count")
        found.append((result, runtime.read(count) if state.contains(count) else None))

    return found


class UpdatesTogether(unittest.TestCase):
    def check(self, name: str, args: tuple[Any, ...], result: Any, count: int) -> None:
        self.assertEqual([(result, count)] * 2, both(load(parse(UPDATES)), name, *args))

    def test_a_loop_activates_in_every_round(self) -> None:
        # Every round installs other code than the one before, so the sum shows each update.
        self.check("loop", (5, 0, True), 5 * 3 + 4 * 2 + 3 * 3 + 2 * 2 + 1 * 3, 5)

    def test_a_waiting_call_holds_the_version_before(self) -> None:
        self.check("waiting", (4,), 30, 1)
        self.check("itself", (4,), 4, 1)

        runtime = Runtime(load(parse(
            "fn step(n):\n    n\n\nfn f(n):\n    if n == 0:\n        0\n    else:\n"
            "        let done = activate(step = fn(n): n)\n        1 + f(n - 1)\n")))

        with self.assertRaises(ActivationRejected):
            run(runtime, EntityID("f"), 2, may_activate=True)

        # Nothing waits any more, so the next run can activate again.
        self.assertEqual(1, run(runtime, EntityID("f"), 1, may_activate=True))

    def test_a_function_replaces_itself_while_calls_of_it_wait(self) -> None:
        self.check("replaced", (3,), 1006, 0)

    def test_an_update_stays_after_a_caught_error(self) -> None:
        self.check("after_failure", (), ("failed", 10, 1), 1)

    def test_cells_changed_inside_a_recursion_that_fails(self) -> None:
        self.check("counted", (3,), ("failed", 4), 4)


def wrong_bodies(depth: int = 5000) -> list[tuple[Any, str]]:
    """Code with names that are no names, and the kind of its error."""

    deep: Any = ()

    for _ in range(depth):
        deep = (deep,)

    made = "function", ("lit", ("x",)), ("quote", ("lit", 1))
    return [
        (("arg", 7), "unknown_name"),
        (("arg", ""), "unknown_name"),
        (("arg", deep), "unknown_name"),
        (("closure", (7,), (), ("lit", 1)), "malformed"),
        (("closure", ("a",), None, ("lit", 1)), "malformed"),
        (("activate", 7, made), "malformed"),
        (("activate", ("g", 7), made), "malformed"),
        (("activate", deep, made), "malformed"),
        (("trial", ("call", "g", ("lit", 1)), (), made), "malformed"),
        (("trial", ("call", 7, ("lit", 1))), "malformed"),
    ]


def nodes_of_all_kinds(depth: int = 5000) -> Iterator[tuple[State, EntityID, str]]:
    """Each node, and its kind, of programs whose nodes have every kind and every wrong form that code built by a program can have."""

    bodies = [body for body, _ in wrong_bodies(depth)] + [
        ("seq",), ("catch", ("lit", 1), ("a",)), ("catch", ("lit", 1)), ("closure", EntityID("f"), EntityID("f"), ("lit", 1)),
        ("activate", "none", ("lit", 1)), ("trial", ("call", "none", ("lit", 1))), ("call", "none"), ("ref", "none"),
        ("linksof", 7), ("let", "", ("lit", 1), ("lit", 1)), ("nothing", 1), ("len",), ("quote", ("unquote", ("lit", 1))),
        ("arg", Function(("x",), ("lit", 1))),
    ]
    built = [load(program({EntityID("f"): Function(("x",), body)})) for body in bodies]

    for state in (*built, *(load(example.program) for example in EXAMPLES)):
        for entity, value in state.values.items():
            node = relation_of(value)

            if node is not None and node.kind in SUPPORTED_KINDS:
                yield state, entity, node.kind


class BuiltCode(unittest.TestCase):
    def test_a_wrong_name_in_code_that_a_program_builds(self) -> None:
        """The update is accepted, and the error comes where the code is reached. Both routes say the same."""

        state = load(parse(
            "fn g(x):\n    x\n\nfn id(x):\n    x\n\nfn f(body):\n"
            "    let done = catch(activate(id = function([\"x\"], body)))\n    [done[0], catch(id(1))]\n"))

        for body, kind in wrong_bodies():
            with self.subTest(body=body[0], kind=kind):
                (one, _), (other, _) = both(state, "f", body)
                self.assertEqual(one, other)
                self.assertEqual(("ok", "failed", "language", kind), (one[0], one[1][0], *one[1][1][:2]))

    def test_the_host_keeps_the_contract_of_the_compiler(self) -> None:
        """The hosted route runs the compiler without its contracts. Here it has them, so each call is checked."""

        runtime, seen = Runtime(compiler_program()), set()

        for state, entity, kind in nodes_of_all_kinds():
            given = describe(state, entity, entity).value
            seen.add(kind)
            self.assertEqual(lower(relation_of(state.values[entity])), decode_chunk(run(runtime, EntityID("compile_node"), given)))

        self.assertEqual(SUPPORTED_KINDS, seen)

    def test_an_identity_or_a_function_as_a_name(self) -> None:
        """An identity is no name, and no tuple of names. A function can hold what the host cannot print."""

        state = load(parse("""fn g(x):
    x

fn id(x):
    x

fn made(body):
    let done = catch(activate(id = function(["x"], body)))
    [done[0], catch(id(1))]

fn arg():
    made(["arg", ref(g)])

fn link():
    made(["arg", linksof(made)[0][1]])

fn params():
    made(["closure", ref(g), [], ["lit", 1]])

fn taken():
    made(["closure", ["a"], ref(g), ["lit", 1]])

fn links():
    made(["activate", ref(g), ["function", ["lit", ["x"]], ["quote", ["lit", 1]]]])

fn whole(inner):
    made(["arg", function(["x"], inner)])
"""))

        for name, args, kind, says in (
            ("arg", (), "unknown_name", "EntityID("),
            ("link", (), "unknown_name", "EntityID("),
            ("params", (), "malformed", "closure parameters must be a tuple"),
            ("taken", (), "malformed", "closure captures must be a tuple"),
            ("links", (), "malformed", ""),
            ("whole", (("lit", 1),), "unknown_name", None),
            ("whole", (("lit", 10 ** 5000),), "unknown_name", None),
        ):
            with self.subTest(name=name, says=says):
                (one, _), (other, _) = both(state, name, *args)
                self.assertEqual(one, other)
                self.assertEqual(("ok", "failed", "language", kind), (one[0], one[1][0], *one[1][1][:2]))

                if says is not None:  # the host cannot print the last one
                    self.assertIn(says, repr(one))

    def test_an_identity_as_the_kinds_of_catch(self) -> None:
        # As an argument it is in canonical form already, which is a tuple for the host.
        (one, _), (other, _) = both(load(parse(BUILT)), "made", ("catch", ("lit", 1), EntityID("id")))
        self.assertEqual(one, other)
        self.assertEqual(("ok", "failed", "language", "invalid_code"), (one[0], one[1][0], *one[1][1][:2]))
        self.assertIn("catch kinds must be a non-empty tuple", repr(one))

    def test_a_quote_of_any_depth(self) -> None:
        state = load(parse(BUILT))

        for depth in (0, 1, 5000):
            deep: Any = ("unquote", ("lit", 7))
            wanted: Any = 7

            for _ in range(depth):
                deep, wanted = ("a", deep, 2), ("a", wanted, 2)

            with self.subTest(depth=depth):
                (one, _), (other, _) = both(state, "made", ("quote", deep))
                self.assertTrue(canonicalize(one) == canonicalize(other) == canonicalize(("ok", ("ok", wanted))))

    def test_the_holes_of_a_quote_are_in_order(self) -> None:
        hole = lambda number: ("unquote", ("lit", number))
        body = "quote", (hole(1), ((), (hole(2), 5)), ((hole(3),), "a"), hole(4))
        (one, _), (other, _) = both(load(parse(BUILT)), "made", body)
        self.assertEqual(one, other)
        self.assertEqual(("ok", ("ok", (1, ((), (2, 5)), ((3,), "a"), 4))), one)

    def test_a_message_does_not_depend_on_the_host(self) -> None:
        large = "a value that is too large to print"

        def nested(levels: int) -> Any:
            value: Any = 1

            for _ in range(levels):
                value = (value,)

            return value

        for value in (2 ** 2000 - 1, (1,) * 999, [1] * 999, dict.fromkeys(range(499)), nested(50), EntityID("g"),
                      Function(("x",), ("lit", 1))):
            self.assertEqual(repr(value), _shown(value))

        for value in (2 ** 2000, -2 ** 2000, (1,) * 1000, [1] * 1000, dict.fromkeys(range(500)), nested(51), {1: 2 ** 2000},
                      {2 ** 2000: 1}, Function(("x",), ("lit", 2 ** 2000)), Function(("x",), ("lit", nested(3000)))):
            self.assertEqual(large, _shown(value))

        limit = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, limit)
        sys.set_int_max_str_digits(640)
        self.assertEqual(603, len(_shown(2 ** 2000 - 1)))

    def test_the_compiler_may_not_change_a_wrong_name(self) -> None:
        made = "function", ("lit", ("x",)), ("quote", ("lit", 1))
        root = EntityID("f")

        for body, others in (
            (("arg", 7), (8, True, (7,), None, object())),
            (("closure", 7, (), ("lit", 1)), (8, True, (7,), None, object())),
            (("closure", ("a",), 7, ("lit", 1)), (8, True, (7,), None, object())),
            (("activate", (7,), made), ((8,), (True,), 7, None, object())),
            (("trial", ("call", "f", ("lit", 1)), (7,), made), ((8,), (True,), 7, None, object())),
        ):
            state = load(program({root: Function(("x",), body)}))
            node = next(one for one in state.owned_children(root) if relation_of(state.values[one]).kind == body[0])
            chunk = lower(relation_of(state.values[node]))
            wrong = 7 if 7 in body else (7,)
            places = [(at, part) for at, one in enumerate(chunk) for part, value in enumerate(one)
                      if value == wrong or body[0] in ("activate", "trial") and one[0] == body[0].upper() and part == 1]
            self.assertTrue(places, chunk)
            validate_chunk(state, node, root, chunk)

            for (at, part), name in itertools.product(places, others):
                with self.subTest(body=body[0], name=name), self.assertRaises(AdmissionRejected):
                    one = (*chunk[at][:part], name, *chunk[at][part + 1:])
                    validate_chunk(state, node, root, (*chunk[:at], one, *chunk[at + 1:]))

        # Only an ``arg`` can have such a name.
        for value in (7, (1, 2), None):
            state = load(program({root: Function(("x",), ("lit", value))}))
            node = next(iter(state.owned_children(root)))

            with self.assertRaises(AdmissionRejected):
                validate_chunk(state, node, root, (("ARG", value), ("END",)))


class FilesTogether(unittest.TestCase):
    def test_types_and_functions_that_need_each_other(self) -> None:
        for files in (FILES, FILES[::-1], FILES[2:] + FILES[:2]):
            self.assertEqual([(3, None)] * 2, both(load(parse_files(files)), "start"))

        for left_out in range(4):
            with self.assertRaises(ValueError):
                load(parse_files(FILES[:left_out] + FILES[left_out + 1:]))

    def test_names_in_backquotes(self) -> None:
        state = load(parse(QUOTED))
        self.assertEqual([(5, None)] * 2, both(state, "start"))
        self.assertEqual(state, load(parse(render_program(state))))


if __name__ == "__main__":
    unittest.main()
