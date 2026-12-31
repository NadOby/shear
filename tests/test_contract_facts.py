"""What the checker of types concludes about each expression, exactly
(shear/contracts.py). A wrong conclusion could accept a program that breaks its types, and
a weaker one would refuse good programs."""

import unittest
from unittest import mock

from shear import ContractRejected, EntityID, Runtime, facts
from shear.constraints import IntRange, IsKind
from shear.contracts import (RELATIONS, Failure, Program, _definition_of, _During, _fact_text, _type_text, _Walk, _check,
                             check_running, check_state)
from shear.lang import Function, define, load, run
from shear.reconcile import reconcile
from shear.relations import Relation, relation_of
from shear.syntax import parse, render_program
from shear.transforms import transform_with_mapping

TYPES = """\
type P =
    Pair(a: int, b: str)
type Q =
    Pair(a: int, b: str)
    One(n: int in 0..9)
    Many(first: bool, rest: int...)
type O =
    One(n: int in 0..9)
type Few =
    Few(n: int, more?: str)
cell c: int in 0.. = 1
fn typed(n: int) -> int in 3..4:
    3
fn loose(n):
    n
"""


def show(fact):
    """A fact in full: ``*`` is any part from there on, ``<n`` the most parts there can be."""
    if fact == facts.ANY:
        return "any"
    found = []
    for one in facts.opened(fact):
        if isinstance(one, facts.Range):
            low, high = ("" if bound is None else str(bound) for bound in (one.low, one.high))
            found.append(low if low and low == high else f"{low}..{high}")
        elif isinstance(one, facts.Exact):
            found.append(repr(one.value))
        elif isinstance(one, facts.Kind):
            found.append(one.kind)
        else:
            parts = [show(part) for part in one.items]
            if one.rest:
                parts.append("*" + show(one.rest) + ("" if one.top is None else f"<{one.top}"))
            found.append("(" + ", ".join(parts) + ")")
    return " | ".join(sorted(found)) or "nothing"


def fact_of(params, body, declarations=TYPES):
    return result_of(Program(load(parse(f"{declarations}fn f({params}):\n    {body}\n"))))


def result_of(program, interface=None):
    """What the function ``f`` can return."""
    state = program.state
    walk = _Walk(program, interface or program, EntityID("f"))
    definition = _definition_of(state.values[EntityID("f")])
    types = program.signatures.get(EntityID("f"), ({}, None))[0]
    scope = {name: walk.symbol() for name in definition.params}
    store = {scope[name]: program.types.fact(types.get(name)) for name in definition.params}
    store[RELATIONS] = ()
    return walk.value(definition.body, scope, store)


KINDS = " | ".join(repr(kind) for kind in facts.ALL_KINDS)
FAILED = "('failed', (str, str, any, (entity_id, entity_id)))"
ELSE_FAILS = '\n    else:\n        raise("x", 1)'

