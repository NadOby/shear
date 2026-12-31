"""GH-304: conditions and policies in a ``with`` block (docs/checked_types.md section 7)."""

import random
import unittest
from itertools import product

from shear import ContractRejected, EntityID, Runtime, linear
from shear.conditions import NO_CLAUSES, code_of, holds, parts_of, problem, read_clauses
from shear.lang import Function, LanguageError, _decode, define, load, run
from shear.reconcile import reconcile
from shear.relations import Relation, relation_of
from shear.syntax import SourceError, parse, render, render_program
from shear.transforms import transform_with_mapping

PICK = """\
fn pick(items: tuple, i: int in 0..):
    with {
        requires: i < len(items),
    }
    items[i]
"""


def E(name):
    return EntityID(name)


def program(text):
    return load(parse(text))


def block(line, *clauses, body="1"):
    """A function with a ``with`` block."""
    inside = "".join(f"        {one},\n" for one in clauses)
    return f"fn {line}:\n    with {{\n{inside}    }}\n    {body}\n"


class Case(unittest.TestCase):
    def accept(self, text):
        return Runtime(program(text))

    def refuse(self, text, **facts):
        with self.assertRaises(ContractRejected) as caught:
            Runtime(program(text))
        found = dict(caught.exception.failures[0].facts())
        for name, expected in facts.items():
            self.assertEqual(found.get(name), expected, name)
        return caught.exception

    def assertFails(self, runtime, name, *args, **facts):
        with self.assertRaises(LanguageError) as caught:
            run(runtime, E(name), *args)
        origin, kind, detail, _ = caught.exception.error
        self.assertEqual((origin, kind), ("runtime", "contract_rejected"))
        for fact, expected in facts.items():
            self.assertEqual(dict(detail).get(fact), expected, fact)
        return caught.exception


