"""Both evaluators written in SHEAR against the model, on small exact cases (GH-296)."""

import unittest

from shear import EntityID, Runtime, canonicalize
from shear.constraints import (
    AllOf, AnyOf, ConstraintResult, EvaluationContext, Evaluator, External, IntRange, IsKind, Length, Not, OneOf,
    Role, _Evaluation,
)
from shear.examples import constraint_continuation, constraint_evaluator
from shear.lang import run
from tests.test_lang import make_state

INT, STR = IsKind("int"), IsKind("str")
FIXED = {"yes": ConstraintResult.SATISFIED, "no": ConstraintResult.VIOLATED, "maybe": ConstraintResult.UNKNOWN}
NAMES = tuple((name, result.value) for name, result in FIXED.items())
EXTERNALS = {name: Evaluator(lambda _, result=result: result) for name, result in FIXED.items()}
THREE = {"a": 1, "b": "x", "c": (2,)}


class AgreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = Runtime(make_state(constraint_continuation.continuation_entities(INT, None, NAMES)))

    def agree(self, constraint, subject, expected, budgets=(None, 0, 1, 2, 3, 4, 5)):
        """The three answers, with each budget and without one."""
        with self.subTest(constraint=constraint, subject=subject):
            self.assertIs(constraint.evaluate(subject, EvaluationContext(EXTERNALS)), ConstraintResult(expected))
            for budget in budgets:
                result = constraint.evaluate(subject, EvaluationContext(EXTERNALS, budget))
                found = run(self.runtime, constraint_continuation.EVALUATE, subject, constraint, budget, None)
                self.assertEqual(found, result.value, budget)
                evaluation = _Evaluation(EvaluationContext({}, budget))  # the plain one knows no names
                result = constraint._evaluate(canonicalize(subject), evaluation)
                found = run(self.runtime, constraint_evaluator.EVALUATE, subject, constraint, budget)
                self.assertEqual(canonicalize(found), canonicalize((result.value, evaluation.remaining)), budget)

    def test_a_role_is_found_wherever_it_is(self):
        for name, part, expected in (
            ("a", INT, "satisfied"), ("a", STR, "violated"), ("b", STR, "satisfied"), ("b", INT, "violated"),
            ("c", Length(1, 1), "satisfied"), ("c", INT, "violated"), ("d", INT, "violated"),
            ("a", External("maybe"), "unknown"), ("c", Not(INT), "satisfied"),
        ):
            self.agree(Role(name, part), THREE, expected)
        self.agree(Role("a", Role("b", INT)), {"a": {"b": 1}, "b": "x"}, "satisfied")

    def test_only_a_map_has_roles(self):
        for subject in ((("a", 1),), [("a", 1)], "map", "a", b"a", None, 1, True, EntityID("a"), INT, {}):
            self.agree(Role("a", INT), subject, "violated")

    def test_both_bounds(self):
        for low, high, inside in ((1, 3, (1, 2, 3)), (None, 1, (-1, 0, 1)), (2, None, (2, 3, 4)), (0, 0, (0,)), (None, None, range(-1, 5))):
            for subject in range(-1, 5):
                self.agree(IntRange(low, high), subject, "satisfied" if subject in inside else "violated", (None,))
        for low, high, inside in ((1, 2, (1, 2)), (0, None, range(4)), (3, None, (3,)), (0, 0, (0,))):
            for size in range(4):
                for subject in ((7,) * size, "x" * size):
                    self.agree(Length(low, high), subject, "satisfied" if size in inside else "violated", (None,))

    def test_every_item_is_compared(self):
        same = (1, "x", (2, 3))
        self.agree(OneOf(same), same, "satisfied")
        for other in ((9, "x", (2, 3)), (1, "y", (2, 3)), (1, "x", (9, 3)), (1, "x", (2, 9)), (True, "x", (2, 3)), same[:2], ()):
            self.agree(OneOf(same), other, "violated")
            self.agree(OneOf(same, other), other, "satisfied")
        self.agree(OneOf({"a": 1, "b": 2}), {"a": 1, "b": 2}, "satisfied")
        self.agree(OneOf({"a": 1, "b": 2}), {"a": 9, "b": 2}, "violated")

    def test_every_part_is_asked_about_the_subject(self):
        for parts, both, one in (
            ((INT, IntRange(0, 5)), "satisfied", "satisfied"), ((INT, IntRange(4, 5)), "violated", "satisfied"),
            ((STR, INT), "violated", "satisfied"), ((STR, STR), "violated", "violated"),
            ((External("maybe"), INT), "unknown", "satisfied"), ((External("maybe"), STR), "violated", "unknown"),
            ((INT, External("yes"), INT), "satisfied", "satisfied"), ((INT, INT, STR), "violated", "satisfied"),
            ((STR, STR, INT), "violated", "satisfied"), ((), "satisfied", "violated"),
        ):
            self.agree(AllOf(*parts), 3, both)
            self.agree(AnyOf(*parts), 3, one)
            self.agree(Not(AllOf(*parts)), 3, {"satisfied": "violated", "violated": "satisfied"}.get(both, both))

    def test_the_bound_entries(self):
        for budget, expected in ((None, "satisfied"), (0, "unknown"), (1, "unknown"), (2, "satisfied")):
            whole = AllOf(INT)
            state = make_state(constraint_continuation.continuation_entities(whole, budget, ()))
            self.assertEqual(run(Runtime(state), constraint_continuation.START, 3), expected)
            state = make_state(constraint_evaluator.bound_evaluator_entities(whole, budget))
            self.assertEqual(run(Runtime(state), constraint_evaluator.BOUND_ENTRY, 3), expected)

    def test_wrong_input_is_refused(self):
        for make in (constraint_continuation.continuation_entities, constraint_evaluator.bound_evaluator_entities):
            for budget in (-1, True, "1", 1.0):
                with self.subTest(make=make, budget=budget), self.assertRaisesRegex(ValueError, "budget must be"):
                    make(INT, budget)
            with self.assertRaisesRegex(TypeError, "expected a semantic Constraint"):
                make("int")
        for names in ((("", "unknown"),), ((1, "unknown"),), ((None, "unknown"),), (("a", "unknown"), ("a", "unknown"))):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, "unique nonempty names"):
                constraint_continuation.continuation_entities(INT, None, names)
        with self.assertRaisesRegex(ValueError, "invalid registered External verdict"):
            constraint_continuation.continuation_entities(INT, None, (("a", "yes"),))


if __name__ == "__main__":
    unittest.main()
