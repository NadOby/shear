"""GH-302: types of parameters and results are proven before activation
(docs/experimental/GH-302-plan.md)."""

import random
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from shear import ActivationRejected, ContractRejected, EntityID, Runtime
from shear import contracts, facts, machine
from shear.canonical import CanonicalNode
from shear.constraints import (
    AllOf, AnyOf, ConstraintResult, EvaluationContext, Evaluator, External, IntRange, IsKind, Length, Named, Rest)
from shear.contracts import check_state
from shear.lang import Function, LanguageError, define, links, load, run
from shear.reconcile import ReconcileError, reconcile
from shear.operations import CODE_ROLES
from shear.relations import Relation, relation_of
from shear.state import State
from shear.syntax import parse, render_program
from shear.transforms import transform_with_mapping
from shear.values import Value
from tests.test_claims import each_kind

TREE = """\
type Tree =
    Leaf(value: int)
    Node(left: Tree, right: Tree)
    Many(first: Tree, rest: Tree...)
    Note(text: str, by?: str)
"""
TAKE = "fn take(items: tuple, count: int in 0..) -> tuple:\n    slice(items, 0, count)\n"
NEED = "fn need(n: int) -> int:\n    n\n"


def E(name):
    return EntityID(name)


def program(text):
    return load(parse(text))


def changed(state, contents):
    return transform_with_mapping(state, contents, {entity: entity for entity in state.values}).destination


class Case(unittest.TestCase):
    def accept(self, text):
        return Runtime(program(text))

    def refuse(self, text, **facts):
        """The first failure is described by ``facts``."""
        with self.assertRaises(ContractRejected) as caught:
            Runtime(program(text))
        self.assertFacts(caught.exception, **facts)
        return caught.exception

    def assertFacts(self, error, **facts):
        found = dict(error.failures[0].facts())
        for name, expected in facts.items():
            self.assertEqual(found.get(name), expected, name)

    def assertFails(self, runtime, name, *args, **facts):
        """Running ends in ``contract_rejected``."""
        with self.assertRaises((LanguageError, ActivationRejected)) as caught:
            run(runtime, E(name), *args, may_activate=True)
        origin, kind, detail, _ = caught.exception.error
        self.assertEqual((origin, kind), ("runtime", "contract_rejected"))
        for fact, expected in facts.items():
            self.assertEqual(dict(detail).get(fact), expected, fact)


class ClaimTests(Case):
    def test_a_wrong_argument_is_the_callers_fault(self):
        error = self.refuse(TAKE + 'fn main():\n    take((1, 2), "a")\n', clause="requires", contract=E("take"),
                            parameter="count", failed=IntRange(0), got=("str",), result="violated",
                            must_fix="caller", constraint=IntRange(0))
        self.assertEqual(error.failures[0].where[0], E("main"))
        self.assertIn("count", str(error))
        self.assertIn("int in 0..", str(error))
        self.assertIsInstance(error, ActivationRejected)

    def test_a_wrong_result_is_the_functions_fault(self):
        self.refuse('fn f(n: int) -> int:\n    if n == 0:\n        "zero"\n    else:\n        n\n', clause="guarantees",
                    contract=E("f"), parameter=None, must_fix="function", result="violated", got=("str",))
        self.refuse("fn f() -> int:\n    true\n", result="violated", got=("bool",))

    def test_what_is_not_known_is_refused(self):
        self.refuse(NEED + "fn main(x):\n    need(x)\n", result="unknown", parameter="n")
        self.refuse(NEED + "fn other():\n    1\nfn main():\n    need(other())\n", result="unknown")
        self.accept(NEED + "fn main(x: int):\n    need(x)\n")

    def test_all_failures_are_reported(self):
        error = self.refuse(NEED + 'fn main():\n    need("a")\n    need(1)\n    need(none)\n')
        self.assertEqual(len(error.failures), 2)

    def test_the_number_of_arguments(self):
        self.refuse(NEED + "fn main():\n    need(1, 2)\n", clause="arity", must_fix="caller", result="violated")

    def test_a_function_line_must_fit_its_function(self):
        runtime = self.accept("fn f(n: int):\n    n\n")
        result = define(runtime.active.state, {E("f"): Function(("m",), ("arg", "m"))})
        with self.assertRaises(ContractRejected) as caught:
            runtime.activate(result)
        self.assertFacts(caught.exception, clause="signature", contract=E("f"))

    def test_raising_and_dead_code_are_fine(self):
        self.accept('fn f(x) -> int:\n    raise("never", x)\n')
        self.accept(NEED + 'fn main():\n    if 1 == 2:\n        need("a")\n    else:\n        0\n')

    def test_programs_without_types_are_left_alone(self):
        runtime = self.accept('fn g(n):\n    n + 1\nfn f():\n    catch(g("a"))\n')
        self.assertEqual(run(runtime, E("f"))[0], "failed")

    def test_recursion_needs_only_the_function_line(self):
        runtime = self.accept("fn fact(n: int in 0..) -> int in 1..:\n    if n == 0:\n        1\n    else:\n"
                              "        n * fact(n - 1)\n")
        self.assertEqual(run(runtime, E("fact"), 5), 120)
        self.refuse("fn down(n: int in 0..) -> int:\n    down(n - 1)\n", parameter="n", failed=IntRange(0))

    def test_a_circle_proves_nothing_false_about_calls_that_end(self):
        five = "fn f(n: int in 0..) -> int in 5..5:\n    {}\nfn g(n: int in 0..) -> int in 5..5:\n    f(n)\n"
        self.accept(five.format("g(n)"))  # never returns, so it never returns anything else
        self.accept(five.format("5 if n == 0 else g(n - 1)"))
        self.refuse(five.format("4 if n == 0 else g(n - 1)"), must_fix="function", failed=IntRange(5, 5))


