"""GH-316: the programs in programs/ load from disk and give the right results."""
import itertools
import math
import random
import unittest
from pathlib import Path

from shear import EntityID, Runtime
from shear.canonical import canonicalize
from shear.contracts import check_state
from shear.lang import LanguageError, load, run
from shear.syntax import parse, parse_files

PROGRAMS = Path(__file__).resolve().parents[1] / "programs"


# The files that a program needs besides its own.
SHARED = {"graph": ("shared/graphs.sr",), "components": ("shared/graphs.sr",)}


def texts(name):
    """The files of a program with their names, its own file last."""
    files = (*SHARED.get(name, ()), f"{name}.sr")
    return [(file, (PROGRAMS / file).read_text(encoding="utf-8")) for file in files]


def program(name, *more):
    return load(parse_files([*texts(name), *more]))


def fizzbuzz(limit):
    words = {(True, True): "FizzBuzz", (True, False): "Fizz", (False, True): "Buzz"}
    return tuple(words.get((n % 3 == 0, n % 5 == 0), n) for n in range(1, limit + 1))


class Programs:
    @classmethod
    def setUpClass(cls):
        cls.runtime = Runtime(program(cls.name))

    def run_(self, name, *args):
        return run(self.runtime, EntityID(name), *args)

    def gives(self, expected, name, *args):
        self.assertEqual(canonicalize(expected), canonicalize(self.run_(name, *args)))

    def test_every_condition_is_proven(self):
        self.assertEqual([], list(check_state(program(self.name))))


class BasicTests(Programs, unittest.TestCase):
    name = "basic"

    def test_hello(self):
        self.assertEqual("Hello, world!", self.run_("hello"))

    def test_max_of(self):
        for a, b in ((1, 2), (2, 1), (3, 3), (-5, 0)):
            self.assertEqual(max(a, b), self.run_("max_of", a, b))

    def test_factorial(self):
        for n in range(12):
            self.assertEqual(math.factorial(n), self.run_("factorial", n))

    def test_both_forms_of_fibonacci(self):
        expected = [0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55]
        self.assertEqual(expected, [self.run_("fib", n) for n in range(11)])
        self.assertEqual(expected, [self.run_("fib_loop", n, 0, 1) for n in range(11)])

    def test_gcd(self):
        for a in range(1, 13):
            for b in range(1, 13):
                self.assertEqual(math.gcd(a, b), self.run_("gcd", a, b))

    def test_lists(self):
        for items in ((), (4,), (1, 2, 3), (5, 5, -2, 0)):
            self.assertEqual(sum(items), self.run_("sum_from", items, 0, 0))
            self.gives(items[::-1], "reverse_from", items, 0, ())
            for value in (0, 1, 3, 5):
                place = items.index(value) if value in items else None
                self.assertEqual(place, self.run_("find_from", items, value, 0))

    def test_fizzbuzz(self):
        for limit in (0, 1, 3, 5, 15, 47):
            self.gives(fizzbuzz(limit), "fizzbuzz", limit, 1, 1, 1, ())