# Parameters, an expression and what it can be.
TABLE = [
    ('a: int, b: int in 1..5', 'a + b', '..'),
    ('a: int in 0.., b: int in 1..5', 'a + b', '1..'),
    ('a: int in 1..5, b: int in 3..8', 'a + b', '4..13'),
    ('a: int in 1..5, b: int in 3..8', 'a - b', '-7..2'),
    ('a: int in 0.., b: int in 1..5', 'a - b', '-5..'),
    ('a: int in ..9, b: int in 1..5', 'a - b', '..8'),
    ('a: int in 1..5, b: int in 3..8', 'a * b', '3..40'),
    ('a: int in -2..3, b: int in -5..7', 'a * b', '-15..21'),
    ('a: int in 2.., b: int in 3..', 'a * b', '6..'),
    ('a: int in 0.., b: int in 0..', 'a * b', '0..'),
    ('a: int in -1.., b: int in 3..', 'a * b', '..'),
    ('a: int in 3.., b: int in -1..', 'a * b', '..'),
    ('a: int in ..3, b: int in 3..', 'a * b', '..'),
    ('a: str, b: int', 'a + b', 'nothing'),
    ('a: int in 1..5, b: int in 6..8', 'a < b', 'True'),
    ('a: int in 1..5, b: int in 5..8', 'a < b', 'False | True'),
    ('a: int in 5..8, b: int in 1..5', 'a < b', 'False'),
    ('a: int in 4..8, b: int in 1..5', 'a < b', 'False | True'),
    ('a: int, b: int in 6..', 'a < b', 'False | True'),
    ('a: int in ..5, b: int in 6..', 'a < b', 'True'),
    ('a: int in 6.., b: int in ..6', 'a < b', 'False'),
    ('a: int in 1..5, b: int', 'a < b', 'False | True'),
    ('a: int in 6.., b: int', 'a < b', 'False | True'),
    ('a: int, b: int in ..5', 'a < b', 'False | True'),
    ('a: int, b: str', 'a == b', 'False'),
    ('a: int in 1..5', 'a == 3', 'False | True'),
    ('a: int in 3..3', 'a == 3', 'True'),
    ('a: int in 3..3, b: int', 'a == b', 'False | True'),
    ('a: int in 3..3, b: int in 4..4', 'a == b', 'False'),
    ('a: int, b: int', 'a == b', 'False | True'),
    ('', '1 == 2', 'False'),
    ('', '"a" == "a"', 'True'),
    ('a: P', 'a[0] == "pair"', 'True'),
    ('a: P', 'a == a', 'False | True'),
    ('a', 'a[0]', 'any'),
    ('a: str', 'a[0]', 'str'),
    ('a: P', 'a[0]', "'pair'"),
    ('a: P', 'a[2]', 'str'),
    ('a: P', 'a[3]', 'nothing'),
    ('a: P', 'a[-1]', 'nothing'),
    ('a: P, i: int', 'a[i]', '.. | str'),
    ('a: P, i: int in 1..', 'a[i]', '.. | str'),
    ('a: P, i: int in 1..2', 'a[i]', '.. | str'),
    ('a: P, i: int in -4..1', 'a[i]', "'pair' | .."),
    ('a: P, i: int in 0..31', 'a[i]', '.. | str'),
    ('a: P, i: int in 0..32', 'a[i]', '.. | str'),
    ('a: P, i: str', 'a[i]', 'nothing'),
    ('a: P, i', 'a[i]', '.. | str'),
    ('a: Q', 'a[1]', '.. | False | True'),
    ('a: Q', 'a[2]', '.. | str'),
    ('a: Q, i: int', 'a[i]', '.. | False | True | str'),
    ('a: int', 'a[0]', 'nothing'),
    ('a: P', 'len(a)', '3'),
    ('a: Q', 'len(a)', '2..'),
    ('a: Few', 'len(a)', '2..3'),
    ('a: str', 'len(a)', '0..'),
    ('a: int', 'len(a)', 'nothing'),
    ('a', 'len(a)', '0..'),
    ('', 'len("abc")', '3'),
    ('a: P', 'slice(a, 0, 2)', "('pair', ..)"),
    ('a: P', 'slice(a, 1, len(a))', '(.., str)'),
    ('a: P', 'slice(a, 3, len(a))', '()'),
    ('a: P', 'slice(a, 4, len(a))', 'nothing'),
    ('a: P', 'slice(a, 1, 1)', '()'),
    ('a: P', 'slice(a, 0, 3)', "('pair', .., str)"),
    ('a: P', 'slice(a, 0, 4)', 'nothing'),
    ('a: P', 'slice(a, 2, 1)', 'nothing'),
    ('a: P, i: int', 'slice(a, i, 2)', '(*.. | str<3)'),
    ('a: P, i: int', 'slice(a, 0, i)', '(*.. | str<3)'),
    ('a: Q', 'slice(a, 1, len(a))', '(.., str) | (0..9) | (False | True, *..)'),
    ('a: Q', 'slice(a, 1, 3)', '(.., str) | (False | True, ..)'),
    ('a: Few', 'slice(a, 1, len(a))', '(..) | (.., str)'),
    ('a: Few', 'slice(a, 2, 3)', '(str)'),
    ('a: Few, i: int', 'slice(a, i, i)', "(*'few' | ..<2) | (*.. | str<3)"),
    ('a: str', 'slice(a, 0, 1)', 'str'),
    ('a: int', 'slice(a, 0, 1)', 'nothing'),
    ('a: P, i: str', 'slice(a, i, 1)', 'nothing'),
    ('a: P, i: str', 'slice(a, 1, i)', 'nothing'),
    ('a: P, i: int in ..-1', 'slice(a, i, 1)', 'nothing'),
    ('a: P, i: int in ..-1', 'slice(a, 0, i)', 'nothing'),
    ('a: P, i: int in ..0', 'slice(a, i, 1)', '(*.. | str<3)'),
    ('a: P, b: P', 'slice(a, 1, len(b))', '(.., str)'),
    ('a: tuple', 'slice(a, 0, 32)', "(" + ", ".join(["any"] * 32) + ")"),
    ('a: tuple', 'slice(a, 0, 33)', 'tuple'),
    ('a: tuple', 'slice(a, 1, 33)', "(" + ", ".join(["any"] * 32) + ")"),
    ('a: P, b: P', 'a ++ b', "('pair', .., str, 'pair', .., str)"),
    ('a: Few, b: P', 'a ++ b', "('few', .., 'pair', .., str) | ('few', .., str, 'pair', .., str)"),
    ('a: Few, b: Few', 'a ++ b',
     "('few', .., 'few', ..) | ('few', .., 'few', .., str) | ('few', .., str, 'few', ..) | ('few', .., str, 'few', .., str)"),
    ('a: P, b: Few', 'a ++ b', "('pair', .., str, 'few', ..) | ('pair', .., str, 'few', .., str)"),
    ('a: tuple, b: P', 'a ++ b', 'tuple'),
    ('a: P, b: tuple', 'a ++ b', "('pair', .., str, *any)"),
    ('a: str, b: str', 'a ++ b', 'nothing'),
    ('a', 'typed(1)', '3..4'),
    ('a', 'loose(1)', 'any'),
    ('a', 'typed(raise("x", 1))', 'nothing'),
    ('', 'c', '0..'),
    ('a: int', '(a, true)', '(.., True)'),
    ('', 'fn(x): x', 'function'),
    ('', 'ref(typed)', 'entity_id'),
    ('', 'code(typed)', '(tuple, tuple)'),
    ('a: P', 'catch(a[1])', FAILED + " | ('ok', ..)"),
    ('a', 'apply(a, (1,))', 'any'),
    ('a: int | P', 'inspect(a)', "('int', ..) | ('tuple', ('pair', .., str))"),
    ('a', 'inspect(a)[0]', KINDS),
    ('a', 'raise("x", 1)', 'nothing'),
    ('a, i: str', 'if inspect(a)[0] == "relation":\n        a[i]' + ELSE_FAILS, 'any'),
    ('a, i: int', 'if inspect(a)[0] == "relation":\n        a[i]' + ELSE_FAILS, 'any'),
    ('a, i: bool', 'if inspect(a)[0] == "relation":\n        a[i]' + ELSE_FAILS, 'nothing'),
    ('a', 'if inspect(a)[0] == "relation":\n        len(a)' + ELSE_FAILS, '0..'),
    ('a', 'if inspect(a)[0] == "relation":\n        slice(a, 0, 1)' + ELSE_FAILS, 'tuple'),
    ('a: Q, i: int in 2..31', 'a[i]', '.. | str'),
    ('a: Q, i: int in 2..32', 'a[i]', '.. | str'),
    ('a: Q, i: int in ..1', 'a[i]', '.. | False | True | str'),
    ('a: P, i: int', 'slice(a, 0, i) ++ a', '(*.. | str<6)'),
    ('a: P, i: int', 'slice(a, 0, i) ++ slice(a, 0, i)', '(*.. | str<6)'),
    ('a: tuple, b: P, i: int', 'a ++ slice(b, 0, i)', 'tuple'),
    ('', 'closure(x) captures(): x', 'closure'),
    ('a: int', 'let y = c = a\n    y', '0..'),
    ('a: int in ..-1', 'let y = c = a\n    y', 'nothing'),
    ('a: bool', 'if a:\n        1\n    else:\n        2', '1..2'),
    ('a: int', 'if a:\n        1\n    else:\n        2', 'nothing'),
    ('', 'if true:\n        1\n    else:\n        2', '1'),
    ('a', '1\n    raise("x", 1)\n    3', 'nothing'),
    ('a', '1\n    2\n    3', '3'),
    ('a: int', 'if a == 0 or a == 3:\n        a\n    else:\n        9', '0 | 3 | 9'),
    ('a: int', 'if not (a == 0 or a == 3):\n        a\n    else:\n        9', '..-1 | 1..2 | 4..'),
    ('a: int in 0..5', 'if a == 2:\n        9\n    else:\n        a', '0..1 | 3..5 | 9'),
    ('a: int, b: int in 1..5', 'if a < b:\n        a\n    else:\n        99', '..4 | 99'),
    ('a: int, b: int in 1..5', 'if a < b:\n        b\n    else:\n        99', '1..5 | 99'),
    ('a: int, b: int in 1..5', 'if a < b:\n        99\n    else:\n        a', '1..'),
    ('a: int, b: int in 1..5', 'if a < b:\n        99\n    else:\n        b', '1..5 | 99'),
    ('a: int in 1..5, b: int', 'if a < b:\n        a\n    else:\n        99', '1..5 | 99'),
    ('a: int in 1..5, b: int', 'if a < b:\n        b\n    else:\n        99', '2..'),
    ('a: int in 1..5, b: int', 'if a < b:\n        99\n    else:\n        a', '1..5 | 99'),
    ('a: int in 1..5, b: int', 'if a < b:\n        99\n    else:\n        b', '..5 | 99'),
    ('a: tuple', 'if len(a) == 2:\n        a' + ELSE_FAILS, '(any, any)'),
    ('a: tuple', 'if len(a) < 2:\n        a' + ELSE_FAILS, '(*any<1)'),
    ('a: Q', 'if len(a) == 2:\n        a' + ELSE_FAILS, "('many', False | True) | ('one', 0..9)"),
    ('a: tuple, i: int in 0..1', 'if a[i] == 1:\n        a' + ELSE_FAILS, 'tuple'),
    ('a: tuple', 'if a[-1] == 1:\n        a' + ELSE_FAILS, 'nothing'),
    ('a: tuple', 'if a[1] == 1:\n        a' + ELSE_FAILS, '(any, 1, *any)'),
    ('a', 'if inspect(a)[1] == 1:\n        a' + ELSE_FAILS, '1'),
    ('a', 'if inspect(a)[2] == 1:\n        a\n    else:\n        9', 'nothing'),
    ('a: P, i: int', 'a ++ slice(a, 0, i)', "('pair', .., str, *.. | str<6)"),
    ('a: P, i: int', 'let x = slice(a, 0, i)\n    slice(x, 1, len(x))', '(*.. | str<2)'),
    ('a: P', 'if a[1] == 5:\n        a' + ELSE_FAILS, "('pair', 5, str)"),
    ('a: tuple', 'let y = a[1]\n    a', '(any, any, *any)'),
    ('a: tuple', 'let y = a[40]\n    a', 'tuple'),
    ('a: O, i: int in 2..33', 'a[i]', 'nothing'),
    ('a: O, i: int in 2..34', 'a[i]', "'one' | 0..9"),
]