class RequiresTests(Case):
    def test_a_wrong_call_is_refused_and_explained(self):
        error = self.refuse(PICK + "fn main():\n    pick((7, 8), 5)\n", clause="requires", contract=E("pick"),
                            result="violated", must_fix="caller", parameter=None, constraint=None,
                            condition=("lt", ("arg", "i"), ("len", ("arg", "items"))))
        self.assertEqual(error.failures[0].where[0], E("main"))
        self.assertIn("pick needs i < len(items), but i is 5; len(items) is 2", str(error))
        self.assertEqual(run(self.accept(PICK + "fn main():\n    pick((7, 8), 1)\n"), E("main")), 8)

    def test_unknown_is_refused_and_a_test_supplies_the_fact(self):
        self.refuse(PICK + "fn main(row: tuple, n: int in 0..):\n    pick(row, n)\n", result="unknown")
        self.accept(PICK + "fn main(row: tuple, n: int in 0..):\n    if n < len(row):\n        pick(row, n)\n    else:\n        none\n")
        self.refuse(PICK + "fn main(row: tuple, n: int in 0..):\n    if n <= len(row):\n        pick(row, n)\n    else:\n        none\n",
                    result="unknown")

    def test_a_failing_part_is_named(self):
        both = block("f(a: int, b: int)", "requires: 0 < a and a < b")
        error = self.refuse(both + "fn main(n: int in 1..):\n    f(n, 0)\n", result="violated",
                            failed=("lt", ("arg", "a"), ("arg", "b")))
        self.assertIn("a < b, but a is int in 1..; b is 0", str(error))
        self.refuse(both + "fn main(n: int, m: int):\n    f(n, m)\n", result="unknown",
                    failed=("lt", ("lit", 0), ("arg", "a")))
        # A wrong part counts more than one that is not known.
        self.refuse(both + "fn main(n: int):\n    f(n, n)\n", result="violated",
                    failed=("lt", ("arg", "a"), ("arg", "b")))

    def test_the_body_may_rely_on_the_condition(self):
        self.accept(PICK + block("main(row: tuple, n: int in 0..)", "requires: n + 1 < len(row)", body="pick(row, n + 1)"))
        self.refuse(PICK + block("main(row: tuple, n: int in 0..)", "requires: n + 1 < len(row)", body="pick(row, n + 2)"))

    def test_only_a_with_block(self):
        self.refuse(block("f(a)", "requires: a == 1") + "fn main():\n    f(2)\n", result="violated")
        self.accept(block("f(a)", "requires: a == 1") + "fn main():\n    f(1)\n")

    def test_a_condition_that_fails_does_not_hold(self):
        text = block("f(a)", "requires: a[0] == 1")
        self.refuse(text + "fn main():\n    f(())\n", result="violated")
        self.refuse(text + "fn main():\n    f(3)\n", result="violated")
        self.refuse(text + "fn main(t: tuple):\n    f(t)\n", result="unknown")
        self.accept(text + "fn main(t: tuple):\n    if len(t) > 0 and t[0] == 1:\n        f(t)\n    else:\n        2\n")
        self.refuse(block("f(a)", "requires: a == a + 0") + "fn main(t):\n    f(t)\n", result="unknown")
        self.refuse(block("f(a)", "requires: a") + "fn main():\n    f(3)\n", result="violated")
        self.accept(block("f(a: bool)", "requires: a") + "fn main():\n    f(true)\n")

    def test_code_that_never_runs_makes_no_claim(self):
        self.accept(PICK + block("main(a: int, b: int)", "requires: a < b",
                                 body="if b < a:\n        pick((), 3)\n    else:\n        1"))

    def test_the_host_apply_closures_and_trials_are_checked(self):
        runtime = self.accept(PICK + (
            "fn tried(items, i):\n    trial(pick(items, i), step = fn(): 2)\nfn step():\n    1\n"
            "fn use(items, i):\n    apply(ref(pick), (items, i))\n"
            "fn close(items, i):\n    let g = closure(k) captures(items): pick(items, k)\n    g(i)\n"
            "fn caught(items, i):\n    catch(apply(ref(pick), (items, i)))[0]\n"))
        for name in ("pick", "use", "close"):
            self.assertEqual(run(runtime, E(name), (7, 8), 1), 8)
            error = self.assertFails(runtime, name, (7, 8), 2, clause="requires", result="violated", contract=E("pick"),
                                     must_fix="caller", failed=("lt", ("arg", "i"), ("len", ("arg", "items"))))
            self.assertIn("pick needs i < len(items)", str(error))
        self.assertEqual(run(runtime, E("caught"), (7, 8), 2), "failed")
        self.assertEqual(run(runtime, E("tried"), (7, 8), 1, may_activate=True), 8)
        with self.assertRaises(LanguageError) as caught:
            run(runtime, E("tried"), (7, 8), 2, may_activate=True)
        self.assertEqual(caught.exception.error[1], "contract_rejected")
        self.refuse(PICK + "fn close():\n    let g = closure(k) captures(): pick((), k)\n    g(1)\n", result="violated")
        unsure = self.accept(block("f(a)", "requires: a < 3"))
        self.assertFails(unsure, "f", "text", result="unknown")


