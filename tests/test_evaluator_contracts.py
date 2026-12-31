"""GH-310: the constraint evaluator written in SHEAR, with types and conditions."""

import unittest
from pathlib import Path

from shear import ContractRejected, EntityID, Runtime, State
from shear.constraints import (
    AllOf, AnyOf, External, IntRange, IsKind, Length, Not, OneOf, Part, Rest, Role)
from shear.examples import constraint_evaluator
from shear.lang import LanguageError, load, run
from shear.relations import relation_of
from shear.syntax import parse, render_program
from shear.syntax.types import read
from tests.test_lang import make_state

TEXT = (Path(__file__).parents[1] / "experiments/evaluator.shear").read_text()
INT, STR = IsKind("int"), IsKind("str")
EVALUATE = constraint_evaluator.EVALUATE
CONSTRAINTS = (
    INT, IntRange(0, 5), IntRange(None, 2), IntRange(4, None), Length(1, 2), Length(0, 1), Length(2, None),
    OneOf(3, "x", (1, (2, 3))), Not(INT), Not(External("later")), AllOf(), AnyOf(), AllOf(INT, IntRange(4, 5), External("later")),
    AnyOf(STR, External("later"), INT), Role("a", INT), Role("b", STR), Part(0, INT), Part(2, STR), Rest(1, INT),
    Rest(0, AnyOf(INT, Length(2, 2))), AllOf(Length(1, None), Part(0, Not(AllOf(STR, External("later"))))),
)
SUBJECTS = (3, -1, 5, "x", "", "abc", (), (1,), (1, (2, 3)), (1, "a", "b"), {"a": 1}, {"b": 2, "a": "x"}, None, True)


def outcome(runtime, *args):
    try:
        return run(runtime, EVALUATE, *args)
    except LanguageError as error:
        return "failed", str(error)


class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.state = load(parse(TEXT))

    def refuse(self, right, wrong, function, count=1):
        with self.subTest(wrong=wrong):
            self.assertEqual(TEXT.count(right), count)
            with self.assertRaises(ContractRejected) as caught:
                Runtime(load(parse(TEXT.replace(right, wrong))))
            self.assertIn(EntityID(function), {failure.where[0] for failure in caught.exception.failures})

    def test_the_code_is_that_of_the_evaluator(self):
        plain = render_program(make_state(constraint_evaluator.evaluator_entities()))
        types = {EntityID(name) for name in read(self.state).types}
        bare = State.create({entity: value for entity, value in self.state.values.items() if entity not in types
                             and getattr(relation_of(value), "kind", None) not in ("type", "signature")})
        self.assertEqual(render_program(bare), plain)

    def test_the_verdicts_are_the_same(self):
        old, new = Runtime(make_state(constraint_evaluator.evaluator_entities())), Runtime(self.state)
        seen = set()
        for constraint in CONSTRAINTS:
            for subject in SUBJECTS:
                for budget in (None, 0, 1, 3):
                    result = outcome(old, subject, constraint, budget)
                    self.assertEqual(outcome(new, subject, constraint, budget), result, (constraint, subject, budget))
                    seen.add(result[0])
                    self.assertTrue(result[1] is None if budget is None else 0 <= result[1] <= budget)
        self.assertEqual(seen, {"satisfied", "violated", "unknown"})

    def test_a_wrong_evaluator_is_refused(self):
        self.refuse("[true, remaining - 1]", "[true, remaining + 1]", "constraint.budget.step")
        self.refuse("[true, remaining - 1]", "[true, none]", "constraint.budget.step")
        self.refuse('["unknown", step.remaining]', '["unknown", 0]', "constraint.evaluate")
        self.refuse('["unknown", step.remaining]', '["unkown", step.remaining]', "constraint.evaluate")
        self.refuse("`constraint.logic.not`(child.verdict), child.remaining", "`constraint.logic.not`(child.verdict), 9",
                    "constraint.eval.node")
        self.refuse("[`constraint.logic.not`(child.verdict), child.remaining]", "`constraint.logic.not`(child.verdict)",
                    "constraint.eval.node")


if __name__ == "__main__":
    unittest.main()
