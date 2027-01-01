"""GH-359: functions that call each other, in a circle or in a tree of calls.

The same functions in Python give the expected results.
"""
import random
import unittest

from shear import EntityID, Runtime
from shear.contracts import check_state
from shear.lang import load, run
from shear.syntax import parse

TEXT = """
# A circle of two. The calls are the last step, so none of them waits.
fn even(n: int in 0..) -> bool:
    true if n == 0 else odd(n - 1)
fn odd(n: int in 0..) -> bool:
    false if n == 0 else even(n - 1)

# A circle of three in which each call waits.
fn one(n: int in 0..) -> int in 0..:
    0 if n == 0 else 1 + two(n - 1)
fn two(n: int in 0..) -> int in 0..:
    0 if n == 0 else 2 + three(n - 1)
fn three(n: int in 0..) -> int in 0..:
    0 if n == 0 else 3 + one(n - 1)

# A tree of calls: each function calls both.
fn left(n: int in 0.., a: int) -> int:
    a if n == 0 else 2 * left(n - 1, a + 1) - right(n - 1, a)
fn right(n: int in 0.., a: int) -> int:
    a - 1 if n == 0 else left(n - 1, right(n - 1, 0 - a)) + 1

# A tree of data: one function for a node, one for the list of its children.
type Tree =
    Leaf(value: int)
    Node(children: Trees)
record Trees(items: Tree...)

fn total(tree: Tree) -> int:
    match tree:
        Leaf:
            tree.value
        Node:
            total_from(tree.children, 0)
fn total_from(trees: Trees, i: int in 0..) -> int:
    total(trees[i]) + total_from(trees, i + 1) if i < len(trees) else 0

fn negated(tree: Tree) -> Tree:
    match tree:
        Leaf:
            Leaf(0 - tree.value)
        Node:
            Node(negated_from(tree.children, 0, []))
fn negated_from(trees: Trees, i: int in 0.., done: Trees) -> Trees:
    if i < len(trees):
        negated_from(trees, i + 1, [...done, negated(trees[i])])
    else:
        done

# An error deep in a circle.
fn down(n: int in 0..) -> int:
    raise("bottom", n) if n == 0 else 1 + again(n - 1)
fn again(n: int in 0..) -> int:
    down(n)
fn safe(n: int in 0..):
    catch(down(n))[0]
"""


def left(n, a):
    return a if n == 0 else 2 * left(n - 1, a + 1) - right(n - 1, a)


def right(n, a):
    return a - 1 if n == 0 else left(n - 1, right(n - 1, -a)) + 1


def tree(rng, depth):
    if depth == 0 or rng.random() < .3:
        return ("leaf", rng.randint(-9, 9))
    return ("node", tuple(tree(rng, depth - 1) for _ in range(rng.randrange(4))))


def total(one):
    return one[1] if one[0] == "leaf" else sum(map(total, one[1]))


def negated(one):
    return ("leaf", -one[1]) if one[0] == "leaf" else ("node", tuple(map(negated, one[1])))


class MutualRecursion(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.state = load(parse(TEXT))
        cls.runtime = Runtime(cls.state)

    def gives(self, expected, name, *args):
        with self.subTest(name, args=args):
            self.assertEqual(expected, run(self.runtime, EntityID(name), *args))

    def test_the_contracts_are_proven(self):
        self.assertEqual([], list(check_state(self.state)))

    def test_a_circle_of_tail_calls_does_not_pile_up(self):
        for n in (0, 1, 2, 7, 100_001):  # more calls than can wait
            self.gives(n % 2 == 0, "even", n)
            self.gives(n % 2 == 1, "odd", n)

    def test_a_circle_of_waiting_calls(self):
        for n in (0, 1, 2, 3, 4, 5, 20_000):
            self.gives(n // 3 * 6 + (0, 1, 3)[n % 3], "one", n)

    def test_a_tree_of_calls(self):
        for n in range(7):
            for a in (-2, 0, 3):
                self.gives(left(n, a), "left", n, a)
                self.gives(right(n, a), "right", n, a)

    def test_a_tree_of_data(self):
        rng = random.Random(359)
        for _ in range(30):
            one = tree(rng, 5)
            self.gives(total(one), "total", one)
            self.gives(negated(one), "negated", one)

    def test_an_error_leaves_the_whole_circle(self):
        self.gives("failed", "safe", 9)
        with self.assertRaisesRegex(ValueError, "down: bottom"):
            run(self.runtime, EntityID("down"), 9)

    def test_a_circle_without_end_reaches_the_limit(self):
        runtime = Runtime(load(parse("fn f(n):\n    1 + g(n)\nfn g(n):\n    1 + f(n)\n")))
        with self.assertRaisesRegex(ValueError, "100000"):
            run(runtime, EntityID("f"), 1)

    def test_a_broken_promise_in_the_circle_is_found(self):
        wrong = TEXT.replace("0 if n == 0 else 3 + one(n - 1)", "0 - 1 if n == 0 else 3 + one(n - 1)")
        self.assertNotEqual(TEXT, wrong)
        (failure,) = check_state(load(parse(wrong)))
        self.assertIn("three", str(failure))


if __name__ == "__main__":
    unittest.main()
