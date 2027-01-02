"""The proofs of linear.py and the two programs that check them (GH-391)."""

from __future__ import annotations

import itertools
import random
import unittest
from collections import OrderedDict
from pathlib import Path
from typing import Any
from unittest import mock

from shear import EntityID, Runtime, contracts, linear
from shear.contracts import check_state
from shear.lang import LanguageError, load, run
from shear.proof import confirmed
from shear.syntax import parse, parse_files

ROOT = Path(__file__).resolve().parents[1]
CHECKER = load(parse((ROOT / "shear" / "proof.sr").read_text(encoding="utf-8")))
MOST = 60  # rows that are known at a time
OTHER = (-1, 1, -2, 5, 1000)


def width(rows: Any, apart: Any) -> int:
    return len((*rows, *apart, (0,))[0])


def in_shear(runtime: Runtime, rows: Any, apart: Any, proof: Any, most: int = MOST) -> bool:
    """What proof.sr says. Something that is no proof at all breaks its contract."""

    try:
        return run(runtime, EntityID("confirmed"), rows, apart, proof, width(rows, apart), most)
    except LanguageError as error:
        if "needs Case" not in str(error):
            raise

        return False


def question(rng: random.Random, names: int, big: int) -> list[linear.Relation]:
    relations: list[linear.Relation] = []

    for _ in range(rng.randint(2, 9)):
        terms = {name: rng.randint(-big, big) for name in range(names) if rng.random() < .6}
        form = linear.Form(frozenset((name, factor) for name, factor in terms.items() if factor), rng.randint(-big, big))
        relations.append((rng.choice(("le", "le", "le", "ne")), form))

        if rng.random() < .2:  # an equality
            relations.append(("le", form.times(-1)))

    return relations


def proofs(seed: int, questions: int) -> list[tuple[Any, Any, Any]]:
    rng = random.Random(seed)
    found = (linear.contradiction(question(rng, rng.randint(1, 4), rng.choice((3, 9))), 20_000) for _ in range(questions))
    return [one for one in found if isinstance(one, tuple)]


def numbers(value: Any, path: tuple[int, ...] = ()) -> list[tuple[int, ...]]:
    """Where the integers in nested tuples are."""

    if type(value) is int:
        return [path]

    return [one for at, item in enumerate(value) for one in numbers(item, (*path, at))] if type(value) is tuple else []


def changed(value: Any, path: tuple[int, ...], by: int) -> Any:
    if not path:
        return value + by

    return *value[:path[0]], changed(value[path[0]], path[1:], by), *value[path[0] + 1:]


