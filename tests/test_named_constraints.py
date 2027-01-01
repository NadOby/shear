"""Named: a constraint that a state gives its meaning (constraint_model.md section 20)."""

import random
import unittest
from dataclasses import FrozenInstanceError

from shear import (ActivationRejected, AllOf, AnyOf, CellContentRejected, CellDeclaration, Constraint,
                   ConstraintResult, Converter, EntityID, EntityMapping, EvaluationContext, External, IntRange, IsKind,
                   Length, Named, Not, OneOf, Part, Relation, RelationConstraintRejected, Rest, Role, Runtime, State,
                   TransformResult, Value, canonicalize)
from shear.constraints import _Evaluation
from shear.examples import constraint_continuation, constraint_evaluator
from shear.lang import Function, LanguageError, load, run
from shear.semantic_access import inspect
from shear.syntax import parse
from tests.test_lang import make_state

SAT, VIO, UNK = ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.UNKNOWN
INT, STR = IsKind("int"), IsKind("str")
A, B, C, MISSING, PLAIN = NAMES = tuple(map(EntityID, ("a", "b", "c", "missing", "plain")))
SUBJECTS = (0, 3, "x", None, (), (1,), ("x",), (1, "x"), ((), (1,), ((1,),)), ("sum", 1, ("sum", 2, "x")),
            {"x": 1, "y": (1, {"x": "a"})}, [1])


def state_of(contents):
    return State.create({entity: Value.create(entity, content) for entity, content in contents.items()})


def random_constraint(rng, depth):
    if not depth or rng.random() < .25:
        return rng.choice((INT, STR, IsKind("tuple"), OneOf(3, "x"), Length(0, 1), External("missing"),
                           *map(Named, NAMES), *map(Named, (A, B, C))))
    pick = rng.randrange(7)
    if pick < 2:
        return (Part, Rest)[pick](rng.randrange(3), random_constraint(rng, depth - 1))
    if pick == 2:
        return Role(rng.choice("xy"), random_constraint(rng, depth - 1))
    if pick == 3:
        return Not(random_constraint(rng, depth - 1))
    return rng.choice((AllOf, AnyOf))(*(random_constraint(rng, depth - 1) for _ in range(rng.randrange(1, 4))))


def meaning(constraint, subject, definitions):
    """The least fixed point: every name starts Unknown everywhere, and all are computed again until none changes."""
    table = {}

    def value(constraint, subject):
        if isinstance(constraint, Named):
            key = constraint.entity, repr(subject)
            if isinstance(definitions.get(constraint.entity), Constraint) and key not in table:
                table[key] = UNK
                pending.append((key, definitions[constraint.entity], subject))
            return table.get(key, UNK)
        if isinstance(constraint, (Part, Rest)):
            if type(subject) is not tuple:
                return VIO
            if isinstance(constraint, Part):
                return value(constraint.part, subject[constraint.at]) if constraint.at < len(subject) else VIO
            return both([value(constraint.part, item) for item in subject[constraint.start:]], VIO, SAT)
        if isinstance(constraint, Role):
            return value(constraint.part, subject[constraint.name]) if (
                type(subject) is dict and constraint.name in subject) else VIO
        if isinstance(constraint, Not):
            return {SAT: VIO, VIO: SAT, UNK: UNK}[value(constraint.part, subject)]
        if isinstance(constraint, (AllOf, AnyOf)):
            results = [value(part, subject) for part in constraint.parts]
            return both(results, VIO, SAT) if isinstance(constraint, AllOf) else both(results, SAT, VIO)
        return constraint.evaluate(subject)

    def both(results, decisive, otherwise):
        return decisive if decisive in results else UNK if UNK in results else otherwise

    pending = []
    result = value(constraint, subject)
    while True:
        changed = False
        for key, definition, at in pending:  # grows while names are met on new subjects
            new = value(definition, at)
            changed |= new is not table[key]
            table[key] = new
        if not changed:
            return value(constraint, subject)


