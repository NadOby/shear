"""GH-302: types of parameters and results are proven before activation
(docs/experimental/GH-302-plan.md)."""

import random
import unittest

from shear import ActivationRejected, ContractRejected, EntityID, Runtime
from shear.constraints import IntRange, IsKind
from shear.lang import Function, LanguageError, define, load, run
from shear.reconcile import reconcile
from shear.syntax import parse, render_program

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
            runtime.activate(self.edited(runtime, ("    Dot()\n", "")))
        frame.release()
        runtime.activate(self.edited(runtime, ("    Dot()\n", "")))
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