class KnowledgeTests(Case):
    def test_tests_of_a_value(self):
        for condition in ("x == 3", 'inspect(x)[0] == "int"', "x == 1 or x == 2", 'not (inspect(x)[0] != "int")',
                          'inspect(x)[0] == "int" and x < 5'):
            with self.subTest(condition=condition):
                self.accept(NEED + f"fn main(x):\n    if {condition}:\n        need(x)\n    else:\n        0\n")
        for condition in ('inspect(x)[0] == "str"', 'inspect(x)[0] == "int" or x == none', "x == x"):
            with self.subTest(condition=condition):
                self.refuse(NEED + f"fn main(x):\n    if {condition}:\n        need(x)\n    else:\n        0\n")

    def test_a_kind_kept_in_a_name(self):
        self.accept(NEED + 'fn main(x):\n    let kind = inspect(x)[0]\n    if kind == "int":\n        need(x)\n'
                    "    else:\n        0\n")
        self.accept(NEED + 'fn main(x):\n    let seen = inspect(x)\n    if seen[0] == "int":\n        need(seen[1])\n'
                    "    else:\n        0\n")

    def test_ranges(self):
        head = "fn low(n: int in 0..9) -> int in 0..9:\n    n\n"
        self.accept(head + "fn main(n: int in 1..10):\n    low(n - 1)\n")
        self.accept(head + "fn main(n: int):\n    if n < 0 or n > 9:\n        0\n    else:\n        low(n)\n")
        self.accept(head + "fn main(n: int in 0..3):\n    low(n * 3)\n")
        self.refuse(head + "fn main(n: int in 0..9):\n    low(n + 1)\n")
        self.refuse(head + "fn main(n: int):\n    if n < 10:\n        low(n)\n    else:\n        0\n")

    def test_match_and_fields(self):
        runtime = self.accept(TREE + "fn sum(t: Tree) -> int:\n    match t:\n        Leaf:\n            t.value\n"
                              "        Node:\n            sum(t.left) + sum(t.right)\n        Many:\n"
                              "            sum(t.first) + all(t.rest)\n        Note:\n            0\n"
                              "fn all(trees: tuple) -> int:\n    len(trees)\n")
        self.assertEqual(run(runtime, E("sum"), ("node", ("leaf", 2), ("many", ("leaf", 3), ("leaf", 9)))), 6)
        self.refuse(TREE + "fn f(t: Tree) -> int:\n    match t:\n        Leaf:\n            t.value\n        Note:\n"
                    "            t.text\n        else:\n            0\n", clause="guarantees")

    def test_shapes_that_are_built(self):
        self.accept(TREE + "fn f(t: Tree) -> Tree:\n    Node(Leaf(1), Many(t, t, Note(\"a\")))\n")
        self.refuse(TREE + 'fn f(t: Tree) -> Tree:\n    Node(Leaf("a"), t)\n')
        self.refuse(TREE + "fn f(t: Tree) -> Tree:\n    (\"node\", t)\n", result="violated")

    def test_parts_of_a_wider_type(self):
        self.accept(TREE + "type Wide = Tree | int\nfn g(w: Wide) -> Wide:\n    w\nfn f(t: Tree) -> Wide:\n    g(t)\n")
        self.refuse(TREE + "type Wide = Tree | int\nfn f(w: Wide) -> Tree:\n    w\n", result="unknown")

    def test_equal_types_with_other_names(self):
        self.accept(TREE + TREE.replace("Tree", "Bush") + "fn f(t: Tree) -> Bush:\n    t\n")

    def test_cells(self):
        head = NEED + "cell count: int in 0.. = 0\n"
        self.accept(head + "fn main() -> int in 0..:\n    need(count)\n    count\n")
        self.refuse(head + 'cell name: str = "a"\nfn main():\n    need(name)\n', result="violated")

    def test_slices_and_joined_tuples(self):
        head = "record Pair(a: int, b: str)\nfn f(p: Pair) -> Pair:\n    p\n"
        self.accept(head + 'fn main():\n    f((1,) ++ ("a",))\n')
        self.accept(head + "fn main(p: Pair):\n    f(p[:1] ++ p[1:])\n")
        self.refuse(head + 'fn main():\n    f(("a",) ++ (1,))\n', result="violated")

    def test_catch(self):
        self.accept(NEED + 'fn main(x):\n    let r = catch(need(1))\n    if r[0] == "ok":\n        need(r[1])\n'
                    "    else:\n        0\n")
        self.refuse(NEED + "fn main(x):\n    let r = catch(need(1))\n    need(r[1])\n")


class OutsideTests(Case):
    def test_the_host(self):
        runtime = self.accept(TAKE)
        self.assertEqual(run(runtime, E("take"), (1, 2), 1), (1,))
        self.assertFails(runtime, "take", (1, 2), "a", clause="requires", parameter="count", result="violated",
                         got=("str",), contract=E("take"), must_fix="caller")
        self.assertFails(runtime, "take", (1, 2), -1)
        self.assertEqual(run(runtime, E("take"), (1, 2), 0), ())

    def test_apply_is_a_check_at_run_time(self):
        runtime = self.accept(NEED + "fn main(x):\n    catch(apply(ref(need), (x,)))\nfn bare(x):\n"
                              "    apply(ref(need), (x,))\n")
        self.assertEqual(run(runtime, E("main"), 1), ("ok", 1))
        outcome, (origin, kind, _, where) = run(runtime, E("main"), "a")
        self.assertEqual((outcome, origin, kind, where[0]), ("failed", "runtime", "contract_rejected", E("main")))
        self.assertFails(runtime, "bare", "a")

    def test_closures(self):
        runtime = self.accept(NEED + "fn main(x):\n    let f = closure(y) captures(): need(y)\n    f(x)\n")
        self.assertEqual(run(runtime, E("main"), 1), 1)
        self.assertFails(runtime, "main", "a", parameter="n")
        self.refuse(NEED + 'fn main():\n    closure() captures(): need("a")\n', result="violated")

    def test_trial(self):
        runtime = self.accept(NEED + "fn main(x):\n    trial(need(x), need = fn(n): n + 1)\n")
        self.assertEqual(run(runtime, E("main"), 1, may_activate=True), 2)
        self.assertFails(runtime, "main", "a")