class GuaranteeTests(Case):
    def test_a_guarantee_is_proven_and_used(self):
        smaller = block("half(n: int in 0..) -> int", "guarantees: result <= n", body="if n < 2:\n        n\n    else:\n        1 + half(n - 2)")
        self.accept(smaller)
        self.accept(PICK + smaller + "fn main(t: tuple, n: int in 0..):\n    if n < len(t):\n        let m = half(n)\n"
                    "        if m < 0:\n            0\n        else:\n            pick(t, m)\n    else:\n        0\n")
        error = self.refuse(smaller.replace("1 + half", "3 + half"), clause="guarantees", must_fix="function",
                            result="unknown", contract=E("half"))
        self.assertIn("half promises result <= n", str(error))
        self.refuse(block("f(n: int)", "guarantees: n < result", body="n"), result="violated", clause="guarantees")

    def test_sums_of_several_names(self):
        copy = block("copy(e: tuple, i: int in 0.., acc: tuple) -> tuple", "requires: i <= len(e)",
                     "guarantees: len(result) == len(acc) + len(e) - i",
                     body="if i < len(e):\n        copy(e, i + 1, acc ++ (e[i],))\n    else:\n        acc")
        runtime = self.accept(copy + block("all(e: tuple) -> tuple", "guarantees: len(result) == len(e)", body="copy(e, 0, ())"))
        self.assertEqual(run(runtime, E("all"), (1, 2, 3)), (1, 2, 3))
        for wrong in (copy.replace("(e[i],)", "(e[i], 1)"), copy.replace("i < len(e)", "i + 1 < len(e)"),
                      copy.replace("requires: i <= len(e),\n", ""), copy.replace("        acc\n", "        ()\n")):
            self.assertNotEqual(wrong, copy)
            self.refuse(wrong)

    def test_every_way_out_is_proven(self):
        self.accept(block("top(a: int, b: int) -> int", "guarantees: a <= result and b <= result and (result == a or result == b)",
                          body="if a < b:\n        b\n    else:\n        a"))
        self.refuse(block("top(a: int, b: int) -> int", "guarantees: a <= result and b <= result",
                          body="if a < b:\n        a\n    else:\n        b"))
        self.accept(block("f(a: int)", "guarantees: result == a", body='if a < 0:\n        raise("x", a)\n    else:\n        a'))

    def test_a_guarantee_about_parts(self):
        pair = block("pair(a: int, b: int) -> tuple", "guarantees: result[0] <= result[1] and len(result) == 2",
                     body="if a < b:\n        (a, b)\n    else:\n        (b, a)")
        self.accept(pair)
        self.refuse(pair.replace("(b, a)", "(a, b)"))
        self.accept(pair + block("low(p: int, q: int)", "requires: p <= q")
                    + "fn main(a: int, b: int):\n    let p = pair(a, b)\n    if inspect(p[0])[0] == \"int\" and inspect(p[1])[0] == \"int\":\n"
                      "        low(p[0], p[1])\n    else:\n        0\n")

    def test_two_calls_are_two_results(self):
        text = "cell c: int = 1\nfn next() -> int:\n    c += 1\n" + block("same(a: int, b: int)", "requires: a == b")
        self.refuse(text + "fn main():\n    same(next(), next())\n", result="unknown")
        self.refuse(text + "fn main():\n    same(c, c)\n", result="unknown")
        self.accept(text + "fn main():\n    let a = next()\n    same(a, a)\n")

    def test_one_node_in_two_places_is_two_results(self):
        # Text never makes such a graph, but the machine runs it: ``next`` is called twice.
        state = program("cell c: int = 1\nfn next() -> int:\n    c += 1\n" + block("same(a: int, b: int)", "requires: a == b")
                        + "fn main():\n    same(next(), 5)\n")
        entity, held = next((node, relation) for node in state.owned_children(E("main"))
                            if (relation := relation_of(state.values[node])).kind == "call" and relation.roles["args"])
        first = held.roles["args"][0]
        shared = Relation(held.kind, {**held.roles, "args": (first, first)}, held.payload)
        state = transform_with_mapping(state, {entity: shared}, {one: one for one in state.values}).destination
        with self.assertRaises(ContractRejected) as caught:
            Runtime(state)
        self.assertEqual(caught.exception.failures[0].result.value, "unknown")

    def test_a_promise_counts_only_where_the_call_happened(self):
        text = block("big(x: int) -> int", "guarantees: 10 <= x", body='if 10 <= x:\n        x\n    else:\n        raise("small", x)')
        text += block("need(x: int)", "requires: 10 <= x")
        self.accept(text + "fn main(x: int):\n    let y = big(x)\n    need(x)\n")
        self.accept(text + "fn main(x: int):\n    big(x)\n    need(x)\n")
        self.refuse(text + "fn main(x: int, c):\n    if c == 3:\n        big(x)\n    else:\n        need(x)\n", result="unknown")