class TableTests(unittest.TestCase):
    def test_conclusions(self):
        for params, body, expected in TABLE:
            with self.subTest(params=params, body=body):
                self.assertEqual(show(fact_of(params, body)), expected)

    def test_code_that_only_the_host_can_make(self):
        for body in (("arg", "other"), ("let", "n", ("lit", 1), ("arg", "n")),
                     ("let", "y", ("arg", "other"), ("lit", 1))):
            state = define(load(parse(TYPES)), {EntityID("f"): Function(("n",), body)}).destination
            self.assertEqual(result_of(Program(state)), ())

    def test_names_of_conditions_and_deep_ones(self):
        """Twelve conditions inside each other are looked into. What is deeper teaches nothing."""
        def left(count):
            test = "x == 0"
            for at in range(1, count + 1):
                test = f"({test} or x == {at})"
            return "", test

        def right(count):
            return "", " or ".join(f"x == {at}" for at in range(count + 1))

        def named(count):  # a name and its condition are two steps
            lines = "let y0 = x == 0\n    "
            for at in range(1, count + 1):
                lines += f"let y{at} = y{at - 1} or x == {at}\n    "
            return lines, f"y{count}"

        for form, last in ((left, 12), (right, 12), (named, 5)):
            for count, known in ((last, f"0..{last}"), (last + 1, "..")):
                lines, test = form(count)
                with self.subTest(form=form.__name__, count=count):
                    self.assertEqual(show(fact_of("x: int", f"{lines}if {test}:\n        x{ELSE_FAILS}")), known)


