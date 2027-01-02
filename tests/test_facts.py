"""What the checker of types knows about values is never wrong (shear/facts.py).

``holds`` says whether a fact covers a value. It is written for this test and shares only
the reading of names with the module.
"""

import random
import unittest
from unittest import mock

from shear import EntityID, State, Value, canonicalize
from shear import facts
from shear.canonical import canonical_serialize
from shear.constraints import (AllOf, AnyOf, ConstraintResult, External, IntRange, IsKind, Length, Named, Not, OneOf,
                               Part, Rest, Role, kind_of)

SAT, VIO, UNK = ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.UNKNOWN
A, B, C = map(EntityID, "ABC")
SCALARS = (None, True, False, 0, 1, 2, 3, 5, 9, -1, "", "a", "b", "leaf", "node", b"x")


def shape(tag, *parts, rest=None):
    fields = [Part(at, part) for at, part in enumerate(parts, 1)]
    more = [Rest(len(parts) + 1, rest)] if rest is not None else []
    return AllOf(IsKind("tuple"), Part(0, OneOf(tag)), Length(len(parts) + 1, None if more else len(parts) + 1),
                 *fields, *more)


def state(**definitions):
    return State.create({EntityID(name): Value.create(EntityID(name), one) for name, one in definitions.items()})


TREE = AnyOf(shape("leaf", IsKind("int")), shape("node", Named(A), Named(A)))
WIDE = AnyOf(shape("leaf", AnyOf(IsKind("int"), IsKind("str"))), shape("node", Named(B), Named(B)),
             shape("many", rest=Named(B)))


def holds(fact, value, types):
    """Whether ``value``, in canonical form, is covered."""
    kind = kind_of(value)
    for one in fact:
        if isinstance(one, facts.Name):
            if types.definition(one.entity).evaluate(value, None, types.state) is SAT:
                return True
        elif one.kind != kind:
            continue
        elif isinstance(one, facts.Kind):
            return True
        elif isinstance(one, facts.Exact):
            if canonical_serialize(one.value) == canonical_serialize(value):
                return True
        elif isinstance(one, facts.Range):
            if (one.low is None or one.low <= value) and (one.high is None or value <= one.high):
                return True
        else:
            parts = value[2]
            if len(one.items) <= len(parts) and (one.top is None or len(parts) <= one.top) and all(
                    holds(one.items[at] if at < len(one.items) else one.rest, part, types)
                    for at, part in enumerate(parts)):
                return True
    return False


class Random:
    def __init__(self, rng):
        self.rng = rng

    def value(self, depth=3):
        rng = self.rng
        if depth and rng.random() < 0.55:
            tag = rng.choice(("leaf", "node", "many", None))
            parts = [self.value(depth - 1) for _ in range({"leaf": 1, "node": 2}.get(tag, rng.randrange(4)))]
            return (tag, *parts) if tag and rng.random() < 0.9 else tuple(parts)
        return rng.choice(SCALARS)

    def constraint(self, depth=3):
        rng = self.rng
        if depth and rng.random() < 0.65:
            inner = lambda: self.constraint(depth - 1)  # noqa: E731
            return rng.choice((
                lambda: AnyOf(*(inner() for _ in range(rng.randrange(1, 4)))),
                lambda: AllOf(*(inner() for _ in range(rng.randrange(1, 3)))),
                lambda: Not(inner()), lambda: Part(rng.randrange(3), inner()), lambda: Rest(rng.randrange(3), inner()),
                lambda: shape(rng.choice(("leaf", "node")), *(inner() for _ in range(rng.randrange(3)))),
                lambda: AllOf(IsKind("tuple"), Length(rng.randrange(2), rng.randrange(1, 4)), Rest(0, inner()))))()
        low = rng.choice((None, -1, 0, 2))
        return rng.choice((
            IsKind(rng.choice(("int", "str", "tuple", "bool", "none", "bytes"))), Named(rng.choice((A, B, C))),
            IntRange(low, rng.choice((None, 2, 5))), OneOf(*rng.sample(SCALARS, rng.randrange(1, 4))),
            OneOf(self.value(1)), Length(rng.randrange(3), rng.choice((None, 2, 3))), External("e"),
            Role("r", IsKind("int"))))


