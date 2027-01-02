"""The types of cells: wrong first values, and fields of what a cell holds (GH-384)."""

from __future__ import annotations

import contextlib
import io
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from shear import EntityID, Runtime
from shear.command import main
from shear.contracts import check_state, wrong_cells
from shear.explain import main as explain
from shear.lang import load, run
from shear.relations import relation_of
from shear.runtime import CellContentRejected
from shear.state import State
from shear.syntax import SourceError, parse, render_program
from shear.values import Value

TYPES = """record Point(x: int, y: int)

type Shape =
    Circle(size: int)
    Empty

cell place: Point = [1, 2]

cell shape: Shape = ["circle", 5]

"""

USES = """fn direct():
    place.y

fn named():
    let p = place
    p.x + p.y

fn cases():
    let s = shape
    match s:
        Circle:
            s.size
        Empty:
            0

fn inside():
    let f = closure(a) captures(): a + place.x
    f(1)

fn proven() -> int:
    place.x

fn moved():
    place = Point(place.x + 1, place.y)
    place.x
"""

RESULTS = {"direct": 2, "named": 3, "cases": 5, "inside": 2, "proven": 1, "moved": 2}


def called(command: Any, *arguments: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        status = command(list(arguments))

    return status, out.getvalue(), err.getvalue()


class FieldsOfCells(unittest.TestCase):
    def results(self, state: Any) -> dict[str, Any]:
        return {name: run(Runtime(load(state)), EntityID(name)) for name in RESULTS}

    def test_fields_and_shapes(self) -> None:
        for text in (TYPES + USES, USES + "\n" + TYPES):  # the order of declarations means nothing
            self.assertEqual(RESULTS, self.results(parse(text)))

    def test_the_text_comes_back(self) -> None:
        state = parse(TYPES + USES)
        text = render_program(load(state))
        self.assertIn("place.y", text)
        self.assertIn("match s:", text)
        self.assertEqual(load(state), load(parse(text)))

    def test_cells_of_another_program(self) -> None:
        state = parse(USES, base=parse(TYPES))
        self.assertEqual(RESULTS, self.results(state))

        # The new declaration counts and not the old one.
        with self.assertRaises(SourceError) as caught:
            parse("cell place: tuple = [1, 2]\n\nfn f():\n    place.x\n", base=parse(TYPES))

        self.assertIn("is not known here", caught.exception.message)

    def refused(self, body: str, message: str, hint: str) -> None:
        with self.assertRaises(SourceError) as caught:
            parse(TYPES + "cell list: tuple = [1]\n\nfn f(q: tuple):\n" + body)

        self.assertIn(message, caught.exception.message)
        self.assertIn(hint, caught.exception.hint or "")

    def test_what_stays_refused(self) -> None:
        self.refused("    list.x\n", "the type of this value is not known here", "give the cell 'list' a record as its type")
        self.refused("    q.x\n", "the type of 'q' is not known here", "on the function line")
        self.refused("    match shape:\n        Empty:\n            1\n", "match needs a variant", "let NAME = shape")
        self.refused("    fn(a): a + place.x\n", "the type of this value is not known here", "VALUE[0]")
        self.refused("    match list:\n        Empty:\n            1\n", "match needs a variant", "give the cell a type with shapes")
        self.refused("    let o = list\n    o.x\n", "the type of 'o' is not known here", "in the line of a cell")
        self.refused("    let o = list\n    match o:\n        Empty:\n            1\n", "match needs a variant", "take it from a cell with such a type")
        self.refused("    shape.size\n", "this value may have any shape of 'Shape' here", "")

    def test_names_that_need_quotes(self) -> None:
        with self.assertRaises(SourceError) as caught:
            parse(TYPES + "cell `d e`: Shape = [\"empty\"]\n\nfn f():\n    match `d e`:\n        Empty:\n            1\n")

        self.assertIn("let NAME = `d e`'", caught.exception.hint)

    def test_a_cell_that_became_a_function(self) -> None:
        with self.assertRaises(SourceError) as caught:
            parse("fn place():\n    1\n\nfn f():\n    place().y\n", base=parse(TYPES))

        self.assertIn("is not known here", caught.exception.message)

    def test_a_link_with_the_name_of_another_cell(self) -> None:
        """The printer takes the type of the cell that is read, not of one with the name in the code."""

        state = parse(
            "record P(x: int, y: int)\n\nrecord Q(y: int, x: int)\n\n"
            "cell c: P = [1, 2]\n\ncell d: Q = [3, 4]\n\nfn f():\n    c.y\n")
        values = dict(state.values)
        ((name, held),) = [(name, held) for name, held in values.items() if relation_of(held) is not None
                           and relation_of(held).roles.get("c") == EntityID("c")]
        relation = relation_of(held)
        values[name] = Value(name, replace(relation, roles={**relation.roles, "c": EntityID("d")}))
        state = load(State.create(values, state.ownership))
        self.assertEqual(4, run(Runtime(state), EntityID("f")))
        text = render_program(state)
        self.assertIn("d.x", text)
        self.assertEqual(4, run(Runtime(load(parse(text))), EntityID("f")))

    def test_an_error_in_a_cell_line_is_what_to_correct(self) -> None:
        with self.assertRaises(SourceError) as caught:
            parse("cell c: Nope = [1]\n\nfn f():\n    c.y\n\nfn g():\n    match c:\n        A:\n            1\n")

        self.assertEqual(1, caught.exception.line)
        self.assertEqual(["correct the line of the cell first"] * 2, [one.hint for one in caught.exception.others])

    def test_a_cell_line_with_an_error_is_said_once(self) -> None:
        for line in ("cell c = 1", "cell c: = 1", "cell c: Nothing = 1"):
            with self.subTest(line), self.assertRaises(SourceError) as caught:
                parse(line + "\n\nfn f():\n    1\n")

            self.assertEqual((1, ()), (caught.exception.line, caught.exception.others))


class FirstValues(unittest.TestCase):
    PROGRAM = """cell good: int = 1
cell low: int in 1..3 = 0
cell pair: Pair = [1, "a"]
record Pair(a: int, b: int)
fn f(x) -> int:
    x
fn g():
    f(1, 2)
cell text: int = "a"
"""

    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "cells.sr"
        self.path.write_text(self.PROGRAM, encoding="utf-8")

    def test_everything_is_said_with_its_place(self) -> None:
        status, out, err = called(main, "--check", "--json", str(self.path))
        self.assertEqual((1, ""), (status, err))
        found = json.loads(out)
        self.assertEqual([
            (2, 25, "cell low needs int in 1..3 and its first value is 0"),
            (3, 19, 'cell pair needs Pair and its first value is tuple; item [1] is "a", not int'),
            (6, 5, "f promises int and returns anything"),
            (8, 5, "f takes 1 argument(s) and gets 2 in g"),
            (9, 18, 'cell text needs int and its first value is "a"'),
        ], [(one["line"], one["column"], one["message"]) for one in found])
        self.assertEqual([None] * 3, [one["hint"] for one in found if "first value" in one["message"]])

    def test_every_command_gives_the_same_verdict(self) -> None:
        self.assertEqual(1, called(main, str(self.path), "g")[0])
        status, out, _ = called(explain, str(self.path))
        self.assertEqual(1, status)
        self.assertIn("REFUSED: cell low needs int in 1..3 and its first value is 0", out)
        self.path.write_text("cell low: int in 1..3 = 0\n\nfn f() -> int in 1..3:\n    low\n", encoding="utf-8")
        self.assertEqual([1, 1, 1], [
            called(main, "--check", str(self.path))[0], called(main, str(self.path), "f")[0],
            called(explain, str(self.path))[0]])

    def test_the_first_wrong_cell_is_the_one_that_the_runtime_refuses(self) -> None:
        state = load(parse(self.PROGRAM))
        wrong = wrong_cells(state)
        self.assertEqual(["low", "pair", "text"], [one.contract.value for one in wrong])

        with self.assertRaises(CellContentRejected) as caught:
            Runtime(state)

        self.assertEqual((wrong[0].contract, wrong[0].result), (caught.exception.cell, caught.exception.result))
        good = load(parse(TYPES + USES))
        self.assertEqual(((), ()), (wrong_cells(good), check_state(good)))


if __name__ == "__main__":
    unittest.main()
