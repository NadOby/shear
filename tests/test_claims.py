"""The list of claims that ``claims.sr`` makes, against the claims that ``contracts.py`` decides (GH-401)."""

from __future__ import annotations

import random
import unittest
from collections import OrderedDict
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any
from unittest import mock

from shear import EntityID, Runtime, canonicalize, contracts, facts
from shear.claims import contracts_of, described, in_order, question
from shear.contracts import check_state
from shear.examples import EXAMPLES
from shear.lang import LanguageError, _definition_of, load, run
from shear.operations import CODE_ROLES
from shear.relations import Relation, relation_of
from shear.state import State
from shear.syntax import SourceError, parse, parse_files
from shear.values import Value
from tests import checked_types_fuzz, conditions_fuzz

ROOT = Path(__file__).resolve().parents[1]
WITHOUT_PYTHON = "programs/*.sr", "shear/*.sr", "shear/examples/first_compiler.sr", "experiments/*.sr", "docs/*.sr"


@cache
def claims_runtime() -> Runtime:
    return Runtime(load(parse((ROOT / "shear" / "claims.sr").read_text(encoding="utf-8"))))


def functions_of(state: State) -> list[EntityID]:
    return [entity for entity, value in sorted(state.values.items()) if _definition_of(value) is not None]


def listed(state: State, entity: EntityID) -> list[Any]:
    """What ``claims.sr`` lists for one function."""

    return [canonicalize(one) for one in in_order(run(claims_runtime(), EntityID("claims"), *question(state, entity)))]


def nodes_in(described_: Any) -> int:
    """How many nodes a description has."""

    todo, count = [described_], 0

    while todo:
        count += 1
        todo += (one for one in todo.pop() if isinstance(one, tuple))

    return count


class Watched:
    """The claims that ``contracts.py`` decides, and the nodes that it holds to be out of reach."""

    def __init__(self, state: State) -> None:
        self.state = state
        self.claims: dict[EntityID, list[Any]] = {}
        self.entered: dict[EntityID, bool] = {}  # nodes that were followed, and whether anything can arrive there
        self.reached: dict[EntityID, bool] = {}  # the same nodes, and whether a value can come from them
        self.happen: set[EntityID] = set()  # calls that all arguments can arrive at
        self.calls: list[EntityID] = []
        walk, program = contracts._Walk, contracts.program_of(state)
        judge, claim, call, value = walk.judge, walk.claim, walk.call, walk.value

        def note(of: Any, *made: Any) -> None:
            self.claims.setdefault(of.entity, []).append(canonicalize(made))

        def judged(of: Any, clause: str, contract: EntityID, node: EntityID, parameter: Any, *more: Any) -> Any:
            if clause == "requires":
                number = program.callee(contract).params.index(parameter)
                note(of, "argument", self.calls[-1], contract, number, of.closed > 0)
            else:
                note(of, "result", node)

            return judge(of, clause, contract, node, parameter, *more)

        def claimed(of: Any, clause: str, other: Any, contract: EntityID, node: EntityID, *more: Any) -> Any:
            note(of, *(("requires", node, contract, of.closed > 0) if clause == "requires" else ("guarantees", node)))
            return claim(of, clause, other, contract, node, *more)

        def called(of: Any, node: Any, target: Any, args: Any, *more: Any) -> Any:
            self.calls.append(node)
            before = len(of.failures)

            if not of.quiet and all(fact for _, fact in args):
                self.happen.add(node)

            try:
                return call(of, node, target, args, *more)
            finally:
                self.calls.pop()

                for failure in of.failures[before:]:
                    if failure.clause == "arity":
                        note(of, "arity", node, failure.contract, of.closed > 0)

        def valued(of: Any, node: Any, scope: Any, store: Any, *more: Any) -> Any:
            fact = value(of, node, scope, store, *more)

            if not of.quiet and isinstance(node, EntityID):
                self.entered[node] = self.entered.get(node, False) or store is not None
                self.reached[node] = self.reached.get(node, False) or bool(fact)

            return fact

        # The checker remembers functions that other tests have shown to it, so it starts anew here.
        with (mock.patch.object(walk, "judge", judged), mock.patch.object(walk, "claim", claimed),
              mock.patch.object(walk, "call", called), mock.patch.object(walk, "value", valued),
              mock.patch.object(contracts, "_ANSWERS", OrderedDict())):
            self.failures = check_state(state)

    def parents(self, entity: EntityID) -> dict[EntityID, EntityID]:
        found = {}

        for at in self.state.owned_children(entity):
            node = relation_of(self.state.values[at])

            for role in CODE_ROLES.get(node.kind, ()) if node is not None else ():
                held = node.roles[role]
                found.update(dict.fromkeys(held if isinstance(held, tuple) else (held,), at))

        return found

    def out_of_reach(self, entity: EntityID, kind: str, node: EntityID) -> bool:
        """Whether the walk said that a claim of this kind about a node does not matter, because nothing gets there."""

        if kind not in ("result", "guarantees") and node in self.happen:
            return False

        parents = self.parents(entity)

        while node not in self.reached:
            if node not in parents:
                return False

            inside, node = node, parents[node]

            # The walk follows every part of a node, also where nothing arrives. It goes through the end of a
            # ``let`` or a sequence itself, and stops there if nothing arrives.
            if self.entered.get(node) and not self.goes_on(node, inside):
                return False

        return not self.reached[node]

    def goes_on(self, node: EntityID, inside: EntityID) -> bool:
        relation = relation_of(self.state.values[node])
        return relation.kind == "let" and relation.roles["body"] == inside or (
            relation.kind == "seq" and relation.roles["items"][-1] == inside)


