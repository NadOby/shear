"""GH-304: conditions and policies in a ``with`` block (docs/checked_types.md section 7)."""

import os
import random
import subprocess
import sys
import time
import unittest
from collections import Counter
from dataclasses import FrozenInstanceError
from itertools import product
from math import gcd
from unittest import mock

from shear import ContractRejected, EntityID, Runtime, bytecode, contracts, linear, machine
from shear.conditions import NO_CLAUSES, Clauses, code_of, holds, parts_of, problem, read_clauses
from shear.lang import Function, LanguageError, _decode, define, load, run
from shear.reconcile import ReconcileError, reconcile
from shear.relations import Relation, relation_of
from shear.syntax import SourceError, parse, render, render_program
from shear.syntax.types import Signature, signature_relation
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


class CasesTests(Case):
    """Promises that say something else in each case."""

    LESS = block("less(x: none | int) -> none | int", "guarantees: result == none if x == none else result <= x", body="x")
    NEED = block("need(x: none | int, y: none | int)", "requires: y == none if x == none else y <= x", body="0")

    def test_a_promise_is_passed_on(self):
        chain = block("twice(x: none | int) -> none | int", "guarantees: result == none if x == none else result <= x",
                      body="less(less(x))")
        self.accept(self.LESS + chain)
        self.accept(self.LESS + chain.replace("less(less(x))", "less(less(less(less(x))))"))
        self.accept(self.LESS + self.NEED + "fn main(x: none | int):\n    let a = less(x)\n    let b = less(a)\n    need(x, b)\n")
        self.refuse(self.LESS + self.NEED + "fn main(x: none | int):\n    let a = less(x)\n    let b = less(a)\n    need(b, x)\n")
        self.refuse(self.LESS + chain.replace("result <= x", "result < x"))

    def test_a_promise_needs_its_call(self):
        call = "fn main(x: none | int, y: none | int, d: bool):\n    let a = less(x) if d else y\n    need(x, a)\n"
        self.refuse(self.LESS + self.NEED + call)
        self.accept(self.LESS + self.NEED + call.replace("need(x, a)", "need(x, a) if d else 0").replace(
            "less(x) if d else y", "less(x)"))

    def test_a_call_that_may_not_have_happened_says_nothing_about_its_argument(self):
        some = block("some(x: none | int) -> none | int", "guarantees: x != none", body='raise("none", x) if x == none else x')
        need = block("need(x: none | int, d: bool)", "requires: x != none if d else true", body="0")
        main = "fn main(x: none | int, d: bool, e: bool):\n    let a = some(x) if e else 1\n    need(x, d)\n"
        for call in ("some(x)", "some(some(x))"):
            with self.subTest(call=call):
                self.refuse(some + need + main.replace("some(x)", call))
                self.accept(some + need + main.replace("some(x) if e else 1", call))
                self.accept(some + need + main.replace("need(x, d)", "need(x, d) if e else 0").replace("some(x) if e else 1", call))

    def test_a_claim_without_cases_knows_as_much(self):
        some = block("some(x: none | int) -> int", "guarantees: x != none", body='raise("none", 0) if x == none else x')
        need = block("need(x: none | int, d: bool)", "requires: x != none", body="0")
        main = "fn main(a: none | int, d: bool):\n    let b = some(a)\n    need(a, d)\n"
        for condition in ("x != none", "x != none if d else x != none", "x != none if d else true"):
            for call in ("some(a)", "less(some(a))"):
                with self.subTest(condition=condition, call=call):
                    text = self.LESS + some + need.replace("requires: x != none", "requires: " + condition) + main.replace("some(a)", call)
                    self.accept(text)
                    self.refuse(text.replace(f"let b = {call}", f"let b = {call} if d else 1").replace("need(a, d)", "need(a, not d)"))

    def test_a_guarantee_can_show_that_a_claim_is_wrong(self):
        zero = block("zero(x: none | int) -> int", "guarantees: x == none", body='0 if x == none else raise("no", 0)')
        main = "fn main(a: none | int):\n    let b = zero(a)\n    need(a)\n"
        for condition in ("x == 5", "x != none"):
            need = block("need(x)", f"requires: {condition}", "on_unknown: check", body="0")
            with self.subTest(condition=condition):
                error = self.refuse(zero + need + main, result="violated", contract=E("need"))
                self.assertIn(f"need needs {condition}, but x is none (at", str(error))
                self.accept(zero + need + main.replace("let b = zero(a)", "let b = 0"))

    def test_several_conditions_in_a_case(self):
        for condition in ("true if result == none else i <= result and result < len(items)",
                          "result == none or (i <= result and result < len(items))",
                          "not (i > result or result >= len(items)) if result != none else true"):
            find = block("find(items: tuple, value, i: int in 0..) -> none | int in 0..", f"guarantees: {condition}",
                         body="(i if items[i] == value else find(items, value, i + 1)) if i < len(items) else none")
            with self.subTest(condition=condition):
                self.accept(find)
                self.refuse(find.replace("value, i + 1", "value, 0"))
                self.refuse(find.replace("(i if", "(i + 1 if"))
                self.refuse(find.replace("else none", "else i"))

    def test_a_case_that_is_false(self):
        need = block("need(x: none | int, y: none | int)", "requires: not (y != none if x == none else y > x)", body="0")
        self.accept(self.LESS + need + "fn main(x: none | int):\n    need(x, less(x))\n")
        self.refuse(self.LESS + need + "fn main(x: none | int):\n    need(less(x), x)\n")

    def test_a_call_in_an_argument_has_happened(self):
        main = "fn main(x: none | int, y: none | int, d: bool):\n    need(x, less(less(x) if d else y))\n"
        self.refuse(self.LESS + self.NEED + main)
        self.accept(self.LESS + self.NEED + main.replace(" if d else y", ""))
        self.refuse(self.LESS + self.NEED + main.replace("less(x) if d else y", "less(y)"))

    def test_a_part_of_a_result(self):
        step = ("record Step(done: bool, left: none | int)\n" + block(
            "step(x: none | int) -> Step", "guarantees: result.left == none if x == none else result.left <= x",
            body="[true, x]"))
        main = "fn main(x: none | int):\n    let a = step(x)\n    let b = step(a.left)\n    need(x, b.left)\n"
        self.accept(step + self.NEED + main)
        self.refuse(step + self.NEED + main.replace("step(x)", "step(4)"))
        self.refuse(step + self.NEED + main.replace("need(x, b.left)", "need(b.left, a.left)"))

    def test_what_is_known_of_a_later_name(self):
        pair = "record Pair(a: none | int, b: none | int)\n"
        main = "fn main(p: Pair):\n    let q = p\n    let r = q.b\n    if p.b == none:\n        0\n    else:\n        whole(r)\n"
        whole = "fn whole(n: int):\n    0\n"
        self.accept(pair + whole + main)
        self.refuse(pair + whole + main.replace("p.b == none", "p.a == none"))
        self.accept(pair + whole + main.replace("whole(r)", "whole(q.b)"))
        self.accept(pair + whole + main.replace("if p.b == none", "if r == none").replace("whole(r)", "whole(p.b)"))

    def test_no_value_differs_from_itself(self):
        pick = block("pick(d: bool, x: none | int, y: none | int) -> none | int",
                     "guarantees: result == x or result == y", body="x if d else y")
        self.accept(pick)
        self.refuse(pick.replace("x if d else y", "x if d else 1"))
        never = block("never()", "requires: false")
        self.accept(never + "fn main(x):\n    never() if x != x else 0\n")
        self.refuse(never + "fn main(x, y):\n    never() if x != y else 0\n")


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

    def test_many_guards_do_not_hide_a_plain_claim(self):
        """``m == 0`` is excluded for many numbers that the claim does not speak of."""
        names = [f"m{at:02}" for at in range(20)]
        for kind, guards, claim, wrong in (
            ("int", ("x < y", "y < x"), "x == y", "x < y"),
            # With limits each guard could matter. Of 8 distances one is left.
            ("int in -5..5", ("x < y", "y + 7 < x", *(f"x == y + {at}" for at in range(7))), "x == y + 7", "x == y + 6"),
        ):
            params = ", ".join(f"{name}: {kind}" for name in names)
            text, inside = f"fn main({params}, x: int, y: int):\n", "    "
            for guard in (*(f"{name} == 0" for name in names), *guards):
                text += f"{inside}if {guard}:\n{inside}    0\n{inside}else:\n"
                inside += "    "
            self.accept(block("need(x, y)", f"requires: {claim}") + text + f"{inside}need(x, y)\n")
            self.refuse(block("need(x, y)", f"requires: {wrong}") + text + f"{inside}need(x, y)\n")

    def test_an_error_says_if_the_search_gave_up(self):
        need, typed = block("need(x, y)", "requires: x < y"), "fn need(x: int in 1.., y):\n    x\n"
        # The checker remembers its answers, so each program has names of its own.
        main = "fn main({0}: int, b: int):\n    {1}\n"
        for needs, call in ((need, "need({0}, b)"), (typed, "need({0} - b, b)")):
            text = needs + main.format("a", call.format("a"))
            self.assertNotIn("gave up", str(self.refuse(text, result="unknown", gave_up=None)))
            text = needs + main.format("c", call.format("c"))
            with mock.patch.object(linear, "contradictory", return_value=None):
                error = self.refuse(text, result="unknown", gave_up=True)
            self.assertIn("the check gave up after too much work (at main/", str(error))
        # A claim that is wrong does not say so, and neither does the next one.
        with mock.patch.object(linear, "contradictory", return_value=None):
            self.refuse(typed + main.format("d", "need(0, b)"), result="violated", gave_up=None)
        # Other failures are not about integers.
        self.refuse(need + main.format("d", "need(1)"), clause="arity", gave_up=None)
        for needs, call in ((need, "(need({0}, b), need(b, {0}))"), (typed, "(need({0} - b, b), need(b - {0}, b))")):
            asked = []

            def first(relations, whole=linear.contradictory):
                asked.append(whole(relations))
                return None if len(asked) == 1 else asked[-1]

            with mock.patch.object(linear, "contradictory", side_effect=first), self.assertRaises(ContractRejected) as caught:
                Runtime(program(needs + main.format("e", call.format("e"))))
            self.assertEqual([failure.gave_up for failure in caught.exception.failures], [True, False])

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
            # Products of sums are multiplied out.
            ("x == y", "a * (b + c); a * b + a * c", "true", "satisfied"),
            ("x == y", "(a + 2) * (b - 3); a * b - 3 * a + 2 * b - 6", "true", "satisfied"),
            ("x == y", "(a + 2) * (b - 3); a * b - 3 * a + 2 * b - 5", "true", "violated"),
            ("x == y", "2 * a * (3 * b); 6 * (a * b)", "true", "satisfied"),
            ("x == y", "2 * a * (3 * b); 5 * (a * b)", "true", "unknown"),
            ("x == y", "a * (b + b); 2 * c", "c == a * b", "satisfied"),
            ("x == y", "(a + b) * (a - b); a * a - b * b", "true", "satisfied"),
            ("x == y", "a * (b + 1) * c; a * b * c + a * c", "true", "satisfied"),
            ("x < y", "a * (b + 1); a * b", "a < 0", "satisfied"),
            ("x < y", "a * (b + 1); a * b", "a < 1", "unknown"),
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
            ("x != y", "t; u", "len(t) < 1 and len(u) < 1", "violated"),
            # An inline if, with and without a known test.
            ("x < y if z == 1 else y < x", "a; b; 1", "a < b", "satisfied"),
            ("x < y if z == 1 else y < x", "a; b; 2", "b < a", "satisfied"),
            ("x < y if z == 1 else y < x", "a; b; c", "a < b", "unknown"),
            ("x < y if z == 1 else y < x", "a; b; c", "b < a", "unknown"),
            ("x < y if z == 1 else y < x", "a; b; 1", "b < a", "violated"),
            ("x < y if z == 1 else y < x", "a; b; 2", "a < b", "violated"),
            ("x < y if z == 1 else y < x", "a; b; c", "a == b", "violated"),
            ("x < y if z == 1 else x < y + 1", "a; b; c", "a < b", "satisfied"),
            ("false if x == 1 else y == 2", "a; b", "b == 2", "unknown"),
            ("false if x == 1 else y == 2", "3; b", "b == 2", "satisfied"),
            ("x == 1 if y == 2 else true", "a; b", "a == 1", "satisfied"),
            ("x == 1 if y == 2 else true", "a; b", "true", "unknown"),
            # What must have a value.
            ("x[0] == x[0] if 0 < len(x) else true", "t", "true", "satisfied"),
            ("true if len(x) < 1 else x[0] == x[0]", "t", "true", "satisfied"),
            ("true if 0 < len(x) else x[0] == x[0]", "t", "true", "unknown"),
            ("x + y == x + y", "t; a", "true", "violated"),
            ("x + y == x + y", "a; t", "true", "violated"),
            ("len(x ++ y) == len(x ++ y)", "t; u", "true", "satisfied"),
            ("len(x ++ y) == len(x ++ y)", "t; a", "true", "violated"),
            ("len(x ++ y) == len(x ++ y)", "a; t", "true", "violated"),
            ("len(x[y:z]) == len(x[y:z])", "t; a; b", "0 <= a and a <= b and b <= len(t)", "satisfied"),
            ("len(x[y:z]) == len(x[y:z])", "t; a; b", "0 <= a and a <= b + 1 and b <= len(t)", "unknown"),
            ("len(x[y:z]) == len(x[y:z])", "t; a; b", "0 <= a and a <= b and b <= len(t) + 1", "unknown"),
            ("len(x[y:z]) == len(x[y:z])", "t; a; b", "0 <= a + 1 and a <= b and b <= len(t)", "unknown"),
            ("len((x, x[y])) == 2", "(a, b); c", "0 <= c and c < 2", "satisfied"),
            ("len((x, x[y])) == 2", "(a, b); c", "0 <= c and c < 3", "unknown"),
            ("inspect(x)[2] == inspect(x)[2]", "a", "true", "violated"),
            ("len(inspect(x)) == 2", "a", "true", "satisfied"),
            ('len(x ++ (1, 2)) == len(x) + 2 and len("ab") == 2', "t", "true", "satisfied"),
            ("len(x ++ ()) == len(x)", "t", "true", "satisfied"),
            ("len(inspect(x) ++ y) == len(y) + 2", "a; t", "true", "satisfied"),
            ("len((x, x[y])) == 2", "(a, b); c", "c < 2", "unknown"),
            ("len(x[y:z]) == len(x[y:z])", "t; a; b", "0 <= a and a <= len(t) and 0 <= b and b <= len(t)", "unknown"),
            ("(x < y and x < z) or x == 9", "a; b; c", "a < b and a < c", "satisfied"),
            ("x < y if y < x else false", "a; b", "true", "violated"),
            ("false if y < x + 1 else y < x", "a; b", "true", "violated"),
            ("false if x < y else x < y + 5", "a; b", "b <= a", "unknown"),
            ("false if x < y else x < y + 5", "a; b", "b <= a and a < b + 5", "satisfied"),
            ("x < y + 5 if y <= x else true", "a; b", "b <= a", "unknown"),
            ("x < y if y < x else x != x", "a; b", "true", "violated"),
            ("x != x if y < x else x < y", "a; b", "b <= a", "violated"),
            ("x < y or false", "a; b", "b <= a", "violated"),
            # Ranges of products.
            ("0 < x", "a * b", "0 < a and 0 < b", "satisfied"),
            ("0 < x", "a * a", "0 < a", "satisfied"),
            ("0 < x", "a * b", "0 < a", "unknown"),
            # Parts of parts, also after two ways that join.
            ("len(x[0]) < y", "(t, 1); a", "len(t) < a", "satisfied"),
            ("len(x[0][1]) < y", "((1, t), 1); a", "len(t) < a", "satisfied"),
            ("len(x[0][1]) < y", "((1, t), 1); a", "len(t) <= a", "unknown"),
            ("x < y", "len(t); a", "(len(t) + 1 < a and c == 1) or len(t) < a", "satisfied"),
        ):
            with self.subTest(condition=condition, args=args, test=test):
                self.assertEqual(self.verdict(condition, args, when.format(test)), expected)

        for test, args, types, expected in (
            ("len((x + y, 1)) == 2", "a; b", "a, b: int", "unknown"),
            ("len((x ++ y, 1)) == 2", "a; b", "a, b: tuple", "unknown"),
            ("len((x[0], 1)) == 2", "a", "a", "unknown"),
            ("x <= y", "c; c + a", "a: int in 0.., c: int", "satisfied"),
            ("x <= y", "c; c + a", "a: int in 0 - 1.., c: int".replace("0 - 1", "-1"), "unknown"),
            ("x < y", "c; c + a * b", "a: int in 1.., b: int in 1.., c: int", "satisfied"),
            ("x < y", "c; c + a * b", "a: int in 1.., b: int in 0.., c: int", "unknown"),
        ):
            with self.subTest(test=test, args=args, types=types):
                self.assertEqual(self.verdict(test, args, types=types), expected)
        types = "a: int in 1..8, b: int in -8..-1"
        for test, expected in (("x < 0", "satisfied"), ("0 < x + 65", "satisfied"), ("0 < x + 64", "unknown"), ("x < 0 - 1", "unknown")):
            self.assertEqual(self.verdict(test, "a * b", types=types), expected, test)

    def test_a_square_is_not_negative(self):
        for test, args, expected in (
            ("0 <= x", "a * a", "satisfied"),
            ("0 < x", "a * a", "unknown"),
            ("0 <= x", "a * b", "unknown"),
            ("0 <= x", "(a - b) * (a - b)", "satisfied"),
            ("2 * x * y <= x * x + y * y", "a; b", "unknown"),  # the square has to be named
            ("0 <= x + 2", "a * a + b * b", "satisfied"),
            ("x < 0", "a * a", "violated"),
        ):
            with self.subTest(test=test, args=args):
                self.assertEqual(self.verdict(test, args, types="a: int, b: int"), expected)
        self.assertEqual(self.verdict("x <= 25", "a * a", types="a: int in -5..5"), "satisfied")
        self.assertEqual(self.verdict("9 <= x", "a * a", types="a: int in 3..5"), "satisfied")
        self.assertEqual(self.verdict("10 <= x", "a * a", types="a: int in 3..5"), "unknown")
        self.accept("fn square(x: int) -> int in 0..:\n    x * x\n")

    def test_the_first_items_of_a_new_list_are_known(self):
        sizes = "x: int, y: int, s: tuple, t: tuple"
        for body, claim, known in (
            ("[x, ...s]", "result[0] == x", True),
            ("[x, ...s]", "result[0] <= x", True),
            ("[x, y, ...s]", "result[1] == y and result[0] == x", True),
            ("[x, y, ...s]", "result[1] == x", False),
            ("[x, ...s]", "len(s) < 2 or result[2] == s[1]", True),
            ("[x, ...s]", "len(s) < 3 or result[2] == s[2]", False),
            ("[x, ...s]", "result[1] == s[0]", False),  # there may be none
            ("[...s, x]", "result[0] == x", False),
            ("[...s, x]", "len(s) == 0 or result[0] == x", False),
            ("[x, ...s, y]", "result[0] == x", True),
            ("[x, ...s[1:], y]", "result[0] == x", True),
            ("[...[x, ...[y, ...s]], x]", "result[1] == y", True),
            ("[...[x, ...[y, x][0:1]], y]", "result[0] == x", True),
            ("[...[x, ...[y, x][0:1]], y]", "result[2] == x", False),
            ("[x, ...s, y]", "result[1] == y", False),
            ("[x, ...[y, ...s]]", "result[1] == y", True),
            ("[[x, y], ...s]", "result[0][1] == y", True),
            ("s[1:]", "len(s) < 2 or result[0] == s[1]", True),
            ("s[1:]", "len(s) < 2 or result[0] == s[0]", False),
            ("let v = s[1:]\n    v[2:]", "len(s) < 4 or result[0] == s[3]", True),
            ("[x, y, ...s][1:len(s) + 2]", "result[0] == y", True),
            ("[x, y, ...s][1:len(s) + 2]", "len(s) == 0 or result[1] == s[0]", True),
            ("[x, y, ...s][3:len(s) + 2]", "len(s) < 2 or result[0] == s[1]", True),
            ("[x, y, ...s][3:len(s) + 2]", "len(s) < 2 or result[0] == s[0]", False),
            ("[x, ...s[2:]]", "len(s) < 3 or result[1] == s[2]", True),
            ("let v = [x, y, ...s]\n    v[1:]", "len(s) == 0 or result[1] == s[0]", True),
            # What ends early is followed by something else.
            ("[...s[:1], x]", "len(s) < 2 or result[1] == s[1]", False),
            ("[...[x, y][0:1], ...s]", "len(s) == 0 or result[1] == y", False),
            ("[...[x, ...s][0:0], y]", "result[0] == x", False),
            ("[...s[x:y], x]", "result[0] == x", False),
            ("s[0:2]", "len(s) < 2 or result[0] == s[0]", True),
            # Where the second part starts is not known.
            ("[...(s if x < y else t), x]", "result[0] == x", False),
            ("[...s[1:], x]", "result[0] == x", False),
            ("[...[...s, x], y]", "result[0] == y", False),
            ("[...t, ...s]", "len(s) == 0 or len(t) == 0 or result[0] == s[0]", False),
        ):
            with self.subTest(body=body, claim=claim):
                text = block(f"f({sizes}) -> tuple", f"guarantees: {claim}", body=body)
                if known:
                    self.accept(text)
                else:
                    self.refuse(text)

    def test_what_is_proven_about_random_lists_is_true(self):
        """Lists that are joined and cut in all ways. A claim names one item, if there is one."""
        rng, proven = random.Random(325), 0
        values = [(3, 5, s, t) for s in ((), (7,), (7, 8), (7, 8, 9, 10)) for t in ((), (11,), (11, 12, 13))]

        def made(depth):
            if depth == 0 or rng.random() < .2:
                return rng.choice(("s", "t", "[x]", "[y]", "[x, y]", "[]"))
            kind, one = rng.choice(("join", "join", "cut")), made(depth - 1)
            if kind == "join":
                return f"[...{one}, ...{made(depth - 1)}]"
            start, stop = rng.randrange(3), rng.choice(("1", "2", f"len({one})"))
            return f"slice({one}, {start}, {stop})"

        def value(text, x, y, s, t):
            return eval(text.replace("...", "*"), {"slice": slice_of, "len": len}, {"x": x, "y": y, "s": s, "t": t})

        def slice_of(items, start, stop):
            if not start <= stop <= len(items):
                raise IndexError
            return [*items][start:stop]

        for _ in range(600):
            body, at = made(3), rng.randrange(4)
            item = rng.choice(("x", "y", "s[0]", "s[1]", "t[0]", "t[1]"))
            claim = f"len(result) <= {at} or len(s) < 2 or len(t) < 2 or result[{at}] == {item}"
            holds = True
            for names in values:
                try:
                    result = value(body, *names)
                except IndexError:
                    continue
                if len(result) > at and len(names[2]) > 1 and len(names[3]) > 1:
                    holds &= result[at] == value(item, *names)
            text = block("f(x: int, y: int, s: tuple, t: tuple)", f"guarantees: {claim}", body=body)
            try:
                self.accept(text)
            except ContractRejected:
                continue
            proven += 1
            self.assertTrue(holds, (body, claim))
        self.assertGreater(proven, 60)

    def test_insertion_keeps_the_least_first(self):
        self.accept("record Numbers(items: int...)\n\n" + block(
            "insert(x: int, s: Numbers) -> Numbers", "guarantees: len(result) == len(s) + 1", "guarantees: result[0] <= x",
            "guarantees: len(s) == 0 or result[0] <= s[0]", "guarantees: result[0] == x or len(s) != 0 and result[0] == s[0]",
            body="if len(s) == 0:\n        [x]\n    elif x < s[0]:\n        [x, ...s]\n    else:\n        [s[0], ...insert(x, s[1:])]"))

    def test_a_product_has_at_most_16_parts(self):
        names = [f"n{at}" for at in range(17)]
        types = ", ".join(f"{name}: int" for name in ("k", *names))
        for left, right in ((["k"], names[:16]), (["k"], names), (names[:4], names[4:8]), (names[:4], names[4:9])):
            parts = [f"{one} * {other}" for one in left for other in right]
            args = f"({' + '.join(left)}) * ({' + '.join(right)}); {' + '.join(parts)}"
            expected = "satisfied" if len(parts) <= 16 else "unknown"
            self.assertEqual(self.verdict("x == y", args, types=types), expected, len(parts))
        # Times a number is still a sum, however long it is.
        whole, parts = " + ".join(names), " + ".join(f"{name} + {name}" for name in names)
        for args in (f"2 * ({whole}); {parts}", f"({whole}) * 2; {parts}"):
            self.assertEqual(self.verdict("x == y", args, types=types), "satisfied")

    def test_long_products_take_little_time(self):
        """Squares of squares: the factors double their length and the parts multiply."""
        for first in ("a + a", "a + b", "a + 7", "a + b + c + 1"):
            lets = f"    let v0 = {first}\n" + "".join(
                f"    let v{n + 1} = (v{n} + v{n}) * (v{n} + 1)\n" for n in range(40))
            self.quick(lets, first)
        # The parts cancel each other and leave 3, which doubles its length with each square.
        self.quick("    let v0 = a * (b + 1) - a * b - a + 3\n" + "".join(
            f"    let v{n + 1} = v{n} * v{n}\n" for n in range(40)), "only a number is left")

    def quick(self, lets, label):
        need = block("need(x)", "requires: x != none")
        start = time.process_time()
        self.accept(need + f"fn main(a: int, b: int, c: int):\n{lets}    need(v40)\n")
        self.assertLess(time.process_time() - start, 5, label)

    def test_the_solver_works_in_a_fixed_order(self):
        """Names have another hash in each process. An answer that stops at a limit must not."""
        x, y, z = (linear.atom(name) for name in ((7, ()), (7, ("len",)), ("made of", 1)))
        relations = [*linear.less(z, x + y), *linear.at_most(y.times(3), z), *linear.different(x, z), *linear.less(z, x + y)]
        # The atoms in the order of their text: ("made of", 1), (7, ("len",)), (7, ()).
        expected = [("le", {0: -1, 1: 3}, 0), ("le", {0: 1, 1: -1, 2: -1}, 1)]
        for given in (relations, relations[::-1]):
            found = [(kind, dict(form.terms), form.constant) for kind, form in linear._numbered(given)]
            self.assertEqual(found[:2], expected)
            self.assertEqual([kind for kind, *_ in found], ["le", "le", "ne"])
        with mock.patch.object(linear, "_numbered", wraps=linear._numbered) as numbered:
            linear.contradictory(relations)
        numbered.assert_called_once()

    def test_the_solver_gets_the_same_questions_in_each_process(self):
        """Also for products of products and lengths, whose names are made on the way. The claim
        cannot be proven, so the products are multiplied out too."""
        text = block("need(x: int, y: int)", "requires: x + 2 <= y") + (
            "fn main(a: int, b: int, c: int, d: int, t: tuple, u: tuple):\n"
            "    let p = (a * b + len(t)) * (c * d + len(u))\n    let q = (len(t) + a * d) * (len(u) + b * c + len(t))\n"
            "    if p < q:\n        need(p, q)\n    else:\n        0\n")
        code = ("import sys; from shear import contracts, linear; from shear.lang import load; from shear.syntax import parse\n"
                "number = linear._numbered\n"
                "def seen(relations):\n    found = number(relations)\n"
                "    print([(kind, sorted(form.terms), form.constant) for kind, form in found])\n    return found\n"
                "linear._numbered = seen\nprint(len(contracts.check_state(load(parse(sys.stdin.read())))))")
        answers = set()
        for seed in "0123":
            done = subprocess.run([sys.executable, "-B", "-c", code], input=text, text=True, capture_output=True,
                                  env={**os.environ, "PYTHONHASHSEED": seed})
            self.assertEqual(done.returncode, 0, done.stderr[-300:])
            answers.add(done.stdout)
        self.assertEqual(len(answers), 1)
        self.assertEqual(answers.pop().splitlines()[-1], "1")

    def test_products_do_not_hide_a_plain_claim(self):
        """The claim is a chain of names. Whether it is proven must not depend on the products that
        the names stand for, nor on the hashes of a process."""
        types = ", ".join(f"{name}: int in -5..5" for name in "abcde")
        text = block("need(x: int, y: int)", "requires: x + 2 <= y") + (
            f"fn main({types}):\n    let p = c + 2 * e + 2\n"
            "    let q = (c + a + b) * (b + c + d + 2 * e + 1)\n    let r = (2 * d + e + 4) * (e + a + 2)\n"
            "    if r < p and p < q and q < a and a < e:\n        need(r, e)\n    else:\n        0\n")
        # Here the plain sums are enough, and the longer ones of the products need too much work.
        longer = block("need(x: int, y: int)", "requires: x + 2 <= y") + (
            f"fn main({types}):\n    let p = (b + c + 1) * (b + c + 2 * e + 2)\n"
            "    let q = (c + a + b) * (b + c + d + 2 * e + 1)\n    let r = (2 * d + e + 4) * (e + d + a + 2)\n"
            "    let s = (c + 2 * e + d) * (a + 2)\n    let t = (a + d) * (c + e + 1)\n"
            "    if r < p and p < q and q < a and a < e and s != p and s == e and p < t:\n"
            "        need(r, e)\n    else:\n        0\n")
        self.accept(longer)
        code = ("import sys; from shear import Runtime; from shear.lang import load; from shear.syntax import parse; "
                "Runtime(load(parse(sys.stdin.read())))")
        for seed in "0123":
            done = subprocess.run([sys.executable, "-B", "-c", code], input=text, text=True, capture_output=True,
                                  env={**os.environ, "PYTHONHASHSEED": seed})
            self.assertEqual(done.returncode, 0, done.stderr[-300:])

    def test_names_for_values_and_conditions(self):
        for body in ("let ok = a < b\n    if ok:\n        {}\n    else:\n        0",
                     "let d = b - a\n    if d > 0:\n        {}\n    else:\n        0",
                     "let p = (a, b)\n    if p[0] < p[1]:\n        {}\n    else:\n        0",
                     "let p = (1, (a, b))\n    if p[1][0] < p[1][1]:\n        {}\n    else:\n        0"):
            with self.subTest(body=body):
                self.assertEqual(self.verdict("x < y", "a; b", body), "satisfied")
                self.assertEqual(self.verdict("x + 1 < y", "a; b", body), "unknown")

    def test_ways_that_join(self):
        head = block("pos(n: int) -> int", "guarantees: result > 0", body="if n > 0:\n        n\n    else:\n        1")
        head += block("g(x: int, y: int)", "requires: x < y") + block("h(a: bool)", "requires: a")
        ends = ":\n        {}\n    else:\n        0\n"
        self.accept(head + "fn f(n: int, m: int, c):\n    let r = pos(n)\n    if (c == 1 and r + 1 < m) or r < m" + ends.format("g(r, m)"))
        part = '    if inspect(x) == ("tuple", x) and len(x) == 2 and inspect(x[0])[0] == "tuple" and ((c == 1 and len(x[0]) + 1 < m) or len(x[0]) < m)'
        self.accept(head + f"fn f(x: tuple, m: int, c):\n{part}" + ends.format("g(len(x[0]), m)"))
        self.accept(head + "fn f(x: int, y: int):\n    let ok = x < y\n    if x < y" + ends.format("h(ok)"))
        sure = block("sure(a: bool)", "guarantees: a", body='if a:\n        1\n    else:\n        raise("no", a)')
        self.accept(head + sure + "fn f(x: int, y: int):\n    let ok = x < y\n    let also = ok\n    sure(also)\n    g(x, y)\n")
        self.refuse(head + "fn f(x: int, y: int):\n    let ok = x < y\n    if x <= y" + ends.format("h(ok)"), result="unknown")

    def test_a_promise_can_show_that_nothing_arrives(self):
        text = block("pos(n: int) -> int", "guarantees: n > 0", body='if n > 0:\n        n\n    else:\n        raise("bad", n)')
        text += block("bad(x)", "requires: x[0] == 1") + "fn typed(n: int in 5..):\n    n\n"
        for call in ("bad(n)", "bad(3)", "typed(n)"):
            body = "fn f(n: int):\n    if n < {}:\n        pos(n)\n        " + call + "\n    else:\n        0\n"
            self.accept(text + body.format(1))
            self.refuse(text + body.format(2))

    def test_relations_can_show_that_nothing_arrives(self):
        text = block("above(n: int, m: int) -> int", "guarantees: n > m", body='if n > m:\n        n\n    else:\n        raise("bad", n)')
        text += block("bad(x)", "requires: x[0] == 1") + "fn typed(n: int in 5..):\n    n\n"
        for call in ("bad(n)", "bad(3)", "typed(n)"):
            body = "fn f(n: int, m: int):\n    if n < m + {}:\n        above(n, m)\n        " + call + "\n    else:\n        0\n"
            self.accept(text + body.format(1))
            self.refuse(text + body.format(2))

    def test_lengths_that_are_not_known(self):
        for sign in ("==", "!="):
            self.accept(f"fn f(t: tuple, u: tuple, v, w):\n    if t[v:w] {sign} u:\n        1\n    else:\n        2\n")
        self.refuse("record Nil()\n" + block("bad(x)", "requires: false")
                    + "fn f(a: tuple | int, b: tuple | int, z: Nil | int in 5..5):\n    if a == b:\n        if a == z and b == z:\n"
                    "            bad(a)\n        else:\n            0\n    else:\n        0\n")

    def test_types_profit_from_relations(self):
        self.accept("type Few = int in 1..9\ntype Same = Few\nfn need(n: Same):\n    n\n"
                    "fn main(a: int, b: int):\n    if a < b and b < a + 10:\n        need(b - a)\n    else:\n        0\n")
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


