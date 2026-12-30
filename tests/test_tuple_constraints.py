"""Part and Rest: constraints on the parts of a tuple (constraint_model.md section 20)."""

import random
import unittest
from dataclasses import FrozenInstanceError

from shear import (AllOf, AnyOf, CellContentRejected, CellDeclaration, Constraint, ConstraintResult, EntityID,
                   EvaluationContext, Evaluator, External, IntRange, IsKind, Length, Not, OneOf, Part, Rest, Role,
                   Runtime, canonicalize)
from shear.constraints import _Evaluation
from shear.examples import constraint_continuation, constraint_evaluator
from shear.lang import Function, LanguageError, run
from shear.semantic_access import inspect
from tests.test_lang import make_state

SAT, VIO, UNK = ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.UNKNOWN
INT, STR = IsKind("int"), IsKind("str")
FIXED = {"sat": SAT, "vio": VIO, "unk": UNK}
EXTERNALS = {name: Evaluator(lambda _, result=result: result) for name, result in FIXED.items()}
SUBJECTS = (None, True, 0, 3, "", "ab", b"x", [1, 2], {"x": 1, "y": (1, "a")}, EntityID("e"), (), (1,), ("a",),
            (1, 2, 3), (1, "a", 2), ("lit", 5), ("sum", 1, 2, "a"), ((), (1,), ((1,),)), (None, True, (1, "a")))


def random_constraint(rng, depth=4):
    if not depth or rng.random() < .2:
        return rng.choice((INT, STR, IsKind("tuple"), IntRange(0, 2), Length(1, 2), OneOf("lit", 1, (1,)),
                           *(External(name) for name in (*FIXED, "missing"))))
    pick = rng.randrange(8)
    if pick < 3:
        return Part(rng.randrange(4), random_constraint(rng, depth - 1))
    if pick < 5:
        return Rest(rng.randrange(4), random_constraint(rng, depth - 1))
    if pick == 5:
        return Not(random_constraint(rng, depth - 1))
    if pick == 6:
        return Role(rng.choice("xy"), random_constraint(rng, depth - 1))
    return rng.choice((AllOf, AnyOf))(*(random_constraint(rng, depth - 1) for _ in range(rng.randrange(4))))


def by_hand(constraint, subject):
    """Part and Rest as projections, so that their own code is not used."""
    if isinstance(constraint, (Part, Rest)):
        if type(subject) is not tuple:
            return VIO
        if isinstance(constraint, Part):
            return by_hand(constraint.part, subject[constraint.at]) if constraint.at < len(subject) else VIO
        found = {by_hand(constraint.part, item) for item in subject[constraint.start:]}
        return VIO if VIO in found else UNK if UNK in found else SAT
    if isinstance(constraint, Not):
        return {SAT: VIO, VIO: SAT, UNK: UNK}[by_hand(constraint.part, subject)]
    if isinstance(constraint, Role):
        return by_hand(constraint.part, subject[constraint.name]) if (
            type(subject) is dict and constraint.name in subject) else VIO
    if isinstance(constraint, (AllOf, AnyOf)):
        found = {by_hand(part, subject) for part in constraint.parts}
        decisive, empty = (VIO, SAT) if isinstance(constraint, AllOf) else (SAT, VIO)
        return decisive if decisive in found else UNK if UNK in found else empty
    return constraint.evaluate(subject, EvaluationContext(EXTERNALS))


def with_budget(constraint, subject, budget, externals=EXTERNALS):
    """The model's result and the budget it leaves."""
    evaluation = _Evaluation(EvaluationContext(externals, budget))
    return constraint._evaluate(canonicalize(subject), evaluation), evaluation.remaining


