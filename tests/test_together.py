"""Features that work alone, used together (GH-385, from the questions in docs/questions.md)."""

from __future__ import annotations

import unittest
from typing import Any

from shear import EntityID, Runtime
from shear.hosted_bootstrap import HostedSession
from shear.lang import LanguageError, load, run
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


class BuiltCode(unittest.TestCase):
    def test_a_wrong_name_in_code_that_a_program_builds(self) -> None:
        # The update is accepted, and the error comes where the code is reached. Both routes say the same.
        deep: Any = ()

        for _ in range(5000):
            deep = (deep,)

        for body, problem in (
            (("arg", 7), "arg name must be a string, got 7"),
            (("arg", (10 ** 5000,)), "arg name must be a string, got a value that is too large to print"),
            (("closure", (7,), (), ("lit", 1)), "closure parameters must be a tuple of strings, got (7,)"),
            (("closure", ("a",), ("x", 7), ("lit", 1)), "closure captures must be a tuple of strings, got ('x', 7)"),
            (("closure", ("a",), None, ("lit", 1)), "closure captures must be a tuple of strings, got None"),
        ):
            state = load(parse(
                "fn id(x):\n    x\n\nfn f(body):\n"
                "    let done = catch(activate(id = function([\"x\"], body)))\n    [done[0], catch(id(1))]\n"))

            for found, _ in both(state, "f", body):
                with self.subTest(problem=problem):
                    self.assertEqual("ok", found[0])
                    self.assertEqual("failed", found[1][0])
                    self.assertEqual(("language", "invalid_code", (("problem", problem),)), found[1][1][:3])

        state = load(parse("fn id(x):\n    x\n\nfn f(body):\n    activate(id = function([\"x\"], body))\n    catch(id(1))[0]\n"))
        self.assertEqual([("failed", None)] * 2, both(state, "f", ("arg", deep)))

        # An empty name is a text. Nothing has this name.
        state = load(parse("fn f(body):\n    function([\"x\"], body)\n"))
        self.assertEqual(1, len(set(both(state, "f", ("arg", "")))))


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