class ReviewTests(Case):
    """Programs that an earlier version of the checker judged wrongly."""

    def test_a_call_that_may_not_have_happened_promises_nothing(self):
        text = (block("g(n: int) -> int", "requires: n > 0", body="n")
                + block("low(n: int) -> int", "guarantees: result <= 3 and n > 0",
                        body='if n > 0:\n        1\n    else:\n        raise("bad", n)')
                + block("pos(n: int) -> int", "guarantees: result > 0 and n > 0",
                        body='if n > 0:\n        n\n    else:\n        raise("bad", n)'))
        end = "        0\n    else:\n        g(n)\n"
        self.refuse(text + f"fn f(c: bool, n: int):\n    if c and low(n) > 3:\n{end}", result="unknown")
        self.refuse(text + "fn f(c: bool, n: int):\n    if c or pos(n) > 0:\n        g(n)\n    else:\n        0\n", result="unknown")
        self.refuse(text + f"fn f(c: bool, n: int):\n    let ok = c and low(n) > 3\n    if ok:\n{end}", result="unknown")
        self.refuse(text + f"fn f(c: bool, n: int):\n    if c and low(n) * n > 3:\n{end}", result="unknown")
        self.accept(text + f"fn f(c: bool, n: int):\n    if low(n) > 3 and c:\n{end}")

    def test_only_values_with_a_length_have_equal_lengths(self):
        head = "record A(p: int)\nrecord B(p: int, q: int)\n"
        for one, other, value in (("A | int", "B | int", 5), ("A | none", "B | none", None)):
            self.refuse(head + f"fn f(p: {one}, q: {other}, a, b, x) -> int in 1..:\n"
                                  "    if x == a and x == b and a == p and b == q:\n        0 - 1\n    else:\n        2\n")
            runtime = self.accept(head + block("r(a, b)", "requires: a == b", "on_unknown: check")
                                  + f"fn f(a: {one}, b: {other}):\n    r(a, b)\n")
            self.assertEqual(run(runtime, E("f"), value, value), 1)
            self.assertFails(runtime, "f", value, (1, 2) if value is None else 6, clause="requires")
        self.refuse(head + block("r(a, b, c, d)", "requires: not (a == b and a == c and b == d)")
                    + "fn f(a: A | int, b: B | int, x, y):\n    r(x, y, a, b)\n", result="unknown")
        self.refuse(block("r(a: tuple, b: tuple)", "requires: a == b") + "fn f(x):\n    r((x,), (x, x))\n", result="violated")

    def test_a_name_that_may_not_be_a_number_joins_nothing(self):
        need = block("g(n: int)", "requires: n == 3")
        test = '(inspect(x)[0] == "int" and x == n) or (x == q and n == 5)'
        line = "f(x, n: int, p: none | int in 3..3, q: none | int in 5..5)"
        inner = "    if x == p:\n            {}\n        else:\n            0\n"
        for call, result in (("n", " -> int in ..4"), ("g(n)", "")):
            body = inner.format(call)
            self.refuse(f"{need}fn {line}{result}:\n    if {test}:\n    {body}    else:\n        0\n", result="unknown")
        self.refuse(need + block(line, f"requires: {test}", body="if x == p:\n        g(n)\n    else:\n        0"), result="unknown")
        self.refuse("record A(p: int)\nrecord B(p: int, q: int)\n" + block("g(y: tuple)", "requires: len(y) == 1") + block(
            "f(x, y: tuple, p: A | int, q: B | int)",
            'requires: (inspect(x)[0] == "tuple" and len(x) == len(y)) or (x == q and len(y) == 2)',
            body="if x == p:\n        g(y)\n    else:\n        0"), result="unknown")
        self.refuse("record A(p: int)\nrecord B(p: int, q: int)\n" + block("g(y: tuple)", "requires: len(y) == 1") + block(
            "f(x: tuple, y: tuple, p: A | int, q: B | int)",
            'requires: len(x) == 1 and ((inspect(x[0])[0] == "tuple" and len(x[0]) == len(y)) or (x[0] == q and len(y) == 2))',
            body="if x[0] == p:\n        g(y)\n    else:\n        0"), result="unknown")
        # Both ways know that x is a number and that it is less than n.
        self.accept(block("g(x: int, n: int)", "requires: x < n") + "fn f(x: int, n: int):\n    if x < n - 1 or (x == 2 and n == 5):\n"
                    "        g(x, n)\n    else:\n        0\n")

    def test_a_condition_may_ask_for_the_kind(self):
        text = block("q(a)", 'requires: inspect(a)[0] == "int"')
        self.accept(text + "fn f():\n    q(5)\n")
        self.refuse(text + "fn f():\n    q(true)\n", result="violated")
        self.accept(text + block("f(x)", 'requires: inspect(x)[0] == "int"', body="q(x)"))
        self.accept(text + 'fn f(x):\n    if inspect(x)[0] == "int":\n        q(x)\n    else:\n        0\n')
        self.refuse(text + "fn f(x):\n    q(x)\n", result="unknown")
        self.refuse(block("q(a)", 'requires: inspect(a)[2] == "int"') + "fn f():\n    q(5)\n", result="violated")

    def test_the_order_of_parts_does_not_matter(self):
        for clause in ("result[0] == x and len(result) == 2", "len(result) == 2 and result[0] == x"):
            self.accept(block("f(x: int)", f"guarantees: {clause}", body="(x, 1)"))
        for clause in ("a == b and true", "true and a == b", "a == b or false", "false or a == b", "not a != b"):
            self.accept(block("q(a, b)", f"requires: {clause}") + "fn f(x):\n    q(x, x)\n")

    def test_what_is_known_of_any_values_is_passed_on(self):
        for clause in ("a == b", "a != b", 'not (a == 3 or a == "x")', "(a, 1) == (b, 1)", "(a == 1) == (b == 2)"):
            with self.subTest(clause=clause):
                need = block("q(a, b)", f"requires: {clause}")
                self.accept(need + block("f(a, b)", f"requires: {clause}", body="q(a, b)"))
                self.accept(need + f"fn f(a, b):\n    if {clause}:\n        q(a, b)\n    else:\n        0\n")
                self.refuse(need + f"fn f(a, b):\n    if {clause}:\n        0\n    else:\n        q(a, b)\n")
                self.refuse(need + f"fn f(a, b, c):\n    if {clause}:\n        q(c, b)\n    else:\n        0\n")
        self.refuse(block("q(a, b)", "requires: a == b") + "fn f(a, b, c):\n    if c == 1 or a == b:\n        q(a, b)\n    else:\n        0\n",
                    result="unknown")
        self.accept(block("less(a: int, b: int) -> bool", "guarantees: result == (a < b)", body="a < b"))
        self.refuse(block("less(a: int, b: int) -> bool", "guarantees: result == (a < b)", body="b < a"))
        self.accept(block("pair(x)", "guarantees: result == (x, 1)", body="(x, 1)"))
        self.refuse(block("pair(x)", "guarantees: result == (x, 1)", body="(x, 2)"))

    def test_only_one_tuple_is_empty(self):
        last = "fn last(items: tuple):\n    if items == ():\n        0\n    else:\n        pick(items, len(items) - 1)\n"
        self.accept(PICK + last)
        self.refuse(PICK + last.replace("()", "(1,)", 1))
        self.refuse(PICK + last.replace("- 1", "- 2"))
        self.accept(PICK + "fn one(a: tuple, b: tuple):\n    if a != b:\n        pick(a ++ b, 0)\n    else:\n        0\n")
        self.accept(block("same(a: tuple, b: tuple)", "requires: len(a) == len(b)")
                    + "fn f(a: tuple, b):\n    if a == b:\n        same(a, b)\n    else:\n        0\n")

    def test_many_conditions(self):
        many = " and ".join(f"x != {at}" for at in range(1000, 1040))
        text = block("q(x: int)", f"requires: {many}") + f"fn f(x: int):\n    if {many}:\n        q(x)\n    else:\n        0\n"
        self.accept(text)
        self.refuse(text.replace(f"if {many}", "if " + many.replace("x != 1000", "x != 999")), result="unknown",
                    failed=("if", ("eq", ("arg", "x"), ("lit", 1000)), ("lit", False), ("lit", True)))

    def test_products_of_products_do_not_take_long(self):
        lets = "".join(f"    let v{at + 1} = v{at} * (v{at} + 1)\n" for at in range(40))
        start = time.process_time()
        self.accept(f"fn f(a: int, b: int) -> int:\n    let v0 = a\n{lets}    if v40 < b or v40 < a:\n        1\n    else:\n        2\n")
        self.assertLess(time.process_time() - start, 20)

    def test_types_are_checked_too_when_it_happens(self):
        runtime = self.accept(block("g(n: int in 1..)", "on_unknown: check", body="n") + "fn f(x):\n    g(x)\n")
        self.assertEqual(run(runtime, E("f"), 3), 3)
        for wrong in (-3, "x", None):
            self.assertFails(runtime, "f", wrong, clause="requires", contract=E("g"), parameter="n")

    def test_a_test_that_is_not_a_truth_value_fails(self):
        for clause in ("(a == a) if a else (a == a)", "a and true", "a or true", "not a"):
            text = block("q(a)", f"requires: {clause}")
            with self.subTest(clause=clause):
                self.refuse(text + "fn f(n: int):\n    q(n)\n")
                self.refuse(text + "fn f(n):\n    q(n)\n", result="unknown")

    def test_a_check_is_not_code_of_the_run(self):
        # The one who runs a program may supply the code of its nodes. It knows none of a check.
        text = block("g(a: int, b: int)", "requires: a < b", "on_unknown: check", body="b") + "fn f(a, b):\n    g(a, b)\n"
        runtime, asked = self.accept(text), []

        def resolver(state, entity, owner):
            asked.append(owner)
            return bytecode.lower_value(state.values[entity], entity, owner)

        self.assertEqual(machine.run(runtime, E("f"), 1, 2, resolver=resolver), 2)
        with self.assertRaises(LanguageError):
            machine.run(runtime, E("f"), 2, 1, resolver=resolver)
        self.assertEqual(set(asked), {E("f"), E("g")})