class MeaningTests(unittest.TestCase):
    def check(self, definitions, constraint, cases):
        state = state_of(definitions)
        for subject, expected in cases:
            with self.subTest(constraint=constraint, subject=subject):
                self.assertIs(constraint.evaluate(subject, None, state), expected)

    def test_a_name_means_what_the_state_holds(self):
        self.check({A: INT}, Named(A), ((1, SAT), ("x", VIO)))
        self.check({A: STR}, Named(A), ((1, VIO), ("x", SAT)))
        self.check({A: Named(B), B: INT}, Not(Named(A)), ((1, VIO), ("x", SAT)))
        self.assertIs(Named(A).evaluate(1), UNK)

    def test_only_a_constraint_is_a_definition(self):
        definitions = {A: 5, B: CellDeclaration(IsKind("constraint"), INT), C: ("is_kind", "int"), PLAIN: None}
        for name in (*definitions, MISSING):
            self.check(definitions, Named(name), ((1, UNK), ("x", UNK)))

    def test_a_name_may_be_used_again_in_a_part(self):
        tree = AnyOf(INT, AllOf(IsKind("tuple"), Rest(0, Named(A))))
        self.check({A: tree}, Named(A), (
            (1, SAT), ((), SAT), ((1, (2, (3,)), ()), SAT), ("x", VIO), ((1, (2, ("x",))), VIO)))
        pair = AnyOf(OneOf(None), AllOf(Length(2, 2), Part(0, INT), Part(1, Named(A))))
        self.check({A: pair}, Named(A), (((1, (2, None)), SAT), ((1, (2, 3)), VIO), ((1, ("x", None)), VIO)))
        role = AnyOf(INT, Role("x", Named(A)))
        self.check({A: role}, Named(A), (({"x": {"x": 1}}, SAT), ({"x": {"y": 1}}, VIO)))

    def test_a_name_that_reaches_itself_is_unknown_there(self):
        self.check({A: Named(A)}, Named(A), ((1, UNK),))
        self.check({A: Not(Named(A))}, Named(A), ((1, UNK),))
        self.check({A: AnyOf(INT, Named(B)), B: AllOf(Named(A), Named(A))}, Named(A), ((1, SAT), ("x", UNK)))
        self.check({A: AllOf(INT, Named(A))}, Named(A), ((1, UNK), ("x", VIO)))

    def test_a_name_may_be_used_twice_on_one_subject(self):
        self.check({A: INT, B: AllOf(Named(A), Not(AllOf(Named(A), STR)))}, Named(B), ((1, SAT), ("x", VIO)))
        both = AllOf(Rest(0, Named(A)), Length(1, 1), AnyOf(Named(B), Part(0, Named(A))))
        self.check({A: INT, B: STR}, both, (((1,), SAT), (("x",), VIO)))

    def test_generated_definitions_agree_with_the_least_fixed_point(self):
        rng, seen = random.Random(293), set()
        for _ in range(1500):
            definitions = {name: random_constraint(rng, 3) for name in (A, B, C)} | {PLAIN: 5}
            constraint, subject = random_constraint(rng, 2), rng.choice(SUBJECTS)
            state, label = state_of(definitions), (definitions, constraint, subject)
            expected = meaning(constraint, subject, definitions)
            self.assertIs(constraint.evaluate(subject, None, state), expected, label)
            for budget in range(0, 40, rng.randrange(1, 8)):
                limited = constraint.evaluate(subject, EvaluationContext(budget=budget), state)
                self.assertIn(limited, (UNK, expected), label)
            seen.add(expected)
        self.assertEqual(seen, set(ConstraintResult))

    def test_every_name_costs_one_step(self):
        state = state_of({A: Named(B), B: INT, C: Named(C)})
        for name, budget, expected in ((A, 3, (SAT, 0)), (A, 2, (UNK, 0)), (C, 9, (UNK, 7)), (MISSING, 9, (UNK, 8))):
            with self.subTest(name=name, budget=budget):
                evaluation = _Evaluation(EvaluationContext(budget=budget), state)
                self.assertEqual((evaluation.run(Named(name), 1), evaluation.remaining), expected)

    def test_a_result_is_used_again_on_the_same_part(self):
        twice = AllOf(Named(A), Not(Not(Named(A))))  # five steps and one use of the definition
        for definition, steps in ((INT, 1), (AllOf(INT, Not(STR)), 4)):
            evaluation = _Evaluation(EvaluationContext(budget=9), state_of({A: definition}))
            with self.subTest(definition=definition):
                self.assertEqual((evaluation.run(twice, 1), evaluation.remaining), (SAT, 4 - steps))

    def test_equal_python_values_are_different_parts(self):
        self.check({A: INT}, Rest(0, Named(A)), (((1, True), VIO), ((True, 1), VIO), ((1, 1), SAT)))
        inner = AllOf(IsKind("tuple"), Rest(0, INT))
        self.check({A: inner}, Rest(0, Named(A)), ((((1,), (True,)), VIO), (((0,), (1,)), SAT)))

    def test_what_a_later_name_establishes_is_used_by_an_earlier_one(self):
        # B is met while A is open, so only a second pass can use what A turned out to be.
        definitions = {A: AnyOf(Named(B), INT), B: Named(A)}
        self.check(definitions, AllOf(Named(A), Named(B)), ((1, SAT), ("x", UNK)))
        self.check(definitions, Not(AllOf(Named(A), Named(B))), ((1, VIO), ("x", UNK)))
        # The same at every level: the outer part needs what the inner one gives.
        nested = {A: AnyOf(Named(B), OneOf(()), Part(0, AllOf(Named(A), Named(B)))), B: Named(A)}
        self.check(nested, AllOf(Named(A), Named(B)), ((((((),),),), SAT), ((((1,),),), UNK)))

    def test_the_cost_does_not_explode(self):
        """Steps for shapes that share a recursive part, shared definitions and names that all use each other."""
        shapes = AnyOf(OneOf(None), AllOf(Length(2, 2), Part(0, INT), Part(1, Named(A))),
                       AllOf(Length(3, 3), Part(0, INT), Part(1, Named(A)), Part(2, INT)))
        chain = None
        for _ in range(30):
            chain = 1, chain
        entities = [EntityID(f"n{index}") for index in range(20)]
        shared = {name: AllOf(Named(after), AnyOf(Named(after), OneOf(9)))
                  for name, after in zip(entities, entities[1:])} | {entities[-1]: INT}
        circle = {name: AnyOf(*(Named(other) for other in entities if other != name)) for name in entities}
        for definitions, name, subject, expected in (
                ({A: shapes}, A, chain, SAT), (shared, entities[0], 1, SAT), (circle, entities[0], "x", UNK),
                (circle | {entities[-1]: INT}, entities[0], 1, SAT)):
            with self.subTest(name=name, expected=expected):
                evaluation = _Evaluation(EvaluationContext(budget=2000), state_of(definitions))
                self.assertIs(evaluation.run(Named(name), canonicalize(subject)), expected)
                self.assertGreater(evaluation.remaining, 0)

    def test_a_part_does_not_end_the_use_of_a_name(self):
        self.check({A: AllOf(Not(Part(0, STR)), Named(A))}, Named(A), (((1,), UNK), (("x",), VIO)))