class KnowledgeTests(Case):
    """What the checker can and cannot conclude for ``need(ARGS)`` in a function of a, b, c and t, u."""

    def verdict(self, condition, args, body="{}", types="a: int, b: int, c: int, t: tuple, u: tuple"):
        names = ", ".join("xyz"[:len(args.split("; "))])
        text = block(f"need({names})", f"requires: {condition}")
        call = f"need({args.replace('; ', ', ')})"
        try:
            Runtime(program(text + f"fn main({types}):\n    {body.format(call)}\n"))
        except ContractRejected as error:
            return error.failures[0].result.value
        return "satisfied"

    def test_table(self):
        when = "if {}:\n        {{}}\n    else:\n        0"
        for condition, args, test, expected in (
            ("x < y", "a; b", "a < b", "satisfied"),
            ("x < y", "a; b", "a <= b", "unknown"),
            ("x < y", "a; b", "b < a", "violated"),
            ("x < y", "a; b", "a + 1 <= b", "satisfied"),
            ("x < y", "a; b", "a <= b and a != b", "satisfied"),
            ("x < y", "a; b", "a < c and c < b", "satisfied"),
            ("x + 2 <= y", "a; b", "a < c and c < b", "satisfied"),
            ("x + 3 <= y", "a; b", "a < c and c < b", "unknown"),
            ("x < y", "a; b", "a < c or c < b", "unknown"),
            ("x < y", "a; b", "a + 5 < b or a + 3 < b", "satisfied"),
            ("x < y or y < x", "a; b", "a != b", "satisfied"),
            ("x != y", "a; b", "a < b", "satisfied"),
            ("x != y", "a; b", "a == b", "violated"),
            ("x == y", "a; b", "a == b", "satisfied"),
            ("x == y", "a; b", "a <= b and b <= a", "satisfied"),
            ("x == y", "a; b", "a <= b", "unknown"),
            ("not x < y", "a; b", "b <= a", "satisfied"),
            ("0 < x", "b - a", "a < b", "satisfied"),
            ("x == y", "a + b; b + a", "true", "satisfied"),
            ("x == y", "a * b; b * a", "true", "satisfied"),
            ("x < y", "a * b; c", "a * b < c", "satisfied"),
            ("x * 2 < y", "a; b", "a + a < b", "satisfied"),
            ("x + x == y", "a; 2 * a", "true", "satisfied"),
            ("x + x == y", "a; b", "true", "unknown"),
            ("x + x == y", "a; 2 * b + 1", "true", "violated"),
            ("len(x) == y", "t ++ u; len(u) + len(t)", "true", "satisfied"),
            ("len(x) == y", "(a, b); 2", "true", "satisfied"),
            ("len(x) < len(y)", "t[1:]; t", "len(t) > 0", "satisfied"),
            ("len(x) == y", "t[a:b]; b - a", "true", "satisfied"),
            ("len(x) == len(y)", "t; u", "t == u", "satisfied"),
            ("len(x) == 0", "t", "t == ()", "satisfied"),
            ("x == ()", "t", "len(t) < 1", "satisfied"),
            ("x == ()", "t", "len(t) < 2", "unknown"),
            ("x == y", "t; t", "true", "satisfied"),
            ("x == y", "t; u", "true", "unknown"),
            ("x[0] < x[1]", "(a, b)", "a < b", "satisfied"),
            ("x[0] < x[1]", "(b, a)", "a < b", "violated"),
            ("x[y] == x[y]", "t; a", "0 <= a and a < len(t)", "unknown"),
            ("len(x[0:y]) == y", "t; a", "0 <= a and a <= len(t)", "satisfied"),
            ("len(x[0:y]) == y", "t; a", "a <= len(t)", "unknown"),
            ("x < y", "len(t); len(u)", "len(t) < len(u)", "satisfied"),
            ("true", "a", "true", "satisfied"),
            ("false", "a", "true", "violated"),
            ("(x < y) == true", "1; 2", "true", "satisfied"),
        ):
            with self.subTest(condition=condition, args=args, test=test):
                self.assertEqual(self.verdict(condition, args, when.format(test)), expected)

    def test_names_for_values_and_conditions(self):
        for body in ("let ok = a < b\n    if ok:\n        {}\n    else:\n        0",
                     "let d = b - a\n    if d > 0:\n        {}\n    else:\n        0",
                     "let p = (a, b)\n    if p[0] < p[1]:\n        {}\n    else:\n        0",
                     "let p = (1, (a, b))\n    if p[1][0] < p[1][1]:\n        {}\n    else:\n        0"):
            with self.subTest(body=body):
                self.assertEqual(self.verdict("x < y", "a; b", body), "satisfied")
                self.assertEqual(self.verdict("x + 1 < y", "a; b", body), "unknown")

    def test_types_profit_from_relations(self):
        need = "fn need(n: int in 1..9):\n    n\n"
        self.accept(need + "fn main(a: int, b: int):\n    if a < b and b < a + 10:\n        need(b - a)\n    else:\n        0\n")
        self.refuse(need + "fn main(a: int, b: int):\n    if a < b and b < a + 11:\n        need(b - a)\n    else:\n        0\n")
        self.refuse(need + "fn main(a: int, b: int):\n    if a <= b and b < a + 10:\n        need(b - a)\n    else:\n        0\n")