def differences(state: State) -> tuple[int, int, list[str]]:
    """How many claims there are, how many of them nothing can reach, and what does not agree."""

    watched, total, dead, wrong = Watched(state), 0, 0, []

    for entity in functions_of(state):
        here, there = listed(state, entity), watched.claims.get(entity, [])
        total += len(here)
        rest = iter(here)

        if not all(any(one == other for other in rest) for one in there):
            wrong.append(f"{entity.value}: claims.sr does not list {there}, in this order")

        left = [*here]

        for one in there:
            if one in left:
                left.remove(one)

        for one in left:  # claims.sr does not know what can be reached
            kind, at, *_ = one[2]

            if watched.out_of_reach(entity, kind, EntityID(at[2])):
                dead += 1
            else:
                wrong.append(f"{entity.value}: contracts.py forgets {kind} at {at[2]}")

    return total, dead, wrong


@cache
def programs() -> tuple[tuple[str, State], ...]:
    """Every program in the repository that is text, and the examples."""

    shared = ROOT / "programs" / "shared" / "graphs.sr"

    found = []

    for path in sorted(one for pattern in WITHOUT_PYTHON for one in ROOT.glob(pattern)):
        paths = [path, shared] if path.stem in ("graph", "components") else [path]
        found.append((path.name, load(parse_files([(one.name, one.read_text(encoding="utf-8")) for one in paths]))))

    return *found, *((example.name, load(example.program)) for example in EXAMPLES)


CLOSURES = """
fn in_closures(a):
    closure(x, y) captures(a): {one} if x < y else [closure() captures(x, y): {two}, {three}]
"""


def with_closures(rng: random.Random, state: State, text: str) -> str:
    """A program with one more function, which calls others in closures. The generators write none."""

    def call() -> str:
        name = rng.choice(functions_of(state))
        params = _definition_of(state.values[name]).params
        return f"{name.value}({', '.join(rng.choice(('x', 'y', 'x + 1', '3', '[x, y]')) for _ in params)})"

    return text + CLOSURES.format(one=call(), two=call(), three=call())