class UpdateTests(Case):
    STEP = "fn step():\n    1\n"
    MAIN = "fn main(t: tuple):\n    if len(t) > 1:\n        step()\n        let r = f(t)\n        need(r)\n    else:\n        0\n"
    F = block("f(t: tuple) -> int", "requires: 0 < len(t)", "guarantees: result == len(t)", body="len(t)")
    NEED = block("need(n: int)", "requires: 0 < n", body="n")

    def update(self, old, new):
        """Activate ``new`` while ``main`` of ``old`` is in ``step``."""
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

    def test_a_promise_with_cases_does_not_cover_an_old_result(self):
        step = block("less(x: none | int) -> none | int", "guarantees: result == none if x == none else result < x",
                     body="none if x == none else x - 1")
        need = block("need(x: none | int, y: none | int)", "requires: y == none if x == none else y < x", body="0")
        main = "fn main(t: tuple):\n    let n = none if len(t) == 0 else 3\n    let r = less(n)\n    step()\n    need(n, r)\n"
        old = self.STEP + step + need + main
        same = old.replace("x - 1", "x - 2")
        self.assertIsNone(self.update(old, same)[0])
        other = old.replace("== none if x == none", "== 0 if x == none").replace("    none if x == none else x - 1", "    0 if x == none else x - 1")
        self.accept(other)
        error, *_ = self.update(old, other)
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
        requires: e.tier < i,
        requires: i < 5 or `if` != 3,
        requires: len(e[1:]) == 1,
        guarantees: result == [i, "a,}"] or len(result) <= i * 2 + 1,
        on_unknown: check,
    }
    let x = i
    [x, "a,}"]