class ValueTests(unittest.TestCase):
    def test_identity_is_the_name(self):
        self.assertEqual(Named(A), Named(EntityID("a")))
        self.assertEqual(len({Named(A), Named(B), External("a"), OneOf(A)}), 4)
        self.assertEqual(Constraint.from_content(canonicalize(Rest(0, Named(A)))), Rest(0, Named(A)))
        with self.assertRaises(FrozenInstanceError):
            Named(A).entity = B

    def test_only_an_entity_is_a_name(self):
        for name in ("a", None, 1, INT):
            with self.subTest(name=name), self.assertRaises(TypeError):
                Named(name)
        for name in ("abc", 1, None, (A,), INT):
            content = canonicalize(Named(A))
            forged = type(content)((*content[:2], ("named", canonicalize(name))))
            with self.subTest(content=name), self.assertRaises(ValueError):
                Constraint.from_content(forged)
        for payload in ((), (canonicalize(A), 1)):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                Constraint.from_content(type(content)((*content[:2], ("named", *payload))))

    def test_programs_build_and_read_names(self):
        maker, make = EntityID("make"), ("record", ("lit", "constraint"), ("tuple", ("lit", "named"), ("arg", "of")))
        runtime = Runtime(make_state({maker: Function(("of",), make)}))
        made = run(runtime, maker, (A,))
        self.assertEqual(Constraint.from_content(made), Named(A))
        self.assertEqual(inspect(made)[0], "constraint")
        for arguments in ((), (A, B), ("a",), (None,)):
            with self.subTest(arguments=arguments), self.assertRaises(LanguageError):
                run(runtime, maker, arguments)

    def test_evaluators_without_a_state_agree_with_the_model(self):
        runtime = Runtime(make_state(constraint_continuation.continuation_entities(INT, None, ())))
        rng = random.Random(294)
        for _ in range(300):
            constraint, subject = random_constraint(rng, 3), rng.choice(SUBJECTS)
            budget = rng.choice((None, *range(9)))
            evaluation = _Evaluation(EvaluationContext(budget=budget))
            result, label = evaluation.run(constraint, canonicalize(subject)), (constraint, subject, budget)
            pair = run(runtime, constraint_evaluator.EVALUATE, subject, constraint, budget)
            self.assertEqual(canonicalize(pair), canonicalize((result.value, evaluation.remaining)), label)
            resumed = run(runtime, constraint_continuation.EVALUATE, subject, constraint, budget, None)
            self.assertEqual(resumed, result.value, label)