def random_programs(seed: int, count: int) -> Iterator[State]:
    """Programs of both generators for contracts, also those that are refused."""

    rng = random.Random(seed)

    for at in range(count):
        if at % 5 == 0:
            writer = checked_types_fuzz.Writer(rng, rng.randrange(2, 5), rng.choice((0, 0.1, 0.25)))
            text = checked_types_fuzz.HEAD + "".join(map(writer.function, writer.lines))
        elif at % 5 == 1:
            typed = conditions_fuzz.Writer(rng)
            text = conditions_fuzz.HEAD + "".join(map(typed.function, typed.lines))
        elif at % 5 == 4:
            cased = conditions_fuzz.Cased(rng)
            main = cased.main()
            text = cased.heads() + main
        else:
            text = (conditions_fuzz.Tight if at % 5 == 2 else conditions_fuzz.Mixed)(rng).program()

        try:
            state = load(parse(text))
        except SourceError:  # a mistake of the writer
            continue

        yield load(parse(with_closures(rng, state, text)))


SMALL = """\
fn need(x: int in 0.., y, z: int) -> int:
    with { requires: x < z, guarantees: result == x }
    x

fn free(x, y):
    x

"""


# Code of every kind that holds other code. Something arrives at each claim in it.
KINDS = {
    "the first item of a sequence": "need(a, 2, 3)\n    need(1, 2, 3)",
    "a let": "let b = need(a, 2, 3)\n    let c = need(b, 2, 3)\n    need(c, 2, 3)",
    "both branches and the condition": "need(a, 2, 3) if need(a, 1, 2) < 4 else need(a, 3, 4)",
    "operands": "need(a, 2, 3) + need(need(a, 1, 2), 3, 4)",
    "other operands": "[need(a, 2, 3) - need(a, 1, 2) * need(a, 3, 4), need(a, 4, 5) == need(a, 5, 6)]",
    "parts of a list": "[len([need(a, 2, 3)]), [1, 2][need(a, 1, 2)], [1] ++ [need(a, 3, 4)]]",
    "a slice": "slice([1, 2, 3], 0, need(a, 2, 3))",
    "an inspection": "inspect(need(a, 2, 3))",
    "a record": "raw((\"record\", (\"lit\", \"cell\"), (\"call\", \"need\", (\"arg\", \"a\"), (\"lit\", 2), (\"lit\", 3))))",
    "a function value": "raw((\"function\", (\"lit\", ()), (\"call\", \"need\", (\"arg\", \"a\"), (\"lit\", 2), (\"lit\", 3))))",
    "a list": "[need(a, 2, 3), [need(a, 1, 2)]]",
    "a catch": "catch(need(a, 2, 3))",
    "an error": "catch(raise(\"odd\", need(a, 2, 3)))",
    "a closure": "closure(x) captures(a): need(x, x, a) if need(x, 1, 2) < a else need(a, x, 2)",
    "a closure in a closure": "closure(x) captures(a): closure() captures(x): need(x, 2, 3)",
    "a cell": "total = need(a, 2, 3)",
    "a call of a closure": "apply(closure(x) captures(): x, [need(a, 2, 3)])",
    "a call of a name": "let g = closure(x) captures(): x\n    g(need(a, 2, 3))",
    "a hole": "quote(x + unquote(need(a, 2, 3)))",
    "a new version": "activate(free = need(a, 2, 3))",
    "a trial": "trial(free(need(a, 2, 3), 1), free = need(a, 1, 2))",
    "each end": "if a < 1:\n        let b = a\n        b\n    else:\n        need(a, 2, 3)\n        2",
    "too few arguments": "raw((\"call\", \"need\", (\"arg\", \"a\")))",
    "too many arguments": "raw((\"call\", \"need\", (\"arg\", \"a\"), (\"lit\", 2), (\"lit\", 3), (\"lit\", 4)))",
    "too few in a closure": "raw((\"closure\", (\"x\",), (), (\"call\", \"need\", (\"arg\", \"x\"))))",
}


def each_kind() -> Iterator[tuple[str, State]]:
    for name, body in KINDS.items():
        yield name, load(parse(f"cell total: int = 0\n{SMALL}fn f(a: int in 0..){' -> int' if name == 'each end' else ''}:\n    {body}\n"))