class MeaningTests(unittest.TestCase):
    def test_a_part_must_exist_and_satisfy(self):
        for at, subject, expected in (
                (0, (1,), SAT), (1, ("a", 1), SAT), (0, ("a", 1), VIO), (1, (1,), VIO), (0, (), VIO), (0, [1], VIO),
                (0, "1", VIO), (0, b"1", VIO), (0, {0: 1}, VIO), (0, 1, VIO), (0, None, VIO)):
            with self.subTest(at=at, subject=subject):
                self.assertIs(Part(at, INT).evaluate(subject), expected)

    def test_the_rest_starts_at_its_position(self):
        for start, subject, expected in (
                (0, (), SAT), (0, (1, 2), SAT), (0, ("a", 1), VIO), (1, ("a", 1, 2), SAT), (1, ("a", 1, "b"), VIO),
                (2, ("a",), SAT), (0, [1], VIO), (0, "", VIO), (5, 1, VIO)):
            with self.subTest(start=start, subject=subject):
                self.assertIs(Rest(start, INT).evaluate(subject), expected)

    def test_unknown_is_neither_result(self):
        unknown = External("missing")
        self.assertIs(Part(0, unknown).evaluate((1,)), UNK)
        self.assertIs(Rest(0, unknown).evaluate((1,)), UNK)
        self.assertIs(Rest(1, unknown).evaluate((1,)), SAT)
        mixed = Rest(0, AnyOf(AllOf(STR, unknown), INT))
        self.assertIs(mixed.evaluate((1, "a", 1)), UNK)
        self.assertIs(mixed.evaluate(("a", None)), VIO)

    def test_the_budget_counts_every_part_visited(self):
        for constraint, subject, budget, expected in (
                (Part(0, INT), (1,), 1, (UNK, 0)), (Part(0, INT), (1,), 2, (SAT, 0)), (Part(3, INT), (1,), 2, (VIO, 1)),
                (Rest(0, INT), (1, 2, 3), 9, (SAT, 5)), (Rest(0, INT), (1, 2, 3), 3, (UNK, 0)),
                (Rest(0, INT), ("a", 2, 3), 9, (VIO, 7)), (Rest(3, INT), (1, 2, 3), 9, (SAT, 8)),
                (Rest(0, INT), 1, 9, (VIO, 8)), (Part(0, INT), (1,), 0, (UNK, 0))):
            with self.subTest(constraint=constraint, subject=subject, budget=budget):
                self.assertEqual(with_budget(constraint, subject, budget), expected)

    def test_generated_constraints_agree_with_projection(self):
        rng, seen = random.Random(292), set()
        for _ in range(3000):
            constraint, subject = random_constraint(rng), rng.choice(SUBJECTS)
            expected = by_hand(constraint, subject)
            self.assertIs(constraint.evaluate(subject, EvaluationContext(EXTERNALS)), expected, (constraint, subject))
            limited = with_budget(constraint, subject, rng.randrange(6))[0]
            self.assertIn(limited, (UNK, expected))
            rebuilt = Constraint.from_content(canonicalize(constraint))
            self.assertEqual(rebuilt, constraint)
            self.assertIs(rebuilt.evaluate(subject, EvaluationContext(EXTERNALS)), expected)
            seen.add((type(constraint), expected))
        self.assertLessEqual({(kind, result) for kind in (Part, Rest) for result in ConstraintResult}, seen)

    def test_positions_and_parts_are_checked(self):
        for kind in (Part, Rest):
            for at, part, error in ((-1, INT, ValueError), (True, INT, TypeError), ("0", INT, TypeError),
                                    (None, INT, TypeError), (0, "int", TypeError), (0, None, TypeError)):
                with self.subTest(kind=kind, at=at, part=part), self.assertRaises(error):
                    kind(at, part)

    def test_they_cannot_be_changed(self):
        for constraint in (Part(0, INT), Rest(0, INT)):
            with self.subTest(constraint=constraint), self.assertRaises(FrozenInstanceError):
                constraint.part = STR

    def test_position_form_and_component_are_part_of_identity(self):
        different = [Part(0, INT), Part(1, INT), Part(0, STR), Rest(0, INT), Rest(1, INT), Rest(0, STR)]
        self.assertEqual(len(set(different)), len(different))
        self.assertEqual(Part(0, INT), Part(0, IsKind("int")))

    def test_a_cell_holds_only_its_shapes(self):
        shapes = AnyOf(AllOf(Length(2, 2), Part(0, OneOf("lit")), Part(1, INT)),
                       AllOf(Part(0, OneOf("sum")), Rest(1, INT)))
        cell = EntityID("cell")
        runtime = Runtime(make_state({cell: CellDeclaration(shapes, ("lit", 1))}))
        for content in (("sum",), ("sum", 1, 2), ("lit", 2)):
            runtime.write(cell, content)
        for content in (("lit",), ("lit", "a"), ("sum", 1, "a"), ("mul", 1), ()):
            with self.subTest(content=content), self.assertRaises(CellContentRejected):
                runtime.write(cell, content)
        self.assertEqual(runtime.read(cell), canonicalize(("lit", 2)))