class RememberedTests(Case):
    """GH-313: an argument that fits is checked once."""

    TEXT = "record Row(parts: int...)\nfn f(t: Row, u):\n    len(t)\nfn g(t: Row):\n    0\n"

    def checks(self, runtime, *calls):
        """How many times a type is evaluated, and what the calls give."""
        evaluated, original = [], machine._evaluate_admission_constraint

        def evaluate(constraint, value, *more):
            evaluated.append(value)
            return original(constraint, value, *more)

        outcomes = []
        with mock.patch.object(machine, "_evaluate_admission_constraint", evaluate):
            for name, *args in calls:
                try:
                    outcomes.append(run(runtime, E(name), *args))
                except LanguageError as error:
                    outcomes.append(str(error))
        return len(evaluated), outcomes

    def test_the_same_content_is_checked_once(self):
        runtime = Runtime(program(self.TEXT))
        self.assertEqual(self.checks(runtime, ("f", (1, 2), 0), ("f", (1, 2), 9), ("f", tuple([1, 2]), 0)), (1, [2, 2, 2]))
        self.assertEqual(self.checks(runtime, ("f", (1, 3), 0), ("g", (1, 2)), ("g", (1, 2)))[0], 2)

    def test_equal_for_python_is_not_the_same_content(self):
        runtime = Runtime(program(self.TEXT))
        for wrong in ((True, 2), ("1", 2), [1, 2], ((1, 2),)):
            with self.subTest(wrong=wrong):
                _, (fits, first, again) = self.checks(runtime, ("f", (1, 2), 0), ("f", wrong, 0), ("f", wrong, 0))
                self.assertEqual((fits, first), (2, again))
                self.assertIn("t of f needs", first)

    def test_each_parameter_has_its_own_type(self):
        runtime = Runtime(program("record A(parts: int...)\nrecord B(parts: str...)\nfn f(a: A, b: B):\n    0\n"))
        _, (first, second) = self.checks(runtime, ("f", (1,), ("x",)), ("f", (1,), (1,)))
        self.assertEqual(first, 0)
        self.assertIn("b of f needs", second)

    def test_a_type_with_another_meaning(self):
        runtime = Runtime(program(self.TEXT))
        self.assertEqual(self.checks(runtime, ("f", (1, 2), 0))[1], [2])
        runtime.activate(reconcile(runtime.active.state, self.TEXT.replace("int...", "str...")))
        self.assertIn("t of f needs", self.checks(runtime, ("f", (1, 2), 0))[1][0])

    def test_what_the_host_decides_is_asked_each_time(self):
        state = changed(program(self.TEXT), {E("Row"): External("now")})
        answers = [ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.SATISFIED]
        context = EvaluationContext({"now": Evaluator(lambda subject: answers.pop(0))})
        _, (first, second, third) = self.checks(Runtime(state, context), *[("f", (1, 2), 0)] * 3)
        self.assertEqual((first, third), (2, 2))
        self.assertIn("t of f needs", second)
        limited = Runtime(program(self.TEXT), EvaluationContext(budget=50))
        self.assertEqual(self.checks(limited, *[("f", (1, 2), 0)] * 2), (2, [2, 2]))

    def test_what_is_not_known_is_not_remembered(self):
        runtime = Runtime(changed(program(self.TEXT), {E("Row"): External("nobody")}))
        count, (first, second) = self.checks(runtime, *[("f", (1, 2), 0)] * 2)
        self.assertEqual((count, first), (2, second))
        self.assertIn("t of f needs", first)

    def test_a_context_with_its_own_rules_is_asked_each_time(self):
        answers = [ConstraintResult.SATISFIED, ConstraintResult.VIOLATED]

        class Own(EvaluationContext):
            def evaluate_constraint(self, constraint, subject):
                return answers.pop(0)

        _, (first, second) = self.checks(Runtime(program(self.TEXT), Own()), *[("f", (1, 2), 0)] * 2)
        self.assertEqual(first, 2)
        self.assertIn("t of f needs", second)

    def test_values_that_only_look_alike(self):
        class Masked(str):
            __repr__ = lambda self: "'a'"

        class Hidden(int):
            __repr__ = lambda self: "1"

        def node(kind, *parts):
            return CanonicalNode(("__type__", kind, parts))

        text = 'record T(k: "a"...)\nrecord N(k: int in 0..5 ...)\nrecord L(k: tuple...)\n'
        runtime = Runtime(program(text.replace(" ...)", "...)") + "".join(
            f"fn {name}(x: {kind}):\n    0\n" for name, kind in (("t", "T"), ("n", "N"), ("l", "L")))))
        for name, right, wrong in (("t", (Masked("a"),), (Masked("evil"),)), ("t", ("a",), (Masked("evil"),)),
                                   ("n", (Hidden(1),), (Hidden(99),)), ("n", (1,), (Hidden(99),)),
                                   ("l", node("tuple", ("__type__", "list", ())), ([],))):
            with self.subTest(name=name, wrong=wrong):
                _, (first, second) = self.checks(runtime, (name, right), (name, wrong))
                self.assertEqual(first, 0)
                self.assertIn(f"x of {name} needs", second)

    def test_the_form_of_the_content_counts(self):
        runtime = Runtime(program("""\
record L(k: tuple...)
record O(a: int in 0..5, b?: int)
record A(v: 1)
record B(v: 2)
record P(a: A, b: B, c: A)
fn l(x: L):
    0
fn o(x: O):
    0
fn p(x: P):
    0
"""))
        a, b = (CanonicalNode(("__type__", "tuple", (one,))) for one in (1, 2))
        for name, right, wrong in (("l", ((1, 2),), ((1,), 2)), ("o", (1, 2), (12,)),
                                   ("p", CanonicalNode(("__type__", "tuple", (a, b, a))),
                                    CanonicalNode(("__type__", "tuple", (a, b, b))))):
            with self.subTest(wrong=wrong):
                _, (first, second) = self.checks(runtime, (name, right), (name, wrong))
                self.assertEqual(first, 0)
                self.assertIn(f"x of {name} needs", second)

    def test_shared_parts_are_read_once(self):
        runtime = Runtime(program("""\
record Any(parts...)
fn eat(f: Any):
    0
fn grow(f, n):
    let g = f[0]
    let h = f[0]
    if n > 0:
        grow((closure() captures(g, h): (g, h),), n - 1)
    else:
        f
fn main(n):
    apply(ref(eat), [grow((closure() captures(): 1,), n)])
"""))
        self.assertEqual([run(runtime, E("main"), 60) for _ in range(2)], [0, 0])
        self.assertEqual(len(contracts.program_of(runtime.active.state)._fitting), 1)

    def test_several_threads(self):
        runtime = Runtime(program(self.TEXT))
        before = sys.getswitchinterval()
        self.addCleanup(sys.setswitchinterval, before)
        sys.setswitchinterval(1e-6)
        with mock.patch.object(contracts, "REMEMBERED", 2), ThreadPoolExecutor(4) as pool:
            results = [pool.submit(lambda one=one: [run(runtime, E("f"), (one, at), 0) for at in range(300)]) for one in range(4)]
            self.assertTrue(all(one.result() == [2] * 300 for one in results))
        self.assertEqual(len(contracts.program_of(runtime.active.state)._fitting), 2)

    def test_the_oldest_is_forgotten(self):
        runtime = Runtime(program(self.TEXT))
        with mock.patch.object(contracts, "REMEMBERED", 2):
            self.assertEqual(self.checks(runtime, *[("f", (one,), 0) for one in (1, 2, 1, 3, 2, 3, 1)])[0], 4)
        self.assertEqual(len(contracts.program_of(runtime.active.state)._fitting), 2)

    def test_content_that_python_does_not_print(self):
        runtime = Runtime(program(self.TEXT))
        self.assertEqual(self.checks(runtime, *[("f", (10 ** 5000,), 0)] * 2), (2, [1, 1]))
        texts = Runtime(program(self.TEXT.replace("int...", "str...")))
        self.assertEqual(self.checks(texts, *[("f", ("\ud800",), 0)] * 2)[1][0], self.checks(texts, ("f", ("\ud800",), 0))[1][0])