"""
        self.assertEqual(render_program(program(text)), text)
        self.assertEqual(render(program(text), E("f")), text.split("\n\n", 1)[1])

    def test_ways_to_write_it(self):
        one = parse(block("f(a, b)", "requires: a < b", "on_unknown: refuse"))
        for text in ("fn f(a, b):\n    with { requires: a < b, on_unknown: refuse }\n    1\n",
                     "fn f(a, b):\n    with {\n  on_unknown: refuse,\n\n  # why\n        requires: a\n   < b }\n    1\n"):
            self.assertEqual(parse(text), one)
        self.assertEqual(run(self.accept("fn f(with):\n    let result = with\n    result\n"), E("f"), 3), 3)

    def test_with_is_a_name_elsewhere(self):
        text = "fn f(with):\n    with == 1\nfn g(with):\n    let a = 1\n    with\n"
        self.assertEqual(run(self.accept(text), E("f"), 1), True)
        self.assertEqual(run(self.accept(text), E("g"), 3), 3)
        with self.assertRaises(SourceError):
            parse("fn f(a):\n    a {\n    }\n")

    def test_a_parameter_with_the_name_of_the_result(self):
        text = """\
record Edge(to: str, tier: int)

fn f(result: Edge):
    with {
        requires: result.tier < 3,
    }
    1