class WalkTests(unittest.TestCase):
    def failures(self, text):
        return check_state(load(parse(text)))

    def test_what_follows_a_closure_is_still_proven(self):
        text = ("fn need(n: int) -> int:\n    n\nfn f(x):\n    let g = closure(y) captures(): need(y)\n    need(x)\n")
        self.assertEqual([one.result.value for one in self.failures(text)], ["unknown"])
        text = ("fn need(n: int) -> int:\n    n\nfn f(x):\n    let g = closure() captures(): closure(y) captures(): need(y)\n"
                "    let h = closure(y) captures(): need(y)\n    1\n")
        self.assertEqual(self.failures(text), ())

    def test_a_condition_fails_once(self):
        text = "fn need(n: int) -> int:\n    n\nfn f():\n    if need(\"a\") == 1:\n        1\n    else:\n        2\n"
        self.assertEqual(len(self.failures(text)), 1)

    def test_functions_without_types_may_be_called_wrongly(self):
        text = "fn need(n: int) -> int:\n    n\nfn loose():\n    1\nfn f():\n    catch(loose(need(1)))\n"
        self.assertEqual(self.failures(text), ())

    def test_which_functions_are_looked_at(self):
        program = Program(load(parse(TYPES + "fn a():\n    typed(1)\nfn b():\n    ref(typed)\nfn d():\n    loose(1)\n")))
        found = {name: program.concerned(EntityID(name)) for name in ("a", "b", "d", "typed", "loose", "c")}
        self.assertEqual(found, {"a": True, "b": False, "d": False, "typed": True, "loose": False, "c": False})

    def test_programs_that_are_not_loaded(self):
        program = Program(parse(TYPES))
        self.assertEqual((program.signatures, program.malformed), ({}, []))
        self.assertEqual(program.cell(EntityID("nothing")), ((), None))

    def test_types_of_something_that_is_no_function(self):
        state = load(parse(TYPES))
        entity = EntityID("typed.signature")
        held = relation_of(state.values[entity])
        broken = Relation(held.kind, {"function": EntityID("c")}, held.payload)
        state = transform_with_mapping(state, {entity: broken}, {one: one for one in state.values}).destination
        self.assertEqual([one.note for one in check_state(state)], ["has types and is not a function"])

    def test_answers_are_kept(self):
        program = Program(load(parse("cell c: int = 1\nfn need(n: str):\n    n\nfn f():\n    need(c)\n")))
        first = _check(program, program, EntityID("f"))
        self.assertEqual(len(first), 1)
        self.assertIs(_check(program, program, EntityID("f")), first)
        with self.assertRaises(AttributeError):
            program.callee(EntityID("f")).typed = True

    def test_answers_follow_what_they_used(self):
        caller = "fn f():\n    need(1)\n"
        good, bad = ("fn need(n: %s):\n    n\n" % kind + caller for kind in ("int", "str"))
        cells = ["cell c: %s = %s\nfn need(n: int):\n    n\nfn f():\n    need(c)\n" % one
                 for one in (("int", "1"), ("str", '"a"'))]
        for one, other in ((good, bad), cells):
            for _ in range(3):
                self.assertEqual(len(self.failures(one)), 0)
                self.assertEqual(len(self.failures(other)), 1)

    def test_code_too_deep_to_follow(self):
        with mock.patch("shear.contracts._answer", side_effect=RecursionError):
            (failure,) = self.failures("fn f(n: int):\n    n\n")
        self.assertEqual((failure.clause, failure.result.value), ("signature", "unknown"))
        self.assertIn("nested too deeply", str(failure))

    def test_proven_calls_are_not_checked_again(self):
        """A value that is too deep to check at run time shows whether it was."""
        text = ("type L =\n    Nil()\n    Cons(h: int, t: L)\nfn take(l: L) -> int:\n    1\n"
                "fn build(n: int, l: L) -> L:\n    if n == 0:\n        l\n    else:\n        build(n - 1, (\"cons\", n, l))\n"
                "fn main(n: int) -> int:\n    take(build(n, (\"nil\",)))\n")
        self.assertEqual(run(Runtime(load(parse(text))), EntityID("main"), 300), 1)

    def test_a_refused_call_is_one_failure(self):
        runtime = Runtime(load(parse("fn f(n: int):\n    n\nfn main():\n    catch(apply(ref(f), (\"a\",)))\n")))
        self.assertEqual(dict(run(runtime, EntityID("main"))[1][2])["failures"], 1)