class NumberTests(Programs, unittest.TestCase):
    name = "numbers"

    def test_division_is_that_of_python(self):
        numbers = (*range(-20, 21), 10**30, -10**30)
        for a in numbers:
            for b in (1, 2, 3, 7, 19, 20, 21, 10**9):
                self.assertEqual((a // b, a % b), (self.run_("quotient", a, b), self.run_("remainder", a, b)))

    def test_division_by_zero_is_refused(self):
        source = (PROGRAMS / "numbers.sr").read_text(encoding="utf-8")
        for divisor in ("0", "-2", "n"):
            state = load(parse(f"{source}\nfn wrong(n: int):\n    quotient(n, {divisor})\n"))
            (found,) = check_state(state)
            self.assertIn("b of quotient needs int in 1..", str(found))

    def test_functions_that_divide(self):
        for a in range(13):
            self.assertEqual(a % 2 == 0, self.run_("is_even", a))
            self.gives(tuple(map(int, reversed(str(a * 97)))), "digits", a * 97, ())
            self.assertEqual((-3) ** a, self.run_("to_the_power", -3, a, 1))
            for b in range(13):
                self.assertEqual(math.gcd(a, b), self.run_("gcd_by_division", a, b))
        self.assertEqual(fizzbuzz(31), tuple(self.run_("fizz_line", n) for n in range(1, 32)))


def reachable(graph, start, steps, limit):
    """The same search with one list for each step."""
    found, edge = [start], [start]
    for _ in range(steps):
        edge = list(dict.fromkeys(
            to for node in edge if node < len(graph) for to in graph[node] if to not in found))
        found += edge
    return tuple(found) if len(found) <= limit else "full"


class GraphTests(Programs, unittest.TestCase):
    name = "graph"

    def test_a_caller_can_rely_on_the_limit(self):
        caller = """
fn count(graph: Graph, limit: int in 1..) -> int:
    with {{
        guarantees: {},
    }}
    let found = reachable(graph, 0, 2, limit)
    if found == "full":
        1
    else:
        len(found)
"""
        for claim, proven in (("1 <= result and result <= limit", True), ("result < limit", False)):
            failures = check_state(program("graph", ("caller.sr", caller.format(claim))))
            self.assertEqual(proven, not failures, claim)

    def test_small_graphs(self):
        ring = ((1,), (2,), (3,), (0,))
        for graph, start, steps, expected in (
            (ring, 2, 0, (2,)), (ring, 2, 1, (2, 3)), (ring, 2, 3, (2, 3, 0, 1)), (ring, 2, 99, (2, 3, 0, 1)),
            (((0, 0), ()), 0, 5, (0,)),  # an edge to itself, twice
            (((2, 1), (3,), (3,), ()), 0, 1, (0, 2, 1)), (((2, 1), (3,), (3,), ()), 0, 2, (0, 2, 1, 3)),
            (((7,),), 0, 3, (0, 7)), ((), 4, 3, (4,)),  # numbers without a node
        ):
            self.gives(expected, "reachable", graph, start, steps, 4)

    def test_the_limit_counts_all_nodes_of_the_result(self):
        star = ((1, 2, 3), (), (), ())
        self.gives((0, 1, 2, 3), "reachable", star, 0, 1, 4)
        self.gives("full", "reachable", star, 0, 1, 3)
        self.gives((0,), "reachable", star, 0, 0, 1)

    def test_random_graphs(self):
        rng, full = random.Random(275), 0
        for _ in range(150):
            size = rng.randrange(1, 9)
            graph = tuple(tuple(rng.randrange(size + 1) for _ in range(rng.choice((0, 1, 1, 2, 4)))) for _ in range(size))
            args = graph, rng.randrange(size), rng.randrange(6), rng.randrange(1, 10)
            expected = reachable(*args)
            full += expected == "full"
            self.gives(expected, "reachable", *args)
        self.assertGreater(full, 15)
        self.assertLess(full, 100)


def components(graph):
    """The smallest node that is connected with each node, by a search from each one."""
    near = {node: {node} for node in range(len(graph))}
    for node, edges in enumerate(graph):
        for to in edges:
            if to < len(graph):
                near[node].add(to)
                near[to].add(node)
    found = []
    for node in near:
        seen, work = {node}, [node]
        for one in work:
            work += near[one] - seen
            seen |= near[one]
        found.append(min(seen))
    return tuple(found)


class ComponentTests(Programs, unittest.TestCase):
    name = "components"

    def both(self, expected, graph):
        self.gives(expected, "components", graph)
        self.assertEqual(len(set(expected)), self.run_("count_components", graph))

    def test_small_graphs(self):
        for graph, expected in (
            ((), ()), (((),), (0,)), (((0, 0),), (0,)),  # an edge to itself, twice
            (((), (), ()), (0, 1, 2)), (((), (0,), (1,)), (0, 0, 0)), (((1,), (2,), ()), (0, 0, 0)),
            (((3,), (2,), (), ()), (0, 1, 1, 0)), (((), (), (0, 1), ()), (0, 0, 0, 3)),
            (((), (2,), (), (1, 0)), (0, 0, 0, 0)),  # two groups that a later edge joins
            (((7,), (2, 3), ()), (0, 1, 1)),  # numbers without a node
        ):
            self.assertEqual(expected, components(graph))
            self.both(expected, graph)

    def test_a_long_chain(self):
        self.both((0,) * 12, (*((n + 1,) for n in range(11)), ()))
        self.both((0,) * 12, ((), *((n,) for n in range(11))))

    def test_random_graphs(self):
        rng, sizes = random.Random(275), set()
        for _ in range(120):
            size = rng.randrange(1, 11)
            graph = tuple(tuple(rng.randrange(size + 1) for _ in range(rng.choice((0, 0, 1, 1, 2)))) for _ in range(size))
            expected = components(graph)
            sizes.add(len(set(expected)))
            self.both(expected, graph)
        self.assertGreater(len(sizes), 6)

    def test_parts(self):
        table = (0, 0, 2, 2, 3)
        self.assertEqual([0, 0, 2, 2, 2, 9], [self.run_("root", table, node) for node in (0, 1, 2, 3, 4, 9)])
        self.assertEqual(1, self.run_("root", (0, 5), 1))  # no smaller node, so it is a root
        for place in range(5):
            self.gives((*table[:place], 9, *table[place + 1:]), "put", table, place, 9)
        for a, b, expected in ((1, 4, (0, 0, 0, 2, 3)), (4, 1, (0, 0, 0, 2, 3)), (3, 4, table)):
            self.gives(expected, "join", table, a, b)
        for name, args in (("put", (table, 5, 0)), ("join", (table, 0, 5)), ("join", (table, 5, 0))):
            with self.assertRaisesRegex(LanguageError, f"{name} needs "):
                self.run_(name, *args)


def expression(rng, most):
    """A random expression for programs/expressions.sr."""
    kind = rng.choice(("minus", "sum", "product", "choose")) if most else rng.choice(("num", "name"))
    if kind in ("num", "name"):
        return kind, rng.randint(-3, 3) if kind == "num" else rng.randrange(4)
    if kind in ("sum", "product"):
        return kind, tuple(expression(rng, rng.randrange(most)) for _ in range(rng.randrange(4)))
    return kind, *(expression(rng, rng.randrange(most)) for _ in range(2 if kind == "minus" else 3))


def value_of(e, values):
    kind, *parts = e
    if kind == "num":
        return parts[0]
    if kind == "name":
        return values[parts[0]] if parts[0] < len(values) else 0
    if kind == "choose":
        return value_of(parts[1] if value_of(parts[0], values) > 0 else parts[2], values)
    if kind == "minus":
        return value_of(parts[0], values) - value_of(parts[1], values)
    return (sum if kind == "sum" else math.prod)(value_of(part, values) for part in parts[0])


def names_in(e):
    return e[0] == "name" or sum(map(names_in, e[1] if e[0] in ("sum", "product") else e[1:])) if e[0] != "num" else 0


class ExpressionTests(Programs, unittest.TestCase):
    name = "expressions"

    def test_small_expressions(self):
        two, x = ("num", 2), ("name", 0)
        for e, expected, names in (
            (two, 2, 0), (x, 7, 1), (("name", 3), 0, 1), (("sum", ()), 0, 0), (("product", ()), 1, 0),
            (("minus", x, two), 5, 1), (("product", (two, x, ("sum", (x, two)))), 126, 2),
            (("choose", ("minus", two, x), x, two), 2, 2), (("choose", x, x, two), 7, 2),
        ):
            self.assertEqual(expected, self.run_("value_of", e, (7,)), e)
            self.assertEqual(names, self.run_("names_in", e), e)

    def test_random_expressions(self):
        rng = random.Random(359)
        for _ in range(150):
            e, values = expression(rng, 5), tuple(rng.randint(-4, 4) for _ in range(rng.randrange(4)))
            self.assertEqual(value_of(e, values), self.run_("value_of", e, values), (e, values))
            self.assertEqual(names_in(e), self.run_("names_in", e), e)

    def test_a_deep_expression(self):
        e = ("num", 1)
        for _ in range(3000):
            e = ("sum", (e, ("num", 1)))
        self.assertEqual(3001, self.run_("value_of", e, ()))


def in_order(tree):
    return in_order(tree[1]) + [tree[2]] + in_order(tree[3]) if tree[0] == "branch" else []


def levels(tree):
    return 1 + max(levels(tree[1]), levels(tree[3])) if tree[0] == "branch" else 0


class SortedTreeTests(Programs, unittest.TestCase):
    name = "sorted_tree"

    def test_random_numbers(self):
        rng, full = random.Random(359), 0
        for _ in range(50):
            items = tuple(rng.randint(-9, 9) for _ in range(rng.randrange(12)))
            limit = rng.randint(0, 9)
            tree = self.run_("tree_of", items, limit)
            whole = self.run_("tree_of", items, len(items))
            self.assertEqual(sorted(items), in_order(whole))
            full += tree == "full"
            self.assertEqual("full" if levels(whole) > limit else whole, tree, (items, limit))
            for value in range(-3, 4):
                self.assertIs(value in items, self.run_("contains", whole, value))
            low, high = rng.randint(-9, 9), rng.randint(-9, 9)
            self.assertEqual(sum(n for n in items if low <= n < high), self.run_("sum_between", whole, low, high))
        self.assertGreater(full, 9)

    def test_one_more_number(self):
        old = self.run_("tree_of", (5, 3, 8), 4)
        self.gives(self.run_("tree_of", (5, 3, 8, 9), 4), "insert", old, 9, 4)
        self.gives("full", "insert", old, 9, 2)


def formula(rng, most):
    """A random formula for programs/derivative.sr."""
    kind = rng.choice(("plus", "times", "power")) if most else rng.choice(("number", "unknown"))
    if kind == "number":
        return kind, rng.randint(-2, 3)
    if kind == "unknown":
        return kind,
    if kind == "power":
        return kind, formula(rng, rng.randrange(most)), rng.randint(1, 3)
    return kind, formula(rng, rng.randrange(most)), formula(rng, rng.randrange(most))


def factors(f):
    """A formula as the factors of 1, x, x * x and so on."""
    def times(a, b):
        found = [0] * (len(a) + len(b) - 1)
        for i, one in enumerate(a):
            for j, other in enumerate(b):
                found[i + j] += one * other
        return found

    kind, *parts = f
    if kind == "number":
        return [parts[0]]
    if kind == "unknown":
        return [0, 1]
    a = factors(parts[0])
    if kind == "power":
        found = [1]
        for _ in range(parts[1]):
            found = times(found, a)
        return found
    b = factors(parts[1])
    if kind == "times":
        return times(a, b)
    return [x + y for x, y in zip(a + [0] * len(b), b + [0] * len(a))]


class DerivativeTests(Programs, unittest.TestCase):
    name = "derivative"

    def test_small_formulas(self):
        x, three = ("unknown",), ("number", 3)
        for f, expected in ((three, ("number", 0)), (x, ("number", 1)), (("plus", x, three), ("number", 1)),
                            (("times", three, x), three), (("power", x, 1), ("number", 1)),
                            (("power", x, 2), ("times", ("number", 2), x)), (("times", three, three), ("number", 0))):
            self.gives(expected, "derivative", f)

    def test_random_formulas(self):
        rng = random.Random(359)
        for _ in range(60):
            f = formula(rng, 4)
            expected = [place * one for place, one in enumerate(factors(f))][1:]
            found = self.run_("derivative", f)
            for x in range(-2, 3):
                self.assertEqual(sum(one * x**place for place, one in enumerate(factors(f))), self.run_("value_at", f, x))
                self.assertEqual(sum(one * x**place for place, one in enumerate(expected)), self.run_("value_at", found, x), f)


class SummaryTests(Programs, unittest.TestCase):
    name = "summary"

    def test_lists(self):
        self.assertIsNone(self.run_("summarize", ()))
        rng = random.Random(370)
        for _ in range(30):
            items = tuple(rng.randint(-9, 9) for _ in range(rng.randint(1, 9)))
            summary, limit = (len(items), sum(items), min(items), max(items)), rng.randint(-9, 9)
            above = sum(limit < one for one in items)
            self.gives(summary, "summarize", items)
            self.assertEqual(above, self.run_("count_above", items, limit))
            self.gives((summary, above), "describe", items, limit)
        self.gives(((7, 38, -9, 25), 2), "example")


class LedgerTests(Programs, unittest.TestCase):
    name = "ledger"

    def test_totals(self):
        rng, kinds = random.Random(370), ("deposit", "withdrawal", "transfer")
        for _ in range(30):
            events = tuple((rng.choice(kinds), rng.randint(0, 99)) for _ in range(rng.randrange(9)))
            for kind in kinds:
                self.assertEqual(sum(amount for one, amount in events if one == kind),
                                 self.run_(f"{kind}_total", events, 0, 0))

    def test_what_is_no_event(self):
        for events in ((("deposit",),), (("fee", 3),), ((1, 2),)):
            with self.assertRaisesRegex(LanguageError, "events of deposit_total needs Events"):
                self.run_("deposit_total", events, 0, 0)


class RunLengthTests(Programs, unittest.TestCase):
    name = "rle"

    def test_random_lists(self):
        rng = random.Random(370)
        for _ in range(40):
            items = tuple(rng.randint(0, 2) for _ in range(rng.randrange(12)))
            runs = tuple((value, len([*group])) for value, group in itertools.groupby(items))
            self.gives(runs, "encode", items)
            self.gives(items, "decode", runs)
            self.assertIs(True, self.run_("roundtrip", items))
            self.assertEqual(len(runs), self.run_("count_runs", items))
            self.assertEqual(max((count for _, count in runs), default=0), self.run_("longest_run", runs))
            other = tuple(rng.randint(0, 2) for _ in range(rng.randrange(3)))
            self.assertIs(items == other, self.run_("same", items, other, 0))
            self.assertIs(True, self.run_("same", items, items, len(items)))
            self.assertIs(False, self.run_("same", items, items, len(items) + 1))
            n = rng.randrange(14)
            self.gives(items[:n], "safe_first_n", items, n)
            self.gives(runs[n] if n < len(runs) else "none", "run_at_or", runs, n, "none")

    def test_what_is_refused(self):
        with self.assertRaisesRegex(LanguageError, "runs of decode needs RunList"):
            self.run_("decode", ((1, 2), (2, 0)))
        with self.assertRaisesRegex(LanguageError, "no such run"):
            self.run_("run_at", ((1, 2),), 1)
        with self.assertRaisesRegex(LanguageError, "first_n"):
            self.run_("first_n", (1, 2), 3)


if __name__ == "__main__":
    unittest.main()