class CheckTests(Case):
    TEXT = block("f(a: int in 0.., b: int)", "requires: a < b", "on_unknown: check", body="b - a")

    def test_what_is_not_known_is_checked_when_it_happens(self):
        runtime = self.accept(self.TEXT + "fn main(x, y):\n    f(x, y)\nfn late(x, y):\n    let r = f(x, y)\n    r + 1\n")
        self.assertEqual(run(runtime, E("main"), 1, 3), 2)
        self.assertEqual(run(runtime, E("late"), 1, 3), 3)
        for name in ("main", "late"):
            self.assertFails(runtime, name, 3, 1, clause="requires", result="violated", condition=("lt", ("arg", "a"), ("arg", "b")))
            self.assertFails(runtime, name, -1, 1, parameter="a")
            self.assertFails(runtime, name, "x", 1, parameter="a")

    def test_what_is_certainly_wrong_is_still_refused(self):
        self.refuse(self.TEXT + "fn main():\n    f(3, 1)\n", result="violated")
        self.refuse(self.TEXT + "fn main():\n    f(-3, 1)\n", result="violated", parameter="a")
        self.refuse(self.TEXT + "fn main():\n    f(3)\n", clause="arity")
        self.refuse(self.TEXT.replace("on_unknown: check", "on_unknown: refuse") + "fn main(x):\n    f(1, x)\n", result="unknown")

    def test_a_guarantee_is_always_proven(self):
        self.refuse(block("f(a: int)", "guarantees: 0 < result", "on_unknown: check", body="a"), clause="guarantees")

    def test_proven_calls_are_not_checked(self):
        from unittest import mock
        runtime = self.accept(self.TEXT + "fn sure():\n    f(1, 3)\nfn unsure(x):\n    f(1, x)\n")
        with mock.patch("shear.conditions.holds", return_value=False) as asked:
            self.assertEqual(run(runtime, E("sure")), 2)
            asked.assert_not_called()
            self.assertFails(runtime, "unsure", 3)
            asked.assert_called_once()

    def test_old_code_that_calls_a_newer_version_is_checked(self):
        # Each ``main`` proves its own call. The new version needs more than the old one knows.
        old = "fn step():\n    1\n" + block("f(a: int)", "requires: 0 < a", "on_unknown: check", body="a")
        main = "fn main(x: int):\n    if 0 < x:\n        step()\n        let r = f(x)\n        r\n    else:\n        0\n"
        from unittest import mock
        from shear import machine
        for x, expected in ((9, 9), (3, None)):
            runtime = Runtime(program(old + main))
            newer = reconcile(runtime.active.state, old.replace("0 < a", "5 < a") + main.replace("0 < x", "5 < x"))
            original = machine._open

            def opened(activation, args, *more, **others):
                result = original(activation, args, *more, **others)
                if activation.entity == E("step"):
                    runtime.activate(newer)
                return result

            with mock.patch.object(machine, "_open", opened):
                if expected is None:
                    self.assertFails(runtime, "main", x, failed=("lt", ("lit", 5), ("arg", "a")))
                else:
                    self.assertEqual(run(runtime, E("main"), x), expected)