class RuntimeTests(unittest.TestCase):
    """Each check uses the state it admits."""

    TREE = AnyOf(INT, AllOf(IsKind("tuple"), Rest(0, Named(A))))
    CELL, LINK, LIMIT = map(EntityID, ("cell", "link", "limit"))

    def program(self, definition, initial=0, **more):
        return state_of({A: definition, self.CELL: CellDeclaration(Named(A), initial)} | more)

    def moved(self, source, destination, conversions=()):
        entities = sorted(source.values.keys() & destination.values)
        return TransformResult(source=source, destination=destination, conversions=conversions,
                               mappings=tuple(EntityMapping(source.id, entity, (entity,)) for entity in entities))

    def test_load_and_write_use_the_active_state(self):
        runtime = Runtime(self.program(self.TREE))
        runtime.write(self.CELL, (1, (2,)))
        with self.assertRaises(CellContentRejected) as caught:
            runtime.write(self.CELL, (1, ("x",)))
        self.assertIs(caught.exception.result, VIO)
        self.assertEqual(runtime.read(self.CELL), canonicalize((1, (2,))))
        for definition, result in ((STR, VIO), (5, UNK), (Named(A), UNK)):
            with self.subTest(definition=definition), self.assertRaises(CellContentRejected) as caught:
                Runtime(self.program(definition))
            self.assertIs(caught.exception.result, result)

    def test_a_new_definition_is_checked_before_activation(self):
        old = self.program(self.TREE)
        runtime = Runtime(old)
        runtime.write(self.CELL, (1, 2))
        for definition, initial, result in ((INT, 0, VIO), (AllOf(self.TREE, Length(3)), (1, 2, 3), VIO), (5, 0, UNK)):
            update = self.moved(old, self.program(definition, initial))
            for operation in (runtime.trial, runtime.activate):
                with self.subTest(definition=definition, operation=operation), \
                        self.assertRaises(ActivationRejected) as caught:
                    operation(update)
                self.assertEqual((caught.exception.cell, caught.exception.result), (self.CELL, result))
            self.assertEqual((runtime.active.state, runtime.read(self.CELL)), (old, canonicalize((1, 2))))
        runtime.activate(self.moved(old, self.program(AnyOf(self.TREE, STR))))
        runtime.write(self.CELL, "x")  # the new meaning, for the same cell declaration

    def test_a_trial_writes_under_its_own_definition(self):
        old = self.program(INT)
        runtime = Runtime(old)
        trial = runtime.trial(self.moved(old, self.program(AnyOf(INT, STR))))
        trial.write(self.CELL, "x")
        with self.assertRaises(CellContentRejected):
            runtime.write(self.CELL, "x")

    def test_a_conversion_follows_the_new_definition(self):
        old = self.program(INT)
        runtime = Runtime(old)
        runtime.write(self.CELL, 7)
        update = self.moved(old, self.program(STR, ""), ((self.CELL, "text"),))
        with self.assertRaises(ActivationRejected):
            runtime.activate(update, {"text": Converter(lambda cells: cells[self.CELL])})
        runtime.activate(update, {"text": Converter(lambda cells: str(cells[self.CELL]))})
        self.assertEqual(runtime.read(self.CELL), "7")

    def test_a_removed_definition_rejects_the_update(self):
        old = self.program(INT)
        new = state_of({self.CELL: CellDeclaration(Named(A), 0)})
        with self.assertRaises(ActivationRejected) as caught:
            Runtime(old).activate(self.moved(old, new))
        self.assertIs(caught.exception.result, UNK)

    def test_constraint_relations_use_the_same_state(self):
        def program(definition):
            link = Relation("constraint", {"value": self.CELL}, Role("value", Named(self.LIMIT)))
            return state_of({self.CELL: CellDeclaration(INT, 0), self.LINK: link, self.LIMIT: definition})

        old = program(IntRange(0, 9))
        runtime = Runtime(old)
        runtime.write(self.CELL, 9)
        with self.assertRaises(RelationConstraintRejected):
            runtime.write(self.CELL, 10)
        with self.assertRaises(RelationConstraintRejected):
            Runtime(program(IntRange(1, 9)))
        with self.assertRaises(ActivationRejected) as caught:
            runtime.activate(self.moved(old, program(IntRange(0, 5))))
        self.assertEqual(caught.exception.relation, self.LINK)
        self.assertEqual((runtime.read(self.CELL), runtime.active.state), (9, old))