class Proofs(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = Runtime(CHECKER)

    def test_the_checker_keeps_its_own_contracts(self) -> None:
        self.assertEqual((), tuple(check_state(CHECKER)))

    def test_every_kind_of_step(self) -> None:
        a, b, c, d = map(linear.atom, range(4))
        zero, one = linear.number(0), linear.number(1)

        for relations, rows, apart, proof in (
            (linear.less(one, zero), ((2,),), (), ((), ("sum", ((0, 1),)))),
            # a < b and b < a: 2 is at most 0.
            ((*linear.less(a, b), *linear.less(b, a)), ((1, -1, 1), (1, 1, -1)), (), ((), ("sum", ((0, 1), (1, 1))))),
            # 2*a is at least 1, so a is, and a is at most 0.
            ((*linear.at_most(one, a.times(2)), *linear.at_most(a, zero)), ((1, -2), (0, 1)), (),
             ((((((0, 1),), 2, (1, -1)),), ("sum", ((1, 1), (2, 1)))))),
            (linear.different(a, a), (), ((0,),), ((), ("apart", 0, ((), ("sum", ((0, 1),))), ((), ("sum", ((0, 1),)))))),
        ):
            with self.subTest(proof=proof):
                self.assertEqual((rows, apart, proof), linear.contradiction(relations))
                self.assertIs(True, confirmed(rows, apart, proof))
                self.assertIs(True, in_shear(self.runtime, rows, apart, proof))

        # A split is needed, and an equality inside that only integers refute.
        for relations, step in (
            ((*linear.at_most(one, a.times(3) + b.times(2)), *linear.at_most(a.times(3) + b.times(2), one),
              *linear.at_most(zero, b), *linear.at_most(b, a), *linear.at_most(a + b, one)), None),
            ((*linear.at_most(c, a.times(3)), *linear.at_most(a.times(2) + c.times(3), one),
              *linear.at_most(one, b.times(2) + c), *linear.at_most(b.times(3), c.times(2) + 2)), "split"),
            ((*linear.equal(a + b, c.times(2)), *linear.equal(a - b, d.times(2) + 1)), "sum"),
        ):
            found = linear.contradiction(relations)
            self.assertIsInstance(found, tuple)
            self.assertIs(True, confirmed(*found))
            self.assertIs(True, in_shear(self.runtime, *found))

            if step is not None:
                self.assertEqual(step, found[2][1][0])

    def test_no_proof_if_there_is_none(self) -> None:
        a = linear.atom("a")
        self.assertIs(False, linear.contradiction(linear.at_most(a, a)))
        self.assertIsNone(linear.contradiction(linear.less(a, a + 1), 1))

    def test_random_proofs_and_what_damage_does(self) -> None:
        rng, refused, found = random.Random(1), 0, proofs(1, 300)
        kinds = {step for _, _, proof in found for step in ("sum", "split", "apart") if step in str(proof)}
        self.assertEqual({"sum", "split", "apart"}, kinds)
        self.assertTrue(any(proof[0] for _, _, proof in found))
        self.assertGreater(len(found), 60)

        for rows, apart, proof in found:
            self.assertIs(True, in_shear(self.runtime, rows, apart, proof))
            places = numbers(proof)

            for _ in range(4):
                bad = changed(proof, rng.choice(places), rng.choice(OTHER))
                answer = confirmed(rows, apart, bad)
                self.assertIs(answer, in_shear(self.runtime, rows, apart, bad), (rows, apart, bad))
                refused += not answer

        self.assertGreater(refused, 2 * len(found))

    def test_a_proof_never_passes_for_a_question_that_has_an_answer(self) -> None:
        rng, possible = random.Random(2), 0

        for rows, apart, proof in proofs(3, 1500):
            count = width(rows, apart) - 1

            for _ in range(6):
                given = changed((rows, apart), rng.choice(numbers((rows, apart))), rng.choice(OTHER))
                steps = changed(proof, rng.choice(numbers(proof)), rng.choice(OTHER)) if rng.random() < .5 else proof

                def value(row: Any, point: Any) -> int:
                    return row[0] + sum(factor * one for factor, one in zip(row[1:], point))

                answer = any(
                    all(value(row, point) <= 0 for row in given[0]) and all(value(row, point) for row in given[1])
                    for point in itertools.product(range(-2, 3), repeat=count))

                if answer:
                    possible += 1
                    self.assertIs(False, confirmed(*given, steps), (given, steps))

        self.assertGreater(possible, 100)

    def test_steps_that_are_wrong(self) -> None:
        rows, apart = ((1, 2), (0, -1)), ((0, 1),)  # 2*a + 1 and -a are at most 0, and a is not 0
        end = ("sum", ((0, 1), (1, 2)))
        half = ((), end)

        for proof, answer in (
            (half, True),
            (((), ("sum", ((0, 1), (1, 1)))), False),  # a is left
            (((), ("sum", ((1, 0),))), False),  # 0 is not above 0
            (((), ("sum", ())), False),
            (((), ("sum", ((0, 1), (2, 1)))), False),  # no such row
            (((), ("sum", ((0, 1), (1, 2), (-1, 0)))), False),
            (((), ("sum", ((0, 1), (1, 3), (1, -1)))), False),  # a row may not be taken away
            (((((((0, 1),), 2, (1, 1)),), ("sum", ((1, 1), (2, 1))))), True),
            (((((((0, 1),), 2, (2, 1)),), ("sum", ((1, 1), (2, 1))))), False),  # rounded too far
            (((((((0, 1),), 2, (1, 2)),), end)), False),
            (((((((0, 1),), 2, (1, 1, 0)),), end)), False),  # one item too many
            (((((((0, 0),), 0, (1, 0)),), ("sum", ((2, 1),)))), False),  # divided by 0
            (((((((0, 1),), -1, (5, -2)),), end)), False),
            (((((((2, 1),), 1, (1, 2)),), end)), False),  # a row that explains itself
            (((), ("split", (0, 1), half, half)), True),
            (((), ("split", (0, 1, 0), half, half)), False),
            (((), ("split", (0, 1), ((), ("sum", ())), half)), False),
            (((), ("split", (0, 1), half, ((), ("sum", ())))), False),
            (((), ("split", (0, 1), ((), ("sum", ((2, 1), (1, 1)))), half)), False),  # a at most 0 is possible
            (((), ("apart", 0, half, half)), True),
            (((), ("apart", 1, half, half)), False),
            (((), ("apart", -1, half, half)), False),
            # a at most -1 and -a at most 0, then a at least 1 and 2*a + 1 at most 0.
            (((), ("apart", 0, ((), ("sum", ((1, 1), (2, 1)))), ((), ("sum", ((0, 1), (2, 2)))))), True),
            (((), ("apart", 0, ((), ("sum", ((0, 1), (2, 2)))), ((), ("sum", ((1, 1), (2, 1)))))), False),
            # What one case knows is not known in the other one.
            (((), ("split", (0, 1), ((((((0, 1),), 2, (1, 1)),), ("sum", ((1, 1), (3, 1))))), ((), ("sum", ((3, 1),))))), False),
        ):
            with self.subTest(proof=proof):
                self.assertIs(answer, confirmed(rows, apart, proof))
                self.assertIs(answer, in_shear(self.runtime, rows, apart, proof))

        for broken in ((((1, 2), (0, -1, 0)), apart), (rows, ((0, 1, 0),)), (((1, 2), (0,)), apart)):
            self.assertIs(False, confirmed(*broken, half))
            self.assertIs(False, in_shear(self.runtime, *broken, half))

    def test_the_limit_for_rows_in_shear(self) -> None:
        rows, cut = ((1, 2), (0, -1)), (((0, 1),), 2, (1, 1))
        proof = ((cut, cut), ("split", (0, 1), *[((), ("sum", ((1, 1), (2, 1))))] * 2))

        for most, answer in ((1, False), (2, False), (3, False), (4, False), (5, True), (6, True)):
            self.assertIs(answer, in_shear(self.runtime, rows, (), proof, most))

    def test_a_claim_needs_a_proof_that_holds(self) -> None:
        a = linear.atom("a")

        with mock.patch.object(linear, "_proof", return_value=((), ("sum", ()))), self.assertRaises(AssertionError):
            linear.contradictory(linear.less(a, a))

        # A search that finds a contradiction where there is none.
        def wrong(forms: Any, apart: Any, work: Any) -> Any:
            why = linear._Why()
            return linear._Case((why,), ((why, 1),))

        with mock.patch.object(linear, "_impossible", wrong), self.assertRaises(AssertionError):
            linear.contradictory(linear.less(a, linear.number(0)))

    def test_the_proofs_for_the_programs_here(self) -> None:
        found: dict[Any, None] = {}
        search = linear.contradiction

        def seen(*args: Any) -> Any:
            answer = search(*args)

            if isinstance(answer, tuple):
                found[answer] = None

            return answer

        shared = ROOT / "programs" / "shared" / "graphs.sr"
        programs = [[path] for path in sorted((ROOT / "programs").glob("*.sr"))] + [[ROOT / "shear" / "proof.sr"]]

        # The checker remembers functions that other tests have shown to it, so it starts anew here.
        with mock.patch.object(linear, "contradiction", seen), mock.patch.object(contracts, "_ANSWERS", OrderedDict()):
            for paths in programs:
                if paths[0].stem in ("graph", "components"):
                    paths.append(shared)

                check_state(load(parse_files([(path.name, path.read_text(encoding="utf-8")) for path in paths])))

        self.assertGreater(len(found), 80)

        for rows, apart, proof in found:
            self.assertIs(True, in_shear(self.runtime, rows, apart, proof))


if __name__ == "__main__":
    unittest.main()