class UpdateTests(Case):
    UPDATE = """\
fn g(n: int) -> int:
    n + 1
fn main(n: int):
    let done = catch(activate(g = fn(n): (n, "text")))
    (done, g(n))
"""

    def test_a_program_cannot_break_its_own_types(self):
        runtime = self.accept(self.UPDATE)
        before = runtime.active.state
        (outcome, (origin, kind, detail, where)), answer = run(runtime, E("main"), 5, may_activate=True)
        self.assertEqual((outcome, origin, kind, answer), ("failed", "runtime", "contract_rejected", 6))
        facts = dict(detail)
        self.assertEqual((facts["clause"], facts["contract"], facts["got"]), ("guarantees", E("g"), ("tuple",)))
        self.assertIs(runtime.active.state, before)

    def test_a_good_update_is_accepted(self):
        runtime = self.accept(self.UPDATE.replace('(n, "text")', "n * 2"))
        self.assertEqual(run(runtime, E("main"), 5, may_activate=True), (("ok", None), 10))

    def edited(self, runtime, *changes):
        text = render_program(runtime.active.state)
        for old, new in changes:
            self.assertIn(old, text)
            text = text.replace(old, new)
        return reconcile(runtime.active.state, text)

    def test_running_code_blocks_an_update_until_it_ends(self):
        for changes in (
            # The callee asks for more, and the new caller knows that.
            (("g(n: int)", "g(n: int in 0..)"), ("g(m)", "g(0)")),
            # The callee returns something else, and the new caller does not mind.
            (("g(n: int) -> int", "g(n: int) -> str"), ("n + 1", '"a"'), ("let r = g(m)\n    r", "1")),
            # Another number of parameters.
            (("g(n: int)", "g(n: int, k: int)"), ("g(m)", "g(m, m)")),
        ):
            with self.subTest(changes=changes):
                runtime = self.accept("fn g(n: int) -> int:\n    n + 1\nfn main(m: int) -> int:\n"
                                      "    let r = g(m)\n    r\n")
                frame = runtime.enter(E("main"))
                update = self.edited(runtime, *changes)
                with self.assertRaises(ContractRejected) as caught:
                    runtime.activate(update)
                self.assertFacts(caught.exception, running=True)
                with self.assertRaises(ContractRejected):
                    runtime.trial(update)
                frame.release()
                runtime.activate(update)

    def test_running_code_reads_new_cells(self):
        runtime = self.accept("type T = int\ncell c: T = 0\n" + NEED + "fn main() -> int:\n    need(c)\n")
        frame = runtime.enter(E("main"))
        update = self.edited(runtime, ("type T = int", "type T = int | str"),
                             ("    need(c)", "    1"))
        with self.assertRaises(ContractRejected):
            runtime.activate(update)
        frame.release()
        runtime.activate(update)

    def test_running_code_that_is_not_concerned_blocks_nothing(self):
        runtime = self.accept("fn g(n: int) -> int:\n    n + 1\nfn main(m: int) -> int:\n    g(m)\n")
        frame = runtime.enter(E("main"))
        runtime.activate(self.edited(runtime, ("n + 1", "n + 2")))
        frame.release()

    def test_a_type_that_grows(self):
        text = TREE + ("fn size(t: Tree) -> int:\n    match t:\n        Leaf:\n            1\n        else:\n            2\n"
                       "fn main(t: Tree) -> int:\n    size(t)\n")
        runtime = self.accept(text)
        frame = runtime.enter(E("main"))
        # Old code passes an old tree to a function that takes more.
        runtime.activate(self.edited(runtime, ("    Leaf(value: int)\n", "    Leaf(value: int)\n    Dot()\n")))
        frame.release()
        self.assertEqual(run(runtime, E("main"), ("dot",)), 2)
        frame = runtime.enter(E("main"))
        with self.assertRaises(ContractRejected):
            runtime.activate(self.edited(runtime, ("    Dot\n", "")))
        frame.release()
        runtime.activate(self.edited(runtime, ("    Dot\n", "")))
        self.assertFails(runtime, "main", ("dot",))


class TextTests(Case):
    def test_reconcile_changes_types_and_function_lines(self):
        before = TREE + "cell best: int = 0\nfn f(t: Tree):\n    t\nfn g(n: int) -> int:\n    n\n"
        after = (TREE.replace("text: str", "words: str") + "record Pair(a: int, b: int)\ncell best: int = 0\n"
                 "fn f(t: Tree, p: Pair) -> int:\n    p.a\nfn h(p: Pair):\n    f(Leaf(1), p)\n")
        runtime = self.accept(before)
        result = reconcile(runtime.active.state, after)
        self.assertEqual(render_program(result.destination), render_program(program(after)))
        frame = runtime.activate(result)
        self.assertEqual(run(runtime, E("h"), (3, 4)), 3)
        self.assertFalse(frame.state.contains(E("g.signature")))
        back = reconcile(runtime.active.state, before)
        self.assertEqual(render_program(back.destination), render_program(program(before)))
        runtime.activate(back)

    def test_the_note_is_gone(self):
        self.assertNotIn("not checked", render_program(program(TAKE)))