class FactTests(unittest.TestCase):
    def test_the_parts_that_every_value_has(self):
        one, two = facts.tuple_of([facts.INT]), facts.tuple_of([facts.INT, facts.BOOL])
        for fact, parts in (
            (one, 1), (two, 2), (facts.union(one, two), 1), (facts.tuple_of([facts.INT], facts.INT), 1),
            (facts.value((1, 2, 3)), 3), (facts.union(two, facts.INT), 0), (facts.of_kind("tuple"), 0), (facts.ANY, 0), ((), 0),
        ):
            with self.subTest(fact):
                self.assertEqual(parts, facts.certain(fact))

    def test_random_facts(self):
        said = {SAT: 0, VIO: 0, UNK: 0}
        taught = 0
        for seed in range(700):
            rng = random.Random(seed)
            make = Random(rng)
            types = facts.Types(state(A=TREE, B=WIDE, C=make.constraint(2)))
            values = [canonicalize(make.value()) for _ in range(25)]
            values += [canonicalize(one) for one in (("leaf", 1), ("node", ("leaf", 1), ("leaf", "a")), ("many",), ())]
            first, second = make.constraint(), make.constraint()
            with self.subTest(seed=seed, first=first, second=second):
                def fits(constraint, value):
                    return constraint.evaluate(value, None, types.state)

                a, b = types.fact(first), types.fact(second)
                inside = [one for one in values if fits(first, one) is SAT]
                for value in inside:
                    self.assertTrue(holds(a, value, types), value)
                    self.assertTrue(holds(facts.opened(a), value, types), value)
                    self.assertTrue(holds(facts.union(a, b), value, types), value)
                    if fits(second, value) is SAT:
                        self.assertTrue(holds(facts.meet(a, b), value, types), value)
                    single = facts.value(rng.choice(values))[0]
                    if single != facts.value(value)[0]:
                        self.assertTrue(holds(facts.without(a, single), value, types), (value, single))

                    # A test of a part, its kind or its length teaches nothing wrong.
                    path, end = [], value
                    for _ in range(rng.randrange(3)):
                        if kind_of(end) == "tuple" and end[2] and rng.random() < 0.8:
                            path.append(rng.randrange(len(end[2])))
                            end = end[2][path[-1]]
                    last = rng.choice(("", "kind", "len"))
                    if last == "kind":
                        path, end = [*path, last], kind_of(end)
                    elif last == "len" and kind_of(end) in ("tuple", "str"):
                        path, end = [*path, last], len(end if isinstance(end, str) else end[2])
                    self.assertTrue(holds(facts.follow(a, tuple(path)), end, types), (value, path))
                    learned = facts.teach(a, tuple(path), lambda old: facts.meet(old, facts.value(end)))
                    self.assertTrue(holds(learned, value, types), (value, path))
                    taught += learned != a

                found = facts.judge(a, second, types)
                said[found] += 1
                for value in values:
                    if found is not UNK and holds(a, value, types):
                        self.assertIs(fits(second, value), found, value)
        self.assertGreater(min(said.values()), 40, said)
        self.assertGreater(taught, 300)

    def judge(self, first, second, **definitions):
        types = facts.Types(state(**definitions))
        return facts.judge(types.fact(first), second, types)

    def test_types_that_contain_themselves(self):
        self.assertIs(self.judge(Named(A), Named(B), A=TREE, B=WIDE), SAT)
        self.assertIs(self.judge(Named(B), Named(A), A=TREE, B=WIDE), UNK)
        # Many versions that refer to each other end quickly.
        names = [EntityID(f"T{at}") for at in range(12)]
        table = {one.value: AnyOf(*(shape(f"s{at}", Named(other)) for at, other in enumerate(names)), IsKind("int"))
                 for one in names}
        self.assertIs(self.judge(Named(names[0]), Named(names[1]), **table), SAT)
        table["T7"] = AnyOf(*table["T7"].parts, IsKind("str"))
        self.assertIs(self.judge(Named(names[0]), Named(names[1]), **table), SAT)
        self.assertIs(self.judge(Named(names[7]), Named(names[1]), **table), UNK)

    def test_a_type_that_says_nothing_but_itself(self):
        both = {"A": Named(B), "B": Named(A)}
        self.assertIsNot(self.judge(IsKind("int"), Named(A), **both), SAT)
        self.assertIsNot(self.judge(IsKind("int"), Named(A), A=AnyOf(Named(A), IsKind("str"))), SAT)
        self.assertIs(self.judge(IsKind("int"), Named(A), A=AnyOf(Named(A), IsKind("int"))), SAT)
        self.assertIsNot(self.judge(IsKind("int"), Named(C)), SAT)
        self.assertIsNot(self.judge(IsKind("int"), Named(A), A=Not(Named(A))), SAT)

    def test_large_facts_stay_small(self):
        types = facts.Types(state())
        many = facts.union(*(facts.tuple_of((facts.value(f"t{at}"),)) for at in range(2 * facts.ALTERNATIVES)))
        self.assertLess(len(many), facts.ALTERNATIVES)
        self.assertTrue(holds(many, canonicalize(("t150",)), types))
        numbers = facts.union(*(facts.value(3 * at) for at in range(50)))
        self.assertEqual(numbers, (facts.Range(0, 147),))
        fact, value = facts.value(1), 1
        for _ in range(40):  # each level holds the one below twice
            fact, value = facts.tuple_of((fact, fact)), 0
        self.assertLess(fact[0].size, facts.SIZE)
        wide = facts.tuple_of([facts.INT] * 100)
        self.assertTrue(holds(wide, canonicalize((1,) * 100), types))
        self.assertFalse(holds(wide, canonicalize((1,) * 101), types))

    def test_exact_limits(self):
        def shapes(count):
            return facts.union(*(facts.tuple_of((facts.value(f"t{at}"),)) for at in range(count)))
        self.assertEqual(len(shapes(512)), 512)
        self.assertEqual(shapes(513), facts.of_kind("tuple"))
        self.assertEqual(len(facts.union(*(facts.value(3 * at) for at in range(8)))), 8)
        self.assertEqual(facts.union(*(facts.value(3 * at) for at in range(9))), (facts.Range(0, 24),))
        self.assertEqual(len(facts.tuple_of([facts.INT] * 32)[0].items), 32)
        (wide,) = facts.tuple_of([facts.INT] * 32 + [facts.BOOL])
        self.assertEqual((len(wide.items), wide.rest, wide.top), (32, facts.BOOL, 33))
        types = facts.Types(state())
        small = AnyOf(IntRange(None, 10), IntRange(11, None))
        self.assertIs(facts.judge((facts.Range(0, 64),), small, types), SAT)
        self.assertIs(facts.judge((facts.Range(0, 65),), small, types), UNK)
        far = AnyOf(IntRange(None, 110), IntRange(111, None))
        self.assertIs(facts.judge((facts.Range(100, 164),), far, types), SAT)
        pair = facts.tuple_of((facts.BOOL, facts.INT))
        self.assertEqual(pair[0].size, 4)
        inner = [facts.union(*(facts.tuple_of((facts.value(f"{at}"),)) for at in range(count))) for count in (499, 500)]
        self.assertEqual([one[0].size for one in map(lambda one: facts.tuple_of((one, one)), inner)], [1997, 3])

    def test_small_operations(self):
        types = facts.Types(state(A=TREE))
        self.assertIs(facts.judge((facts.Range(0, 2),), OneOf(0, 1, 2), types), SAT)
        self.assertIs(facts.judge((facts.Range(0, 3),), OneOf(0, 1, 2), types), UNK)
        short, long = facts.tuple_of((), facts.INT, 1), facts.tuple_of((facts.INT, facts.INT))
        self.assertEqual(facts.meet(short, long), ())
        self.assertEqual(facts.meet(long, short), ())
        self.assertEqual(facts.meet(facts.tuple_of((facts.value("a"),)), facts.tuple_of((facts.value("b"),))), ())
        self.assertEqual(facts.every_part(facts.tuple_of((facts.BOOL, facts.INT), facts.value("x"))),
                         facts.union(facts.BOOL, facts.INT, facts.value("x")))
        self.assertEqual(facts.every_part(facts.of_kind("str")), facts.of_kind("str"))
        closed = types.fact(Named(A))
        more = facts.union(closed, facts.INT)
        self.assertEqual((facts.meet(closed, more), facts.meet(more, closed)), (closed, closed))

    def test_an_answer_that_is_used_twice(self):
        defined = {"A": AnyOf(shape("leaf", IsKind("int")), shape("node", Named(A), Named(A))),
                   "B": shape("leaf", AnyOf(IsKind("int"), IsKind("str"))), "C": shape("leaf", IntRange(0))}
        types = facts.Types(state(**defined))
        for name, holding in ((B, UNK), (C, SAT)):
            part = types.fact(Named(name))
            both = facts.tuple_of((part, part))
            self.assertIs(facts.judge(both, AnyOf(Part(0, Named(A)), Part(1, Named(A))), types), holding)
            self.assertIs(facts.judge(both, AllOf(Part(0, Named(A)), Part(1, Named(A))), types), holding)

    def test_how_far_names_are_opened(self):
        def inside(name, kind):
            return AnyOf(IsKind(kind), AllOf(IsKind("tuple"), Length(1, 1), Part(0, Named(name))))

        types = facts.Types(state(A=inside(A, "int"), B=inside(B, "str")))
        one, other = types.fact(Named(A)), types.fact(Named(B))
        for count, known in ((5, True), (6, False)):
            deep = facts.value("x")
            for _ in range(count):
                deep = facts.tuple_of((deep,))
            self.assertEqual(facts.meet(one, deep) == (), known)
            self.assertEqual(facts.meet(deep, one) == (), known)
        self.assertEqual(facts.meet(one, other), facts.tuple_of((facts.tuple_of((one,)),)))

    def test_a_mark_covers_all_that_a_type_uses(self):
        def mark(last):
            return facts.Types(state(A=Rest(0, Named(B)), B=Rest(0, Named(C)), C=last)).mark(Named(A))

        self.assertEqual(mark(IsKind("int")), mark(IsKind("int")))
        self.assertNotEqual(mark(IsKind("int")), mark(IsKind("str")))
        self.assertEqual(facts.Types(state()).mark(None), "")

    def test_what_is_ruled_out(self):
        types = facts.Types(state(A=AnyOf(IsKind("int"), IsKind("bool"))))
        named, small, text = types.fact(Named(A)), (facts.Range(0, 5),), facts.of_kind("str")
        pair = facts.tuple_of((facts.INT, text))
        for fact, constraint, expected in (
            (small, IntRange(9), VIO), (small, IntRange(5), UNK), (text, IntRange(9), VIO),
            (small, OneOf("a", 9), VIO), (small, OneOf("a", 5), UNK), (small, Length(1), VIO), (text, Length(1), UNK),
            (pair, Length(3), VIO), (pair, Rest(1, IsKind("int")), VIO), (pair, Rest(2, IsKind("int")), SAT),
            (facts.of_kind("tuple"), Rest(1, IsKind("int")), UNK), (small, Rest(0, IsKind("int")), VIO),
            (small, Role("a", IsKind("int")), VIO), (facts.of_kind("map"), Role("a", IsKind("int")), UNK),
            (named, IsKind("str"), VIO), (named, IsKind("int"), UNK), (named, Not(IsKind("str")), SAT),
            (small, Not(IsKind("int")), VIO), (small, Not(IntRange(9)), SAT), (small, Not(IntRange(5)), UNK),
        ):
            with self.subTest(fact=fact, constraint=constraint):
                self.assertIs(facts.judge(fact, constraint, types), expected)

    def test_a_type_inside_itself_rules_nothing_out(self):
        types = facts.Types(state(A=AnyOf(Named(A), IsKind("int"))))
        text = facts.of_kind("str")
        self.assertIs(facts.judge(text, Named(A), types), UNK)
        self.assertIs(facts.judge(text, Not(Named(A)), types), UNK)

    def test_what_fails_under_an_assumption_may_hold(self):
        types = facts.Types(state(A=AnyOf(Named(B), IsKind("int")), B=AnyOf(Named(A), IsKind("str"))))
        self.assertIs(facts.judge(facts.INT, AllOf(Named(A), Named(B)), types), SAT)
        types = facts.Types(state(A=AllOf(Named(B), IsKind("str")), B=IsKind("int")))
        self.assertIs(facts.judge(facts.INT, AnyOf(Named(A), Named(B)), types), SAT)

    def test_a_tuple_is_split_by_its_first_part(self):
        def pair(first, second):
            return AllOf(IsKind("tuple"), Length(2, 2), Part(0, OneOf(first)), Part(1, second))

        types = facts.Types(state())
        fact = facts.tuple_of(((facts.Range(0, 1),), facts.INT))
        self.assertIs(facts.judge(fact, AnyOf(pair(0, IsKind("int")), pair(1, IsKind("int"))), types), SAT)
        self.assertIs(facts.judge(fact, AnyOf(pair(0, IsKind("int")), pair(1, IsKind("str"))), types), UNK)

    def test_steps_are_counted(self):
        types = facts.Types(state())
        for steps, expected in ((0, UNK), (1, SAT)):
            with mock.patch("shear.facts.STEPS", steps):
                self.assertIs(facts.judge(facts.INT, IsKind("int"), types), expected)

    def test_facts_of_constraints(self):
        types = facts.Types(state(A=OneOf(1, 2)))
        for far in (Part(40, IsKind("int")), Rest(40, IsKind("int"))):
            self.assertEqual(types.fact(far), facts.of_kind("tuple"))
        self.assertEqual(types.fact(Named(C)), facts.ANY)
        self.assertEqual(facts.without(types.fact(Named(A)), facts.Range(1, 1)), facts.value(2))
        name = types.fact(Named(A))
        self.assertEqual(name, facts.Types(state(A=OneOf(1, 2))).fact(Named(A)))
        self.assertNotIn("types", repr(name))
        text = facts.value("a")
        self.assertIs(facts.opened(text), text)

    def test_sizes(self):
        self.assertEqual(facts.tuple_of((facts.INT,), facts.value("x"))[0].size, 3)
        shapes = facts.union(*(facts.tuple_of((facts.value(f"{at}"),)) for at in range(400)))
        large = facts.union(*(facts.tuple_of((shapes, facts.value(at))) for at in (1, 3, 5)))
        (small,) = facts.tuple_of((facts.INT,), large)
        self.assertEqual((small.rest, small.size), (facts.of_kind("tuple"), 3))
        whole = facts.as_tuple(facts.Kind("tuple"))
        self.assertEqual((whole.size, hash(whole)), (1 + len(facts.ANY), 0))

    def test_the_part_that_fails(self):
        types = facts.Types(state(A=AllOf(IsKind("tuple"), Length(2, 2), Part(0, IsKind("int")))))
        three = facts.tuple_of((facts.INT,) * 3)
        self.assertEqual(facts.failing(three, Named(A), types), Length(2, 2))
        self.assertEqual(facts.failing(facts.tuple_of((facts.ANY, facts.INT)), Named(A), types), Part(0, IsKind("int")))
        self.assertEqual(facts.failing(facts.INT, IsKind("str"), types), IsKind("str"))

    def test_facts_are_kept_and_never_change(self):
        types = facts.Types(state(A=TREE))
        self.assertIs(types.opened(A), types.opened(A))
        (pair,) = facts.tuple_of((facts.INT, facts.INT))
        with self.assertRaises(AttributeError):
            pair.top = 3
        self.assertEqual(facts.with_length(pair, facts.Range(5, None)), ())
        self.assertIs(facts.judge((), IsKind("int"), types), SAT)

    def test_a_judgement_ends(self):
        parts = [AnyOf(IsKind("int"), IsKind("str"))] * 30
        types = facts.Types(state())
        choice = AnyOf(*(AllOf(Part(0, OneOf(f"t{at}")), *(Part(one, IsKind("int")) for one in range(1, 30)))
                         for at in range(60)))
        self.assertIsNot(facts.judge(types.fact(AllOf(*(Part(at, one) for at, one in enumerate(parts)))), choice, types), SAT)


if __name__ == "__main__":
    unittest.main()