class DuringTests(unittest.TestCase):
    """Old code that goes on while the program changes."""

    OLD = "fn g(n):\n    n\nfn f(x):\n    g(x)\n"

    def programs(self, old, new):
        return [Program(load(parse(text))) for text in (old, new)]

    def test_old_and_new_results(self):
        old, new = self.programs("fn g(n) -> int in 1..2:\n    1\nfn f(x):\n    g(x)\n",
                                 "fn g(n) -> int in 8..9:\n    8\nfn f(x):\n    g(x)\n")
        self.assertEqual(show(result_of(old, _During(old, new))), "1..2 | 8..9")
        old, new = self.programs("fn g(n) -> int in 1..2:\n    1\nfn f(x):\n    g(x)\n",
                                 "fn g(n, m) -> int in 8..9:\n    8\nfn f(x):\n    1\n")
        self.assertEqual(show(result_of(old, _During(old, new))), "1..2")

    def refused(self, *changes):
        runtime = Runtime(load(parse(self.OLD)))
        frame = runtime.enter(EntityID("f"))
        text = render_program(runtime.active.state)
        for old, new in changes:
            self.assertIn(old, text)
            text = text.replace(old, new)
        update = reconcile(runtime.active.state, text)
        with self.assertRaises(ContractRejected) as caught:
            runtime.activate(update)
        frame.release()
        runtime.activate(update)
        self.assertTrue(all(one.running for one in caught.exception.failures))
        return str(caught.exception)

    def test_a_function_that_gets_types(self):
        text = self.refused(("g(n):", "g(n: int):"), ("    g(x)", "    1"))
        self.assertIn("f is still running: n of g needs int and gets anything", text)

    def test_a_function_that_is_gone(self):
        old, new = self.programs("fn g(n: int):\n    n\nfn f(x: int):\n    g(x)\n", "fn f(x: int):\n    x\n")
        (failure,) = check_running(old.state, new.state, [EntityID("f")])
        self.assertEqual(failure.clause, "removed")
        self.assertIn("f is still running: g is gone (at ", str(failure))