# -- generated programs ----------------------------------------------------------


class ReviewTests(Case):
    """What the independent review found."""

    def within(self, seconds, action):
        began = time.process_time()
        action()
        self.assertLess(time.process_time() - began, seconds)

    def test_calls_count_and_not_the_link_table(self):
        state = load(parse(NEED + "fn main(x):\n    need(x)\n"))
        hidden = define(state, {E("main.links"): links(E("main"))}).destination
        with self.assertRaises(ContractRejected):
            Runtime(hidden)

    def test_a_deep_path_into_an_unknown_value(self):
        self.within(2, lambda: self.accept("fn f(x) -> int:\n    if x" + "[0]" * 12 + " == 1:\n        1\n    else:\n        2\n"))
        lines = "".join(f"    let x{at} = x{at - 1}[0]\n" for at in range(1, 13))
        self.within(4, lambda: self.accept(f"fn f(x0: tuple) -> int:\n{lines}    1\n"))

    def test_slice_bounds_below_zero(self):
        for bounds in ("(1, 2), -3, 1", "(1, 2), 0, -1", "(1, 2), -3, -1"):
            text = f"fn f() -> int:\n    let r = catch(slice({bounds}))\n    len(r)\n"
            self.assertEqual(run(self.accept(text), E("f")), 2)
            self.accept(f"fn f() -> int:\n    slice({bounds})\n")

    def test_a_deep_value_is_checked_to_its_end(self):
        text = ("type L =\n    Nil()\n    Cons(h: int, t: L)\nfn f(l: L) -> int:\n    1\n"
                "fn main(l):\n    catch(apply(ref(f), (l,)))\n")
        deep, wrong = ("nil",), ("nil", 1)
        for at in range(3000):
            deep, wrong = ("cons", at, deep), ("cons", at, wrong)
        runtime = self.accept(text)
        self.assertEqual(run(runtime, E("main"), ("cons", 1, ("nil",))), ("ok", 1))
        self.assertEqual(run(runtime, E("main"), deep), ("ok", 1))
        self.assertFails(runtime, "f", wrong, result="violated", got=("tuple",), parameter="l")
        self.assertEqual(run(runtime, E("main"), wrong)[0], "failed")

    def test_types_that_never_meet_the_same_name(self):
        b, c = (AllOf(IsKind("tuple"), Length(1), Rest(0, Rest(0, Named(E(name))))) for name in "BC")
        state = parse("type B = int\ntype C = int\ntype X = int\nfn g() -> X:\n    raise(\"a\", 1)\nfn main():\n    g()\n")
        both = AllOf(Named(E("B")), Rest(0, Named(E("C"))))
        state = changed(state, {E("B"): b, E("C"): c, E("X"): both})
        Runtime(load(state))
        types = facts.Types(state)
        self.assertTrue(facts.meet(types.fact(Named(E("B"))), types.fact(Rest(0, Named(E("C"))))))

    def test_squares_of_squares(self):
        """The exact value of a number that gets too long is forgotten, and not the sign."""

        for step, wanted in (("v{0} * v{0}", "1.."), ("v{0} * v{0} - v{0}", ""), ("(v{0} + 1) * v{0}", "1.."),
                             ("v{0} * v{0} * v0", "1.."), ("v{0} * (0 - v0)", "")):
            with self.subTest(step=step):
                self.within(5, lambda: self.accept(self.repeated(step, 40, wanted)))

        self.within(5, lambda: self.accept(self.repeated("v{0} * v{0}", 40, "..-1", "0 - v40")))
        self.refuse(self.repeated("v{0} * v{0}", 40, "..0"))

        # One that is not too long is known exactly.
        with mock.patch.object(contracts, "DIGITS", 51):
            for number, fits in ((2 ** 51 - 1, True), (2 ** 51, False), (1 - 2 ** 51, True), (-2 ** 51, False)):
                for left, right in ((number, 1), (1, number)):
                    text = self.repeated("v0", 0, "0..0", f"{left} * {right} - {number}")
                    self.assertEqual(fits, not check_state(load(parse(text))), (left, right))

    def test_a_limit_that_replaces_a_long_number(self):
        self.assertEqual(2 ** 16, contracts.DIGITS)  # docs/checked_types.md names it

        with mock.patch.object(contracts, "DIGITS", 4):
            for a, b, wanted, fits in (
                    (17, 1, "8..", True), (17, 1, "9..", False), (17, 1, "..17", False), (15, 1, "15..15", True),
                    (17, -1, "..-8", True), (17, -1, "..-9", False), (17, -1, "-17..", False), (-15, 1, "-15..-15", True)):
                text = f"fn f(a: int in {a}..{a}, b: int in {b}..{b}) -> int in {wanted}:\n    let c = a * b\n    c\n"
                with self.subTest(a=a, b=b, wanted=wanted):
                    self.assertEqual(fits, not check_state(load(parse(text))))

            for low, fits in ((8, True), (9, False)):  # without an upper limit
                text = f"fn f(a: int in 5.., b: int in 5..) -> int in {low}..:\n    let c = a * b\n    c\n"
                self.assertEqual(fits, not check_state(load(parse(text))), low)

    @staticmethod
    def repeated(step, times, wanted, result=""):
        lines = "".join(f"    let v{at + 1} = {step.format(at)}\n" for at in range(times))
        return f"fn f(v0: int in 3..3) -> int{' in ' + wanted if wanted else ''}:\n{lines}    {result or f'v{times}'}\n"

    def test_very_large_integers(self):
        large = "9" * 3000
        error = self.refuse(f"fn f() -> str:\n    {large} * {large}\n", clause="guarantees", got=("int",))
        self.assertIn("returns 2**19931", str(error))
        error = self.refuse(f"fn f() -> str:\n    0 - {large} * {large}\n")
        self.assertIn("returns -2**19931", str(error))
        runtime = self.accept(f"fn f(s: str) -> str:\n    s\nfn main():\n    catch(apply(ref(f), ({large} * {large},)))\n")
        self.assertEqual(run(runtime, E("main"))[0], "failed")

    def test_a_type_of_many_shapes(self):
        def many(count, wrong=""):
            shapes = "".join(f"    S{at}(v: T, w?: int)\n" for at in range(count))
            cases = "".join(f"        S{at}:\n            e.v\n" for at in range(count))
            return f"type T =\n    Leaf(v: int)\n{shapes}fn f(e: T) -> T:\n    match e:\n        Leaf:\n            {wrong or 'e'}\n{cases}"

        self.within(5, lambda: self.accept(many(120)))
        self.within(5, lambda: self.refuse(many(120, "none"), clause="guarantees"))

    def test_only_the_first_failures_are_printed(self):
        calls = ", ".join(['need("a")'] * 8)
        error = self.refuse(NEED + f"fn main():\n    ({calls})\n")
        self.assertEqual(len(error.failures), 8)
        self.assertEqual(str(error).count("needs int"), 5)
        self.assertIn("and 3 more", str(error))
        for count, more in ((5, False), (6, True)):
            error = self.refuse(NEED + "fn main():\n    (" + ", ".join(['need("a")'] * count) + ")\n")
            self.assertEqual("; and 1 more" in str(error), more)

    def test_conditions_grouped_to_the_left(self):
        test = "x == 0"
        for at in range(1, 12):
            test = f"({test} or x == {at})"
        text = f"fn f(x) -> int:\n    if {test}:\n        x\n    else:\n        0\n"
        self.within(2, lambda: self.accept(text))
        self.refuse(text.replace("        0\n", "        x\n"), result="unknown")

    def test_function_lines_that_name_no_function(self):
        state = parse(NEED)
        entity = next(one for one in state.values if one.value == "need.signature")
        held = relation_of(state.values[entity])
        broken = Relation(held.kind, {"function": (E("need"),)}, held.payload)
        failures = check_state(changed(state, {entity: broken}))
        self.assertEqual([(one.clause, one.where) for one in failures], [("signature", (entity, entity))])

    def test_code_that_belongs_to_another_function(self):
        """Nobody would see a call in it, or a change of it (GH-404). Only a graph built by hand has such code."""
        state = program(NEED + "fn g(x: int in 0..) -> int:\n    need(x)\nfn m(x):\n    x\nfn h() -> int:\n    need(2)\n")
        definition, call = (relation_of(state.values[E(name)]) for name in ("m", "h/0.0"))
        body = Relation(definition.kind, {**definition.roles, "body": E("g/0.0")}, definition.payload)
        argument = Relation(call.kind, {**call.roles, "args": (E("m/0.0"),)}, call.payload)
        for entity, content, function, node in ((E("m"), body, "m", "g/0.0"), (E("h/0.0"), argument, "h", "m/0.0")):
            wrong = changed(state, {entity: content})
            for _ in range(2):  # the second answer is remembered
                failure, = check_state(wrong)
                self.assertEqual(("signature", E(function), (E(function), E(function)), "function"),
                                 (failure.clause, failure.contract, failure.where, failure.must_fix))
                self.assertIn(f"{function} has the code {node}, which it does not own", str(failure))
            with self.assertRaises(ContractRejected):
                Runtime(wrong)
        # A program without contracts is not looked at.
        self.assertEqual((), check_state(changed(load(parse("fn g(x):\n    x\nfn m(x):\n    x\n")), {E("m"): body})))

    def test_every_place_for_code(self):
        """In each operation, each place that holds code can hold that of another function."""
        seen = set()
        for name, state in each_kind():
            foreign = E("free/0.0")
            for at in state.owned_children(E("f")):
                node = relation_of(state.values[at])
                for role in CODE_ROLES.get(node.kind, ()):
                    held = node.roles[role]
                    for wrong in (*((*held[:one], foreign, *held[one + 1:]) for one in range(len(held))),) if isinstance(held, tuple) else (foreign,):
                        seen.add((node.kind, role))
                        bad = changed(state, {at: Relation(node.kind, {**node.roles, role: wrong}, node.payload)})
                        with self.subTest(name=name, kind=node.kind, role=role):
                            self.assertIn("f has the code free/0.0, which it does not own", str(check_state(bad)[0]))
        self.assertEqual({(kind, role) for kind, roles in CODE_ROLES.items() for role in roles}, seen)

    def test_code_that_the_function_does_not_own_itself(self):
        """The function has the same nodes in each case, so a remembered answer would hide a wrong one."""
        state = program("fn need(a: int in 0..) -> int:\n    a\nfn m(x):\n    [need(1), x]\n")
        self.assertEqual((), check_state(state))
        owned = {owner: [*nodes] for owner, nodes in state.ownership.items()}
        for name, literal, inside in (("a node of the function owns it", 1, {E("m/0.3"): [E("m/0.2")]}), ("no owner", 1, {}),
                                      ("its content changes", "s", {})):
            rest = {**owned, E("m"): [one for one in owned[E("m")] if one != E("m/0.2")], **inside}
            values = {**state.values, E("m/0.2"): Value.create(E("m/0.2"), Relation("lit", {}, literal))}
            contracts._ANSWERS.clear()
            with self.subTest(name):
                self.assertIn("m has the code m/0.2, which it does not own", str(check_state(State.create(values, rest))[0]))

    def test_a_program_without_types_can_still_update_itself(self):
        for update in ("let d = activate(b = fn(): 2)\n    let e = x\n    b()", "let e = x\n    trial(b(), b = fn(): 2)"):
            state = load(parse(f"fn g(x):\n    x\nfn b():\n    1\nfn m(x):\n    {update}\n"))
            at, node = next((at, node) for at in state.owned_children(E("m")) if (node := relation_of(state.values[at])).kind == "let"
                            and relation_of(state.values[node.roles["value"]]).kind == "arg")
            state = changed(state, {at: Relation("let", {**node.roles, "value": E("g/0.0")}, node.payload)})
            with self.subTest(update):
                answer = run(Runtime(state), E("m"), 5, may_activate=True)
                self.assertIn(2, answer if isinstance(answer, tuple) else (answer,))

    def test_code_of_another_function_that_still_runs(self):
        """Types in only one of both versions are enough to look at it."""
        text = "fn need(n):\n    n\nfn g(x):\n    need(x)\nfn m(x):\n    x\n"
        plain, typed = program(text), program(text.replace("need(n)", "need(n: int) -> int", 1))
        definition = relation_of(plain.values[E("m")])
        body = Relation(definition.kind, {**definition.roles, "body": E("g/0.0")}, definition.payload)
        for name, old, new, wrong in (("types arrive", plain, typed, True), ("types go", typed, plain, True),
                                      ("no types", plain, plain, False)):
            contracts._ANSWERS.clear()
            with self.subTest(name):
                found = contracts.check_running(changed(old, {E("m"): body}), new, [E("m")])
                self.assertEqual(["m has the code g/0.0, which it does not own (at m)"] * wrong,
                                 [str(one).partition("m is still running: ")[2] for one in found])

    def test_a_type_cannot_become_a_function(self):
        state = program("type a = int\nfn main():\n    1\n")
        with self.assertRaisesRegex(ReconcileError, "a is a type"):
            reconcile(state, "fn a():\n    1\nfn main():\n    1\n")
        state = program("fn a():\n    1\nfn main():\n    1\n")
        text = render_program(parse("type a = int\nfn main():\n    1\n"))
        self.assertEqual(render_program(reconcile(state, text).destination), text)

    def test_a_condition_kept_in_a_name(self):
        self.accept('fn f(x) -> int:\n    let ok = inspect(x)[0] == "int"\n    if ok:\n        x\n    else:\n        0\n')
        self.accept("fn f(n: int) -> int in 0..:\n    let low = n < 0\n    if not low:\n        n\n    else:\n        0\n")
        self.refuse('fn f(x) -> int:\n    let ok = inspect(x)[0] == "int"\n    if ok:\n        0\n    else:\n        x\n')
        # A cell may have changed since it was tested.
        self.refuse(NEED + "cell c: int | str = 1\nfn f() -> int:\n    let ok = c == 1\n    if ok:\n        c\n    else:\n        0\n")

    def test_a_name_with_a_new_meaning(self):
        runtime = self.accept("type T = int\nfn need(n: T) -> T:\n    n\nfn main(n: T) -> T:\n    let r = need(n)\n    r\n")
        text = render_program(runtime.active.state)
        self.assertIn("type T = int\n", text)
        update = reconcile(runtime.active.state, text.replace("type T = int\n", "type T = str\n"))
        frame = runtime.enter(E("main"))
        with self.assertRaises(ContractRejected) as caught:
            runtime.activate(update)
        self.assertIn("n of need needs the new T and gets the old T", str(caught.exception))
        self.assertIn("main promises the old T and returns the new T", str(caught.exception))
        frame.release()
        runtime.activate(update)
        self.assertEqual(run(runtime, E("main"), "a"), "a")