class ProgramTests(unittest.TestCase):
    """The constraints as values and as evaluators inside SHEAR."""

    @classmethod
    def setUpClass(cls):
        registrations = tuple((name, result.value) for name, result in FIXED.items())
        cls.runtime = Runtime(make_state(constraint_continuation.continuation_entities(INT, None, registrations)))
        cls.suspending = Runtime(make_state(constraint_continuation.continuation_entities(INT)))
        form, arguments = ("arg", "form"), ("arg", "arguments")
        cls.maker, make = EntityID("make"), ("record", ("lit", "constraint"), ("tuple", form, arguments))
        cls.records = Runtime(make_state({cls.maker: Function(("form", "arguments"), make)}))

    def test_both_evaluators_agree_with_the_model(self):
        rng = random.Random(293)
        for _ in range(400):
            constraint, subject = random_constraint(rng, 3), rng.choice(SUBJECTS)
            budget = rng.choice((None, None, *range(9)))
            result, _ = with_budget(constraint, subject, budget)
            label = constraint, subject, budget
            resumed = run(self.runtime, constraint_continuation.EVALUATE, subject, constraint, budget, None)
            self.assertEqual(resumed, result.value, label)
            self.check_plain(constraint, subject, budget)

    def check_plain(self, constraint, subject, budget):
        result, left = with_budget(constraint, subject, budget, {})  # the plain evaluator registers no name
        pair = run(self.runtime, constraint_evaluator.EVALUATE, subject, constraint, budget)
        self.assertEqual(canonicalize(pair), canonicalize((result.value, left)), (constraint, subject, budget))

    def test_the_plain_evaluator_visits_every_part(self):
        for wrong in range(5):
            subject = tuple("a" if index == wrong else index for index in range(5))
            for start in range(6):
                for budget in (None, *range(12)):
                    self.check_plain(Rest(start, INT), subject, budget)
                    self.check_plain(Rest(start, AnyOf(INT, External("missing"))), subject, budget)

    def test_a_suspended_rest_continues_with_the_next_part(self):
        constraint = Not(Rest(1, AnyOf(INT, External("ask"))))
        answers = {"a": "satisfied", "b": "unknown", "c": "violated"}
        for subject, expected, asked in (
                (("x", "a", 1, "a"), "violated", ["a", "a"]), (("x", "a", "b", 1), "unknown", ["a", "b"]),
                (("x", "b", "c", "a"), "satisfied", ["b", "c"]), (("x",), "violated", [])):
            with self.subTest(subject=subject):
                seen = []
                step = run(self.suspending, constraint_continuation.EVALUATE, subject, constraint, None, None)
                while not isinstance(step, str):
                    _, name, held, rest = canonicalize(step)[2]
                    self.assertEqual(name, "ask")
                    seen.append(held)
                    step = run(self.suspending, constraint_continuation.RESUME, rest, answers[held])
                self.assertEqual((step, seen), (expected, asked))

    def test_programs_build_and_read_them(self):
        for form, kind in (("part", Part), ("rest", Rest)):
            made = run(self.records, self.maker, form, (2, INT))
            self.assertEqual(Constraint.from_content(made), kind(2, INT))
            self.assertEqual(inspect(made)[0], "constraint")
            for arguments in ((2,), (2, INT, 1), (-1, INT), (True, INT), (2, "int"), ()):
                with self.subTest(form=form, arguments=arguments), self.assertRaises(LanguageError):
                    run(self.records, self.maker, form, arguments)


if __name__ == "__main__":
    unittest.main()