class Claims(unittest.TestCase):
    def listed(self, body: str, line: str = "fn f(a: int)") -> Any:
        """The claims in a function, with the number of each node in the place of its name."""

        state = load(parse(f"{SMALL}{line}:\n{body}"))
        found = in_order(run(claims_runtime(), EntityID("claims"), *question(state, EntityID("f"))))
        return [
            tuple(one[2] if isinstance(one, tuple) and one[:2] == ("__type__", "entity_id") else one for one in claim)
            for claim in found]

    def test_it_keeps_its_own_contracts(self) -> None:
        self.assertEqual((), check_state(claims_runtime().active.state))

    def test_a_call(self) -> None:
        found = self.listed("    need(1, 2, 3)\n")
        self.assertEqual([("argument", "f/0.0", "need", 0, False), ("argument", "f/0.0", "need", 2, False),
                          ("requires", "f/0.0", "need", False)], found)

    def test_a_function_without_a_contract(self) -> None:
        self.assertEqual([], self.listed("    free(1, 2)\n", "fn f(a)"))

    def test_the_wrong_number_of_arguments(self) -> None:
        state = load(parse(SMALL + "fn f(a):\n    [need(1, 2, 3), closure(x) captures(a): need(x, x, a)]\n"))
        contracts_ = tuple((one[0], one[1][:2], *one[2:]) for one in contracts_of(state))
        mine = EntityID("f"), (), False, False, False
        found = in_order(run(claims_runtime(), EntityID("claims"), described(state, EntityID("f")), mine, contracts_))
        self.assertEqual([("arity", False), ("arity", True)], [(one[0], one[3]) for one in found])

    def test_each_end_of_a_function(self) -> None:
        line = "fn f(a: int) -> int"
        body = "    with { guarantees: 0 <= result }\n    let b = a\n    if a < 0:\n        free(a, 1)\n        0\n    else:\n        b\n"
        found = self.listed(body, line)
        self.assertEqual(["result", "guarantees"] * 2, [one[0] for one in found])
        self.assertEqual(2, len({one[1] for one in found}))

    def test_only_what_the_contract_says_about_the_result(self) -> None:
        self.assertEqual(["result"], [one[0] for one in self.listed("    a\n", "fn f(a) -> int")])
        self.assertEqual(["guarantees"], [
            one[0] for one in self.listed("    with { guarantees: result == a }\n    a\n", "fn f(a)")])

    def test_a_closure(self) -> None:
        """Its body is no result of the function, and the calls in it are checked when they happen."""

        found = self.listed("    closure(x) captures(a): need(x, x, a)\n", "fn f(a) -> int")
        self.assertEqual([("argument", True), ("argument", True), ("requires", True), ("result", "f/0.0")],
                         [(one[0], one[-1]) for one in found])

    def test_code_as_data_makes_no_claims(self) -> None:
        """``fn`` gives code for an update. It is checked when it is activated, like all code of the new version."""

        self.assertEqual([], self.listed("    fn(x): need(x, x, x)\n", "fn f(a)"))

    def test_an_error_is_no_result(self) -> None:
        found = self.listed("    raise(\"odd\", need(1, 2, 3))\n", "fn f(a) -> int")
        self.assertEqual(["argument", "argument", "requires"], [one[0] for one in found])

    def test_the_description_has_every_node(self) -> None:
        for name, state in programs():
            for entity in functions_of(state):
                owned = [at for at in state.owned_children(entity) if relation_of(state.values[at]) is not None]
                self.assertEqual(len(owned), nodes_in(described(state, entity)), (name, entity))

    def test_every_program_here(self) -> None:
        total = 0

        for name, state in programs():
            with self.subTest(name=name):
                count, dead, wrong = differences(state)
                total += count
                self.assertEqual((0, []), (dead, wrong))

        self.assertGreater(total, 1500)

    def test_random_programs(self) -> None:
        """Always the same ones, so that a mutation run can be repeated. ``claims_fuzz`` takes new ones each time."""

        total = unreached = 0

        for state in random_programs(401, 60):
            count, dead, wrong = differences(state)
            total, unreached = total + count, unreached + dead
            self.assertEqual([], wrong, state.values)

        self.assertGreater(total, 300)
        self.assertGreater(unreached, 0)

    def test_each_kind_of_code(self) -> None:
        for name, state in each_kind():
            with self.subTest(name=name):
                count, dead, wrong = differences(state)
                self.assertEqual((0, []), (dead, wrong))
                self.assertGreater(count, 2)

    def test_no_kind_of_code_is_left_out(self) -> None:
        kinds = {relation.kind for _, state in each_kind() for value in state.values.values()
                 if (relation := relation_of(value)) is not None}
        self.assertEqual(set(), set(CODE_ROLES) - kinds)

    def test_closures_are_compared(self) -> None:
        found = [claim for state in random_programs(401, 20) for claim in listed(state, EntityID("in_closures"))]
        self.assertGreater(len(found), 20)

    def test_a_forgotten_claim_is_found(self) -> None:
        """Each of these mistakes in contracts.py could let a wrong program pass."""

        walk = contracts._Walk
        value, operation, closure, call, learn, required = (
            walk.value, walk.operation, walk.closure, walk.call, walk.learn, walk.required)

        def one_end(of: Any, node: Any, scope: Any, store: Any, tail: bool = False) -> Any:
            return value(of, node, scope, store, tail and of.node(node).kind != "let")

        def last_item(of: Any, node: Any, *more: Any) -> Any:
            relation = of.node(node)
            return value(of, relation.roles["items"][-1] if relation.kind == "seq" else node, *more)

        def no_else(of: Any, node: Any, truth: bool, *more: Any) -> Any:
            return learn(of, node, truth, *more) if truth or of.quiet else None

        def no_arity(of: Any, *more: Any) -> Any:
            fact = call(of, *more)
            of.failures = [one for one in of.failures if one.clause != "arity"]
            return fact

        def without(kind: str) -> Any:
            """The operands of one kind of node are not followed."""

            return lambda of, node, relation, *more: (
                facts.ANY if relation.kind == kind else operation(of, node, relation, *more))

        def and_no_value(kind: str) -> Any:
            return lambda of, node, relation, *more: () if relation.kind == kind else operation(of, node, relation, *more)

        mistakes = {
            "a condition": ("required", lambda *_: None),
            "a condition in a closure": ("required", lambda of, *more: None if of.closed else required(of, *more)),
            "an end of a function": ("value", one_end),
            "items of a sequence": ("value", last_item),
            "an else": ("learn", no_else),
            "the number of arguments": ("call", no_arity),
            "a closure": ("closure", lambda *_: None),
            "a closure in a closure": ("closure", lambda of, *more: None if of.closed else closure(of, *more)),
            **{f"operands of {kind}": ("operation", without(kind))
               for kind in sorted({*CODE_ROLES} - {"let", "seq", "if", "call", "closure"})},
            "operands of an error that gives no value": ("operation", and_no_value("raise")),
        }

        for name, (method, mistake) in mistakes.items():
            with self.subTest(mistake=name), mock.patch.object(walk, method, mistake):
                found = [differences(state) for _, state in each_kind()]
                self.assertTrue(any(dead or wrong for _, dead, wrong in found))

    def test_code_that_contains_itself(self) -> None:
        state = load(parse("fn f(a):\n    a + 1\n"))
        node = state.values[EntityID("f/0.0")]
        relation = relation_of(node)
        left = {**relation.roles, "left": node.entity}
        circle = State.create({**state.values, node.entity: Value.create(
            node.entity, Relation(relation.kind, left, relation.payload))})

        with self.assertRaisesRegex(ValueError, "contains itself"):
            described(circle, EntityID("f"))

    def test_something_that_is_no_description(self) -> None:
        with self.assertRaises(LanguageError):
            run(claims_runtime(), EntityID("claims"), ("call", 1), (1, (), False, False, False), ())


if __name__ == "__main__":
    unittest.main()