class UpdateTests(Case):
    STEP = "fn step():\n    1\n"
    MAIN = "fn main(t: tuple):\n    if len(t) > 1:\n        step()\n        let r = f(t)\n        need(r)\n    else:\n        0\n"
    F = block("f(t: tuple) -> int", "requires: 0 < len(t)", "guarantees: result == len(t)", body="len(t)")
    NEED = block("need(n: int)", "requires: 0 < n", body="n")

    def update(self, old, new):
        """Activate ``new`` while ``main`` of ``old`` is in ``step``."""
        from unittest import mock
        from shear import machine
        runtime = Runtime(program(old))
        newer = reconcile(runtime.active.state, new)
        outcome = []
        original = machine._open

        def opened(activation, args, *more, **others):
            result = original(activation, args, *more, **others)
            if activation.entity == E("step") and not outcome:
                try:
                    runtime.activate(newer)
                    outcome.append(None)
                except ContractRejected as error:
                    outcome.append(error)
            return result

        with mock.patch.object(machine, "_open", opened):
            run(runtime, E("main"), (1, 2, 3))
        return outcome[0], runtime, newer

    def test_running_code_limits_an_update(self):
        old = self.STEP + self.F + self.NEED + self.MAIN
        less = old.replace("requires: 0 < len(t)", "requires: true")
        more = old.replace("requires: 0 < len(t)", "requires: 1 < len(t)")
        self.assertIsNone(self.update(old, less)[0])
        self.assertIsNone(self.update(old, more)[0])  # main knows even that
        too_much = old.replace("requires: 0 < len(t)", "requires: 4 < len(t)").replace("len(t) > 1", "len(t) > 4")
        error, runtime, newer = self.update(old, too_much)
        self.assertTrue(error.failures[0].running)
        self.assertIn("main is still running: f needs 4 < len(t)", str(error))
        runtime.activate(newer)  # main has finished

    def test_running_code_keeps_what_it_was_promised(self):
        old = self.STEP + self.F + self.NEED + self.MAIN
        weaker = (self.STEP + self.F.replace("result == len(t)", "result <= len(t)").replace("    len(t)\n", "    0\n")
                  + self.NEED + self.MAIN.replace("need(r)", "r"))
        error, *_ = self.update(old, weaker)
        self.assertEqual((error.failures[0].contract, error.failures[0].running), (E("need"), True))
        same = old.replace("result == len(t)", "len(t) == result")
        self.assertIsNone(self.update(old, same)[0])

    def test_a_new_promise_does_not_cover_an_old_result(self):
        main = "fn main(t: tuple):\n    let r = f(t)\n    step()\n    need(r)\n"
        f = block("f(t: tuple) -> int", "guarantees: 0 < result", body="1")
        old = self.STEP + f + self.NEED + main
        new = self.STEP + f.replace("0 < result", "5 < result").replace("    1\n", "    6\n") + self.NEED.replace("0 < n", "5 < n") + main
        error, *_ = self.update(old, new)
        self.assertEqual((error.failures[0].contract, error.failures[0].running), (E("need"), True))

    def test_adding_changing_and_removing_a_block(self):
        plain, other = "fn f(a):\n    1\n", "fn main():\n    f(2)\n"
        state = program(plain + other)
        with_block = block("f(a)", "requires: a == 2")
        for text in (with_block + other, block("f(a)", "requires: a < 3") + other, plain + other):
            state = reconcile(state, text).destination
            self.assertEqual(render_program(state), render_program(program(text)))
            Runtime(state)
        with self.assertRaises(ContractRejected):
            Runtime(reconcile(state, block("f(a)", "requires: a == 3") + other).destination)