"""
        self.assertEqual(render_program(program(text)), text)

    def test_mistakes(self):
        for clauses, message in (
            ("requries: true", "expected a clause (requires, guarantees, on_unknown), found 'requries'"),
            ("", "expected a clause"),
            ("on_unknown: check, on_unknown: check", "'on_unknown' is already written"),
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
            ("fn f(a):\n    with { requires: (a } == 1 }\n    1\n", "'(' is never closed"),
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
        state = program(block("f(a)", "requires: a == 1") + "fn main():\n    f(2)\n")
        clauses = Clauses(requires=("eq", ("arg", "a"), ("lit", b"x")))
        relation = signature_relation(E("f"), Signature((("a", None),), None, clauses))
        state = transform_with_mapping(state, {E("f.signature"): relation}, {one: one for one in state.values}).destination
        with self.assertRaisesRegex(ContractRejected, r"f needs \('eq', .*'bytes'"):
            Runtime(state)
        text = render_program(state)
        self.assertIn("    # with: not expressible in the syntax\n", text)
        with self.assertRaisesRegex(ReconcileError, "f has a with block that text cannot say"):
            reconcile(state, text.replace("    1\n", "    2\n"))
        self.assertNotIn(E("f"), reconcile(state, "fn g():\n    1\n").destination.values)


class StoredTests(Case):
    def stored(self, clauses):
        state = program(block("f(a)", "requires: a == 1"))
        entity = E("f.signature")
        held = relation_of(state.values[entity])
        broken = Relation(held.kind, held.roles, ((("a", None),), None, clauses))
        return transform_with_mapping(state, {entity: broken}, {one: one for one in state.values}).destination

    def test_a_block_that_means_nothing_is_refused(self):
        Runtime(self.stored((("requires", ("lit", True)),)))
        for clauses in (1, ((),), (1,), ("on",), (("requires", ()),), (("requires", (1, 2)),), (("requries", ("lit", True)),), (("on_unknown", "allow"),), (("requires", 3),),
                        (("requires", ("arg", "b")),), (("requires", ("call", "f", 1)),), (("requires", ("lt", ("lit", 1))),),
                        (("requires", ("lit", True)), ("requires", ("lit", True))), (("requires", ("arg", "result")),)):
            with self.subTest(clauses=clauses):
                with self.assertRaises(ContractRejected) as caught:
                    Runtime(self.stored(clauses))
                self.assertIn("cannot be read", str(caught.exception))
                self.assertNotIn("with", render_program(self.stored(clauses)))

    def test_a_signature_with_more_in_it_is_not_read(self):
        state = program(block("f(a)", "requires: a == 1"))
        held = relation_of(state.values[E("f.signature")])
        broken = Relation(held.kind, held.roles, ((("a", None),), None, (("requires", ("lit", True)),), 1))
        state = transform_with_mapping(state, {E("f.signature"): broken}, {one: one for one in state.values}).destination
        self.assertNotIn("with", render_program(state))
        with self.assertRaises(ContractRejected):
            Runtime(state)

    def test_programs_without_a_block_are_stored_as_before(self):
        held = relation_of(parse("fn f(a: int):\n    a\n").values[E("f.signature")])
        self.assertEqual(len(_decode(held.payload)), 2)

    def test_conditions(self):
        self.assertIsNone(problem(("lt", ("arg", "a"), ("lit", ("x",))), ("a",)))
        for wrong in (5, (), (5,), ("lit",), ("lit", 1, 2), ("lt", ("lit", 1)), ("arg", 1), ("arg", "b"), ("tuple", 5)):
            self.assertIsNotNone(problem(wrong, ("a",)), wrong)
        self.assertEqual(read_clauses((), ()), NO_CLAUSES)
        for wrong in (5, (5,), ("ab",), (("requires",),), (("requires", ("lit", True), 1),), ["ab"]):
            with self.assertRaisesRegex(ValueError, "clauses are pairs"):
                read_clauses(wrong, ())
        a, b, c = ("lit", 1), ("lit", 2), ("arg", "a")
        both = ("if", ("if", a, b, ("lit", False)), c, ("lit", False))
        self.assertEqual(list(parts_of(both)), [a, b, c])
        self.assertEqual(list(parts_of(("if", a, b, ("lit", 0)))), [("if", a, b, ("lit", 0))])
        self.assertEqual(code_of(both).roles["then"].source, c)

    def test_answers_and_conditions_do_not_change(self):
        for one, name in ((code_of(("lit", 1)), "kind"), (contracts.Answer({}, (), frozenset()), "checks")):
            with self.assertRaises(FrozenInstanceError):
                setattr(one, name, None)

    def test_a_parameter_cannot_be_the_result(self):
        self.assertEqual(read_clauses((("requires", ("arg", "result")),), ("result",)).requires, ("arg", "result"))
        with self.assertRaises(ValueError):
            read_clauses((("guarantees", ("lit", True)),), ("result",))

    def test_checks_are_kept_for_a_while(self):
        from shear import conditions
        with mock.patch.object(conditions, "_CHECKS", type(conditions._CHECKS)()), mock.patch.object(conditions, "_KEPT", 2):
            first, second, _ = [conditions.check_of((), ("lit", at)) for at in range(3)]
            self.assertEqual(len(conditions._CHECKS), 2)
            self.assertIs(conditions.check_of((), ("lit", 1)), second)
            self.assertIsNot(conditions.check_of((), ("lit", 0)), first)

    def test_parts_with_equal_content_are_two_parts(self):
        same = code_of(("lt", ("arg", "a"), ("arg", "a")))
        self.assertNotEqual(same.roles["left"], same.roles["right"])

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
            # Halves satisfy these, integers do not.
            ((*linear.at_most(c, a.times(3)), *linear.at_most(a.times(2) + c.times(3), one),
              *linear.at_most(one, b.times(2) + c), *linear.at_most(b.times(3), c.times(2) + 2)), True),
            # 0 and 1 are excluded, each seen from its own side.
            ((*linear.at_most(zero, a), *linear.at_most(a, one), *linear.different(a, zero), *linear.different(one, a)), True),
            ((*linear.at_most(zero, a), *linear.at_most(a, one), *linear.different(zero, a), *linear.different(a, one)), True),
            ((*linear.at_most(zero, a), *linear.at_most(a, one + 1), *linear.different(a, zero),
              *linear.different(one + 1, a)), False),
        ):
            with self.subTest(relations=relations):
                self.assertIs(linear.contradictory(relations), expected)

    def test_forms(self):
        a, b = map(linear.atom, "ab")
        self.assertEqual(a + b - a, b)
        self.assertEqual((a + 1).times(0), linear.NOTHING)
        self.assertEqual((a + 2).times(3) - 1, a.times(3) + 5)
        self.assertEqual(sorted((a + b).atoms()), ["a", "b"])

    def relations(self, rng, names, most=7):
        found = []
        for _ in range(rng.randrange(1, most)):
            form = linear.number(rng.randrange(-4, 5))
            for name in names:
                form += linear.atom(name).times(rng.choice((0, 0, 1, -1, 2, -3)))
            found += linear.equal(form, linear.NOTHING) if rng.random() < .2 else [(rng.choice(("le", "le", "ne")), form)]
        return found

    def solved(self, relations, points):
        """Whether one of the points satisfies all relations."""

        def solves(point):
            sums = [(kind, form.constant + sum(factor * point[name] for name, factor in form.terms))
                    for kind, form in relations]
            return all(found <= 0 if kind == "le" else found != 0 for kind, found in sums)

        return any(map(solves, points))

    def test_the_answer_is_exact_where_every_number_has_limits(self):
        rng, seen = random.Random(304), Counter()
        points = [dict(zip("abc", point)) for point in product(range(-3, 4), repeat=3)]
        limits = [relation for name in "abc" for relation in (
            *linear.at_most(linear.number(-3), linear.atom(name)), *linear.at_most(linear.atom(name), linear.number(3)))]
        for _ in range(1500):
            relations = self.relations(rng, "abc")
            expected = not self.solved(relations, points)
            self.assertIs(linear.contradictory((*limits, *relations)), expected, relations)
            seen[expected] += 1
        self.assertGreater(min(seen[True], seen[False]), 300)

    def test_more_relations_never_hide_a_contradiction(self):
        rng, proven = random.Random(322), 0
        points = [dict(zip("abcd", point)) for point in product(range(-3, 4), repeat=4)]
        for _ in range(1500):
            relations = self.relations(rng, "abcd")
            if linear.contradictory(relations):
                proven += 1
                self.assertFalse(self.solved(relations, points), relations)
                more = self.relations(rng, "abcde", 12)
                self.assertIs(linear.contradictory((*relations, *more)), True, (relations, more))
        self.assertGreater(proven, 100)

    def test_equalities_are_solved_in_integers(self):
        """Fractions satisfy these, and no number has limits that would end the search."""
        a, b, c, d = map(linear.atom, "abcd")
        odd = (*linear.equal(a + b, c.times(2)), *linear.equal(a - b, d.times(2) + 1))
        self.assertIs(linear.contradictory(odd), True)
        self.assertIs(linear.contradictory(odd[:2] + linear.equal(a - b, d.times(2) + 2)), False)
        for factors, constants in (((6, 10, 15), ()), ((4, 6, 9), ()), ((-7, 5, 3), ()), ((6, -4), (1, 3)), ((6, 9), (1, 2, 4))):
            form = linear.NOTHING
            for name, factor in zip("abc", factors):
                form += linear.atom(name).times(factor)
            for at in range(-7, 8):
                # The sum itself has a name too, so that the equality alone has no divisor.
                relations = (*linear.equal(form, d + at), *linear.equal(d, linear.NOTHING))
                self.assertIs(linear.contradictory(relations), at % gcd(*factors) != 0, (factors, at))

    def test_numbers_that_are_not_zero(self):
        x = linear.atom("x")
        between = (*linear.at_most(linear.number(-1), x), *linear.at_most(x, linear.number(1)))
        apart = [relation for at in (0, 1) for relation in linear.different(x, linear.number(at))]
        self.assertFalse(linear.contradictory((*between, *apart)))
        self.assertTrue(linear.contradictory((*between, *apart, *linear.different(x, linear.number(-1)))))
        apart = [relation for at in (0, -1) for relation in linear.different(x, linear.number(at))]
        self.assertFalse(linear.contradictory((*between, *apart)))
        # -1 is left, also if 0 is excluded before 1.
        self.assertFalse(linear.contradictory((*between, ("ne", x), ("ne", x.times(2) - 2))))

    def test_too_much_work_is_not_an_answer(self):
        a, b, c = map(linear.atom, "abc")
        relations = (*linear.less(a, b), *linear.less(b, c), *linear.less(c, a))
        self.assertIs(linear.contradictory(relations), True)
        # Each look has a price, however short the rows are.
        for work, known in ((linear.LOOK, None), (2 * linear.LOOK, True)):
            self.assertIs(linear.contradictory(relations, work), known)
        for bits, known in ((512, True), (513, None)):
            huge = 2 ** (bits - 1)
            self.assertIs(linear.contradictory((("le", a + huge), ("le", a.times(-1)))), known)
            self.assertIs(linear.contradictory((("le", a.times(huge) + b + 1), ("le", a.times(-1)), ("le", b.times(-1)))), known)
        # A number that is too large does not hide what the others show.
        self.assertIs(linear.contradictory((*relations, *linear.less(a, linear.number(2 ** 600)))), True)

    def test_many_numbers_can_be_excluded(self):
        """Also in the middle: the two sides are then open, but only a few times."""
        a = linear.atom("a")
        for most in (2, 40):
            limits = (*linear.at_most(linear.number(1), a), *linear.at_most(a, linear.number(most)))
            for name in (a, a.times(-1)):
                apart = [("ne", a - at if name is a else name + at) for at in range(1, most + 1)]
                self.assertIs(linear.contradictory((*limits, *apart)), True, most)
                for left in (0, most // 2, most - 1):
                    self.assertIs(linear.contradictory((*limits, *apart[:left], *apart[left + 1:])), False, (most, left))

    def test_other_numbers_that_are_not_zero_cost_little(self):
        """Nothing else speaks of them, or only the one fact that they differ from ``x``."""
        x, y, z = map(linear.atom, "xyz")
        for count in (1, 60):
            for letter in ("a", "zz"):  # their names come before or after the others
                others = [linear.atom(f"{letter}{at:02}") for at in range(count)]
                pairs = [relation for one in others for relation in (
                    *linear.different(one, linear.NOTHING), *linear.different(one, x))]
                for known, relations in (
                    (True, (*linear.equal(x, y), *linear.different(x, y))),
                    (True, (*linear.at_most(x, y), *linear.at_most(y, z), *linear.at_most(z, x), *linear.different(x, z))),
                    (True, (*linear.less(linear.NOTHING, x), *linear.less(x, linear.number(3)),
                            *linear.different(x, linear.number(1)), *linear.different(x, linear.number(2)))),
                    (False, linear.less(x, y)),
                    (False, (*linear.at_most(x, y), *linear.different(x, y))),
                ):
                    self.assertIs(linear.contradictory((*relations, *pairs), 20_000), known, (count, letter, relations))

    def test_a_split_with_an_impossible_half_goes_first(self):
        """The other numbers have limits, so they are not left out. Each can be above or below 0."""
        x, y, z = map(linear.atom, "xyz")
        claim = (*linear.at_most(x, y), *linear.at_most(y, z), *linear.at_most(z, x), *linear.different(x, z))
        between = (*linear.less(linear.NOTHING, x), *linear.less(x, linear.number(3)),
                   *linear.different(x, linear.number(1)), *linear.different(x, linear.number(2)))
        for letter in ("a", "zz"):
            others = [relation for at in range(20) for one in [linear.atom(f"{letter}{at:02}")] for relation in (
                *linear.at_most(linear.number(-5), one), *linear.at_most(one, linear.number(5)), ("ne", one))]
            for relations in (claim, between):
                self.assertIs(linear.contradictory((*relations, *others)), True, (letter, relations))

    def test_a_question_can_need_both_halves(self):
        """Each number is -1 or 1, and only all of them together are impossible."""
        for count, known in ((2, True), (3, True), (16, None)):
            relations, total = [], linear.NOTHING
            for at in range(count):
                one = linear.atom(at)
                relations += [*linear.at_most(linear.number(-1), one), *linear.at_most(one, linear.number(1)), ("ne", one)]
                total += one
            # The sum is odd exactly if there is an odd number of them. This says the opposite.
            odd = linear.equal(total, linear.atom("half").times(2) + (count + 1) % 2)
            self.assertIs(linear.contradictory((*relations, *odd)), known, count)
            self.assertIs(linear.contradictory((*relations, *linear.equal(total, linear.number(count)))), False)

    def test_hard_questions_end(self):
        """Many long rows with large numbers, which a hidden point satisfies."""
        rng = random.Random(5)
        for count, rows, bits in ((20, 40, 60), (20, 120, 500), (64, 64, 500)):
            point = [rng.randrange(-50, 50) for _ in range(count)]
            relations = []
            for _ in range(rows):
                form = linear.NOTHING
                for at in range(count):
                    if rng.random() < .3:
                        form += linear.atom(at).times(rng.randint(-2 ** bits, 2 ** bits))
                form -= sum(factor * point[at] for at, factor in form.terms) + rng.randrange(2)
                relations.append(("le", form))
            self.ends(relations, (False, None))
        # Here the rows are short. Each look finds that one half is impossible, again and again.
        a, b = map(linear.atom, "ab")
        self.ends((*linear.less(a.times(10 ** 9 + 7), b.times(10 ** 9)), *linear.less(linear.NOTHING, a),
                   *linear.at_most(b.times(10 ** 9), a.times(10 ** 9 + 7) + 2)), (None,))
        self.ends([relation for at in range(1000) for relation in linear.equal(
            linear.atom(at).times(2) + 1, linear.atom(at + 1).times(3))], (None,))

    def ends(self, relations, answers):
        start = time.process_time()
        self.assertIn(linear.contradictory(relations), answers)
        self.assertLess(time.process_time() - start, 3)


if __name__ == "__main__":
    unittest.main()