STATE = """\
record State(stock: int in 0.., gone: int in 0..)
record States(items: State...)
record Small(n: int in 0..9)
record After(name: str, more: int in 1..5...)
type Event =
    Out(n: int in 0..)
    Both(state: State, n: int in 0..)
    Nothing()
"""


class PartTests(Case):
    """Relations between integers also prove the parts of a value (GH-377)."""

    def guarded(self, line, yes, no="none", test="b <= a"):
        return f"{STATE}fn f({line}:\n    if {test}:\n        {yes}\n    else:\n        {no}\n"

    def test_a_difference_is_right_in_every_place(self):
        line = "a: int in 0.., b: int in 0..) -> "
        for result, yes in (
            ("State | none", "State(a - b, 0)"),
            ("State | none", "State(0, a - b)"),
            ("State | none", "State(a - b, a - b + 1)"),
            ("State | none", "let c = a - b\n        State(c, 0)"),
            ("State | none", "let s = State(0, a - b)\n        s"),
            ("State | none", "let s = State(0, a - b)\n        let t = s\n        t"),
            ("State | none", "[7, a - b, 1][1:3]"),
            ("State | none", "[a - b] ++ [b]"),
            ("State | none", "let c = [7, a - b, 1]\n        c[1:3]"),
            ("States | none", "let c = [State(0, a - b), State(0, 1)]\n        c"),
            ("States | none", "let c = [State(0, 1), State(0, a - b)]\n        [State(1, 1), ...c]"),
            ("Event | none", "Out(a - b)"),
            ("Event | none", "Both(State(1, a - b), a - b)"),
            ("States | none", "[State(1, 2), State(a - b, 0), State(0, a - b)]"),
        ):
            with self.subTest(yes):
                self.accept(self.guarded(line + result, yes))

    def test_an_argument_and_an_item_of_a_list(self):
        self.accept(self.guarded("a: int in 0.., b: int in 0..)", "g(State(a - b, 0))") + "fn g(s: State):\n    s\n")
        self.accept(self.guarded("s: State, n: int in 0..) -> State", "State(s.stock - n, s.gone)", "s", "n <= s.stock"))
        # The new item comes before a list of unknown length.
        self.accept(self.guarded("all: States, a: int in 0.., b: int in 0..) -> States", "[State(a - b, 0), ...all]", "all"))

    def test_both_ends_of_a_range(self):
        line = "a: int, b: int) -> Small | none"
        self.accept(self.guarded(line, "Small(a - b)", test="b <= a and a - b < 10"))
        self.accept(self.guarded(line, "Small(a - b)", test="b <= a and a <= b + 9"))
        self.refuse(self.guarded(line, "Small(a - b)", test="b <= a and a <= b + 10"), result="unknown")
        self.refuse(self.guarded(line, "Small(a - b)", test="b <= a + 1 and a <= b + 9"), result="unknown")
        # One end is known from the range of a name, and the other one from the test.
        self.accept(self.guarded("a: int in ..9, b: int in 0..) -> Small | none", "Small(a - b)"))

    def test_the_items_after_others(self):
        line = "a: int, b: int) -> After | none"
        self.accept(self.guarded(line, '["x", 1, a - b]', test="b < a and a < b + 6"))
        self.refuse(self.guarded(line, '["x", 1, a - b]', test="b <= a and a < b + 6"), result="unknown")
        self.refuse(self.guarded(line, '["x", a - b, b - a]', test="b < a and a < b + 6"), result="unknown")

    def test_what_is_wrong_stays_refused(self):
        line = "a: int in 0.., b: int in 0..) -> "
        for result, yes in (
            ("State | none", "State(b - a, 0)"),
            ("State | none", "State(a - b, b - a)"),
            ("State | none", "State(a - b - 1, 0)"),
            ("State | none", "[a - b]"),
            ("State | none", "let s = State(0, b - a)\n        s"),
            ("State | none", "let c = [a - b, b - a, 1]\n        c[1:3]"),
            ("States | none", "let c = [State(a - b, b - a)]\n        c"),
            ("Event | none", "Both(State(1, b - a), a - b)"),
            ("States | none", "[State(a - b, 0), State(0, b - a)]"),
        ):
            with self.subTest(yes):
                self.refuse(self.guarded(line + result, yes))
        self.refuse(self.guarded(line + "State", "State(0, 0)", "State(a - b, 0)"))  # the other branch

    def test_the_message_names_the_part_that_is_not_proven(self):
        error = self.refuse(self.guarded("a: int in 0.., b: int in 0.., c: int) -> State", "State(a - b, c)", "State(0, 0)"))
        self.assertIn("item [1] needs int in 0..", str(error))

    def test_an_item_that_may_be_missing_is_not_claimed(self):
        # The list may be empty, so the difference may be its first item or a later one.
        self.refuse(STATE + "fn f(all: tuple, a: int in 0.., b: int in 0..) -> State | none:\n    if b <= a:\n"
                    "        all ++ [a - b, 0]\n    else:\n        none\n")
        self.refuse(self.guarded("a: int in 0.., b: int in 0.., n: int in 0..2) -> State | none", "[a - b, 0][0:n]"))

        opt = STATE + "record Opt(x: int in 0.., y?: int in 0..)\nrecord One(x: int in 0..)\n"
        self.refuse(opt + "fn f(o: Opt) -> State:\n    o\n", result="unknown")
        self.refuse(opt + "fn f(o: One | none) -> One:\n    o\n", result="unknown")
        # Nor if a difference stands in it.
        self.refuse(opt + "fn f(a: int in 0.., b: int in 0.., c: bool) -> State:\n    if b <= a:\n"
                    "        let o = [a - b] if c else [a - b, 0]\n        o\n    else:\n        [0, 0]\n", result="unknown")

    def test_only_an_upper_end(self):
        up = "record Up(x: int in ..0)\nfn f(a: int, b: int) -> {}:\n    {} if b <= a else {}\n"
        self.accept(up.format("Up", "Up(b - a)", "Up(0)"))
        self.accept(up.format("int in ..0", "b - a", "0"))
        self.refuse(up.format("Up", "Up(a - b)", "Up(0)"), result="unknown")
        self.refuse(up.format("int in ..0", "b - a + 1", "0"), result="unknown")

    def proofs(self, text, refuted=contracts._Walk.refuted):
        """How many ranges the checker tries to prove for the parts of values."""
        with (mock.patch.object(contracts._Walk, "shown", autospec=True, side_effect=contracts._Walk.shown) as shown,
              mock.patch.object(contracts._Walk, "refuted", refuted)):
            failures = check_state(program(text))
        return shown.call_count, len(failures)

    def test_only_what_is_needed_is_proven(self):
        """Proving every range of a type took 15 s for a list of 30 items and a type of 400 shapes."""
        shapes = "".join(f"    C{at}(n: int in {at}..)\n" for at in range(40))
        items = ", ".join(["C0(a - b)", "C3(7)"] * 10)
        text = (f"type Many =\n{shapes}record All(items: Many...)\nfn f(a: int in 0.., b: int in 0..) -> All:\n"
                f"    if b <= a:\n        [{items}]\n    else:\n        []\n")
        self.assertEqual((10, 0), self.proofs(text))  # not for other shapes, and not for what the 7 already says

        self.assertEqual((1, 0), self.proofs(
            self.guarded("a: int in 0.., b: int in 0..) -> State | none", "State(a - b, b)")))  # b is known

        def hard(walk, store, relations):
            walk.gave_up = True
            return False

        # After a proof that gives up the value is refused, so the others are not tried.
        self.assertEqual((1, 1), self.proofs(text.replace("Many", "More"), refuted=hard))

    def test_a_type_that_contains_itself(self):
        tree = "type Tree =\n    Leaf(n: int in 0..)\n    Node(left: Tree, right: Tree)\n"
        body = "fn f(t: Tree, a: int in 0.., b: int in 0..) -> Tree:\n    if b <= a:\n        {}\n    else:\n        t\n"
        self.accept(tree + body.format("Node(Node(t, Leaf(a - b)), t)"))
        self.refuse(tree + body.format("Node(Node(t, Leaf(b - a)), t)"))

    def test_a_type_that_is_itself_or_another(self):
        """Text cannot say this, but a graph can."""
        state = program("type Count = int in 0..\nfn f(a: int in 0.., b: int in 0..) -> Count:\n"
                        "    if b <= a:\n        a - b\n    else:\n        0\n")
        Runtime(changed(state, {E("Count"): AnyOf(Named(E("Count")), IntRange(0))}))

    def test_four_levels(self):
        tree = "type Tree =\n    Leaf(n: int in 0..)\n    Node(left: Tree)\n"
        body = "fn f(a: int in 0.., b: int in 0..) -> Tree:\n    if b <= a:\n        {}\n    else:\n        Leaf(0)\n"
        self.accept(tree + body.format("Node(Node(Node(Leaf(a - b))))"))
        self.refuse(tree + body.format("Node(Node(Node(Node(Leaf(a - b)))))"), result="unknown")


class GeneratedTests(unittest.TestCase):
    def test_accepted_programs_keep_their_types(self):
        from tests.checked_types_fuzz import Fuzz

        fuzz = Fuzz()
        for seed in range(60):
            with self.subTest(seed=seed):
                fuzz.program(random.Random(seed))
        self.assertGreater(fuzz.accepted, 10)
        self.assertGreater(fuzz.refused, 10)


if __name__ == "__main__":
    unittest.main()