class TextTests(Case):
    def test_a_block_prints_as_it_is_written(self):
        text = """\
record Edge(to: str, tier: int)

fn f(e: Edge, i: int, `if`) -> tuple:
    with {
        requires: e.tier < i and (i < 5 or `if` != 3) and len(e[1:]) == 1,
        guarantees: result == (i, "a,}") or len(result) <= i * 2 + 1,
        on_unknown: check,
    }
    let x = i
    (x, "a,}")
"""
        self.assertEqual(render_program(program(text)), text)
        self.assertEqual(render(program(text), E("f")), text.split("\n\n", 1)[1])

    def test_ways_to_write_it(self):
        one = parse(block("f(a, b)", "requires: a < b", "on_unknown: refuse"))
        for text in ("fn f(a, b):\n    with { requires: a < b, on_unknown: refuse }\n    1\n",
                     "fn f(a, b):\n    with {\n  on_unknown: refuse,\n\n  # why\n        requires: a\n   < b }\n    1\n"):
            self.assertEqual(parse(text), one)
        self.assertEqual(run(self.accept("fn f(with):\n    let result = with\n    result\n"), E("f"), 3), 3)

    def test_mistakes(self):
        for clauses, message in (
            ("requries: true", "expected a clause (requires, guarantees, on_unknown), found 'requries'"),
            ("", "expected a clause"),
            ("requires: true, requires: true", "already written"),
            ("requires true", "expected ':'"),
            ("requires: a < 1 on_unknown: check", "expected ',' or '}'"),
            ("on_unknown: allow", "expected 'refuse' or 'check'"),
            ("requires: g(a)", "cannot call a function"),
            ("requires: c == 1", "cannot read a cell"),
            ("requires: a(1)", "cannot call a function"),
            ("requires: result == 1", "unknown name 'result'"),
            ("requires: b == 1", "unknown name 'b'"),
            ("requires: ref(g) == a", "cannot use ref"),
            ("requires: catch(a)", "cannot use catch"),
            ('requires: raise("a", a)', "cannot use raise"),
        ):
            with self.subTest(clauses=clauses):
                with self.assertRaises(SourceError) as caught:
                    parse(f"cell c: int = 1\nfn g(x):\n    x\nfn f(a):\n    with {{ {clauses} }}\n    a\n")
                self.assertIn(message, str(caught.exception))
                self.assertEqual(caught.exception.line, 5)
        for text, message in (
            ("fn f(a):\n    a\n    with { requires: true }\n    1\n", "must come first"),
            ("fn f(a):\n    if a:\n        with { requires: true }\n        1\n    else:\n        2\n", "must come first"),
            ("fn f(a):\n    with { requires: true }\n", "needs a body"),
            ("fn f(a):\n    with { requires: true\n    1\n", "'{' is never closed"),
            ("fn f(result):\n    with { guarantees: true }\n    1\n", "'result' is the result"),
            ("cell result: int = 1\nfn f():\n    with { guarantees: true }\n    1\n", "'result' is the result"),
        ):
            with self.subTest(text=text):
                with self.assertRaises(SourceError) as caught:
                    parse(text)
                self.assertIn(message, str(caught.exception))

    def test_a_block_that_text_cannot_say_is_a_comment(self):
        state = program(block("f(a)", "requires: a == 1", "guarantees: result == 1"))
        state = define(state, {E("result"): Function((), ("lit", 1))}).destination
        self.assertIn("fn f(a):\n    # with: not expressible in the syntax\n    1\n", render_program(state))


class StoredTests(Case):
    def stored(self, clauses):
        state = program(block("f(a)", "requires: a == 1"))
        entity = E("f.signature")
        held = relation_of(state.values[entity])
        broken = Relation(held.kind, held.roles, ((("a", None),), None, clauses))
        return transform_with_mapping(state, {entity: broken}, {one: one for one in state.values}).destination

    def test_a_block_that_means_nothing_is_refused(self):
        Runtime(self.stored((("requires", ("lit", True)),)))
        for clauses in (1, ((),), (("requries", ("lit", True)),), (("on_unknown", "allow"),), (("requires", 3),),
                        (("requires", ("arg", "b")),), (("requires", ("call", "f", 1)),), (("requires", ("lt", ("lit", 1))),),
                        (("requires", ("lit", True)), ("requires", ("lit", True))), (("requires", ("arg", "result")),)):
            with self.subTest(clauses=clauses):
                with self.assertRaises(ContractRejected) as caught:
                    Runtime(self.stored(clauses))
                self.assertIn("cannot be read", str(caught.exception))
                self.assertNotIn("with", render_program(self.stored(clauses)))

    def test_programs_without_a_block_are_stored_as_before(self):
        held = relation_of(parse("fn f(a: int):\n    a\n").values[E("f.signature")])
        self.assertEqual(len(_decode(held.payload)), 2)

    def test_conditions(self):
        self.assertIsNone(problem(("lt", ("arg", "a"), ("lit", ("x",))), ("a",)))
        self.assertEqual(read_clauses((), ()), NO_CLAUSES)
        a, b, c = ("lit", 1), ("lit", 2), ("arg", "a")
        both = ("if", ("if", a, b, ("lit", False)), c, ("lit", False))
        self.assertEqual(list(parts_of(both)), [a, b, c])
        self.assertEqual(list(parts_of(("if", a, b, ("lit", 0)))), [("if", a, b, ("lit", 0))])
        self.assertEqual(code_of(both).roles["then"].source, c)

    def test_the_check_is_a_function(self):
        less = ("lt", ("arg", "a"), ("lit", 3))
        self.assertIs(holds(("a",), less, (1,)), True)
        self.assertIs(holds(("a",), less, (3,)), False)
        self.assertIsNone(holds(("a",), less, ("x",)))
        self.assertIsNone(holds(("a",), ("arg", "a"), (1,)))
        # 1 and true are different conditions.
        self.assertIs(holds((), ("eq", ("lit", 1), ("lit", 1)), ()), True)
        self.assertIs(holds((), ("eq", ("lit", 1), ("lit", True)), ()), False)