class DeepData(unittest.TestCase):
    """GH-295: nested data does not use the host's stack."""

    DEPTH = 3_000
    SOURCE = """\
type Chain =
    End
    Link(item: int, rest: Chain)

cell kept: Chain = ["end"]

fn build(n: int in 0.., rest: Chain) -> Chain:
    rest if n == 0 else build(n - 1, Link(n, rest))

fn length(chain: Chain, n: int) -> int:
    match chain:
        End:
            n
        Link:
            length(chain.rest, n + 1)

fn keep(chain: Chain) -> int:
    kept = chain
    length(kept, 0)

fn main(n: int in 0..) -> int:
    keep(build(n, End))
"""

    def chain(self, last):
        for item in range(self.DEPTH):
            last = ("link", item, last)
        return last

    def test_a_long_linked_list(self):
        runtime = Runtime(load(parse(self.SOURCE)))
        self.assertEqual(self.DEPTH, run(runtime, EntityID("main"), self.DEPTH))
        self.assertEqual(self.DEPTH, run(runtime, EntityID("keep"), self.chain(("end",))))

    def test_the_last_link_counts(self):
        runtime = Runtime(load(parse(self.SOURCE)))
        with self.assertRaises(LanguageError):
            run(runtime, EntityID("keep"), self.chain(("end", 1)))
        self.assertEqual(0, run(runtime, EntityID("keep"), ("end",)))

    def test_every_constraint_with_parts(self):
        for step, wrap in (
            (lambda part: Role("value", part), lambda data: {"value": data}),
            (lambda part: Part(1, part), lambda data: (0, data)),
            (lambda part: Rest(1, part), lambda data: (0, data, "end")),
        ):
            state = state_of({A: AnyOf(OneOf("end"), AllOf(step(Not(Not(Named(A)))), step(Named(A))))})
            for data, expected in (("end", SAT), ("wrong", VIO)):
                for _ in range(self.DEPTH):
                    data = wrap(data)
                self.assertIs(expected, Named(A).evaluate(data, state=state))

    def test_a_budget_ends_it(self):
        state = state_of({A: AnyOf(OneOf("end"), Part(0, Named(A)))})
        data = "end"
        for _ in range(self.DEPTH):
            data = (data,)
        # Each level takes four steps, and the end takes three.
        needed = 4 * self.DEPTH + 3
        for budget, expected in ((needed, SAT), (needed - 1, UNK)):
            self.assertIs(expected, Named(A).evaluate(data, EvaluationContext(budget=budget), state))


if __name__ == "__main__":
    unittest.main()