class PeopleTests(unittest.TestCase):
    def test_facts_as_text(self):
        value, tag = facts.value, facts.tuple_of((facts.value("a"),))
        for fact, expected in (
            (facts.ANY, "anything"), (facts.INT, "int"), (value(5), "5"), ((facts.Range(1, 5),), "int in 1..5"),
            ((facts.Range(None, 5),), "int in ..5"), ((facts.Range(0, None),), "int in 0.."), (value(0), "0"),
            (value(None), "none"), (facts.BOOL, "false | true"), (value("a"), '"a"'), (value("a" * 29), f'"{"a" * 29}"'),
            (value("a" * 30), "str"), (value(b"a"), "bytes"), (facts.of_kind("str"), "str"), (tag, '("a",)'),
            (facts.tuple_of((value("a"), facts.INT)), '("a", ...)'), (facts.tuple_of((value("a"),), facts.INT), '("a", ...)'),
            (facts.tuple_of(()), "tuple"), (facts.tuple_of((facts.INT, value("a"))), "tuple"),
            (tuple(one for at in range(6) for one in value(f"{at}")), '"0" | "1" | "2" | "3" | "4" | "5"'),
            (tuple(one for at in range(7) for one in value(f"{at}")), '"0" | "1" | "2" | "3" | "4" | "5" | ...'),
            (value(2 ** 100 - 1), str(2 ** 100 - 1)), (value(2 ** 100), "2**100"), (value(-(2 ** 100)), "-2**100"),
        ):
            self.assertEqual(_fact_text(fact), expected)
        self.assertEqual(_type_text(IntRange(0)), "int in 0..")
        self.assertEqual(_type_text(IntRange(10 ** 5000)), "its type")

    def test_failures_are_records(self):
        with self.assertRaises(ContractRejected) as caught:
            Runtime(load(parse("fn f() -> int:\n    \"a\"\n")))
        (failure,) = caught.exception.failures
        self.assertIs(failure.running, False)
        self.assertEqual(failure.failed, IsKind("int"))
        same = Failure(**{name: getattr(failure, name) for name in failure.__dataclass_fields__ if name != "note"})
        self.assertEqual(same, failure)
        self.assertEqual(hash(same), hash(failure))
        with self.assertRaises(AttributeError):
            failure.running = True


if __name__ == "__main__":
    unittest.main()