class LinearTests(unittest.TestCase):
    def test_small_cases(self):
        a, b, c = map(linear.atom, "abc")
        zero, one = linear.number(0), linear.number(1)
        for relations, expected in (
            ((), False),
            (linear.less(one, zero), True),
            (linear.less(zero, one), False),
            ((*linear.less(a, b), *linear.less(b, a)), True),
            ((*linear.at_most(a, b), *linear.at_most(b, a)), False),
            ((*linear.at_most(a, b), *linear.at_most(b, a), *linear.different(a, b)), True),
            ((*linear.less(a, b), *linear.less(b, a + 1)), True),  # nothing between two neighbours
            ((*linear.less(a, b), *linear.less(b, a + 2)), False),
            (linear.equal(a.times(2), b.times(2) + 1), True),
            (linear.equal(a.times(2), b.times(2) + 2), False),
            ((*linear.less(a, b), *linear.less(b, c), *linear.less(c, a + 2)), True),
            ((*linear.at_most(zero, a), *linear.less(a, linear.number(2)), *linear.different(a, zero),
              *linear.different(a, one)), True),
            ((*linear.at_most(zero, a), *linear.less(a, linear.number(3)), *linear.different(a, zero),
              *linear.different(a, one)), False),
            (linear.different(a, a), True),
        ):
            with self.subTest(relations=relations):
                self.assertEqual(linear.contradictory(relations), expected)

    def test_forms(self):
        a, b = map(linear.atom, "ab")
        self.assertEqual(a + b - a, b)
        self.assertEqual((a + 1).times(0), linear.NOTHING)
        self.assertEqual((a + 2).times(3) - 1, a.times(3) + 5)
        self.assertEqual(sorted((a + b).atoms()), ["a", "b"])

    def test_nothing_with_a_solution_is_contradictory(self):
        rng = random.Random(304)
        box = [dict(zip("abc", point)) for point in product(range(-3, 4), repeat=3)]
        proven = 0
        for _ in range(1500):
            relations = []
            for _ in range(rng.randrange(1, 7)):
                form = linear.number(rng.randrange(-4, 5))
                for name in "abc":
                    form += linear.atom(name).times(rng.choice((0, 0, 1, -1, 2, -3)))
                relations.append((rng.choice(("le", "le", "ne")), form))

            def solves(point):
                sums = [(kind, form.constant + sum(factor * point[name] for name, factor in form.terms))
                        for kind, form in relations]
                return all(found <= 0 if kind == "le" else found != 0 for kind, found in sums)

            if linear.contradictory(relations):
                proven += 1
                self.assertFalse(any(map(solves, box)), relations)
        self.assertGreater(proven, 50)

    def test_too_much_work_proves_nothing(self):
        rng = random.Random(1)
        names = [linear.atom(at) for at in range(14)]
        relations = []
        for _ in range(60):
            form = linear.number(-1)
            for name in rng.sample(names, 6):
                form += name.times(rng.choice((-3, -2, 2, 3, 5)))
            relations.append(("le", form))
        self.assertFalse(linear.contradictory(relations))
        huge = linear.number(2 ** 600)
        self.assertFalse(linear.contradictory((*linear.less(linear.atom("a"), huge), *linear.less(huge, linear.atom("a")))))


if __name__ == "__main__":
    unittest.main()
