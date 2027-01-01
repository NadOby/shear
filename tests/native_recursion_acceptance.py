"""GH-359: native recursion with a proven depth gives the hosted results.

    python3 -B -m tests.native_recursion_acceptance [--seed N] [--programs N]

The room of each call is predicted here from the arguments, without the translator: the depth
times a frame of 24 bytes and 16 for each value that the waiting call still needs. Each call runs
in exactly that room, which ends at a protected page, and once with room to spare. Needs the LLVM
tools that tests/native_functions_harness.py names; tests/native_checks.py runs this.
"""
import argparse
import functools
import random
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments import native_recursion
from shear import EntityID
from shear.contracts import check_state
from shear.lang import load
from shear.syntax import parse
from tests import native_functions_harness as native
from tests import native_contracts_acceptance as contracts
from tests.native_contracts_acceptance import area, built, numbers
from tests.test_programs import PROGRAMS, expression

LINKS = """
record Ints(items: int...)
fn sum_to(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        n + sum_to(n - 1)

# The call waits in the middle of an expression, with values on both sides.
fn mixed(n: int in 0.., a: int, b: int) -> int:
    if n == 0:
        a - b
    else:
        let twice = a + a
        (twice - b) + (mixed(n - 1, b, a - n) - (n + twice))

# Two calls wait in each other.
fn nested(n: int in 0.., a: int) -> int:
    if n == 0:
        a + 1
    elif a < 0:
        0 - a
    else:
        nested(n - 1, nested(n - 1, a) - 3)

# A tail call between waiting calls starts the same level again.
fn zigzag(n: int in 0.., turn: bool, a: int) -> int:
    if n == 0:
        a
    elif turn:
        zigzag(n, false, a + 1)
    else:
        2 * zigzag(n - 1, true, a) - a

# The list gets shorter. Each call needs room for its own part.
fn sum_list(t: Ints) -> int:
    if len(t) == 0:
        0
    else:
        t[0] + sum_list(t[1:])

fn inner_sum(t: Ints) -> int:
    if len(t) < 2:
        len(t)
    else:
        t[0] + inner_sum(t[1:len(t) - 1])

# Tail calls between waiting calls use the room of their level again.
fn stairs(n: int in 0.., k: int in 0.., a: int) -> int:
    if n == 0:
        a
    elif 0 < k:
        let pair = [a, k]
        let most = (pair if a < k else [k, a])
        stairs(n, k - 1, most[0] + len(most))
    else:
        1 + stairs(n - 1, 5, a)

# The condition waits, and both branches go on with the rest.
fn parity(n: int in 0..) -> bool:
    if n == 0:
        true
    else:
        (false if parity(n - 1) else true)

fn chooses(n: int in 0.., a: int) -> int | str:
    if n == 0:
        "end" if a == 3 else a
    else:
        let below = chooses(n - 1, a)
        let more = (chooses(n - 1, a + 1) if below == a else 7)
        n if more == "end" else below

# Errors come from any depth and name the place.
fn fails(n: int in 0.., t: Ints) -> int:
    if n == 0:
        t[0]
    else:
        1 + fails(n - 1, t) * t[n]

# One recursion waits above another.
fn outer(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        sum_to(n) + outer(n - 1)

fn wraps(n: int in 0..) -> int:
    sum_to(n + 1) + sum_to(n)

# A circle of tail calls, and one in which each call waits.
fn even(n: int in 0..) -> bool:
    true if n == 0 else odd(n - 1)
fn odd(n: int in 0..) -> bool:
    false if n == 0 else even(n - 1)
fn ring_a(n: int in 0..) -> int:
    0 if n == 0 else 1 + ring_b(n - 1)
fn ring_b(n: int in 0..) -> int:
    0 if n == 0 else 2 + ring_c(n - 1)
fn ring_c(n: int in 0..) -> int:
    0 if n == 0 else 3 + ring_a(n - 1)

# A tree of calls: each calls both.
fn left(n: int in 0.., a: int) -> int:
    a if n == 0 else 2 * left(n - 1, a + 1) - right(n - 1, a)
fn right(n: int in 0.., a: int) -> int:
    a - 1 if n == 0 else left(n - 1, right(n - 1, 0 - a)) + 1

# Only the first one builds a list for each call.
fn heap_a(n: int in 0..) -> int:
    let items = [n, n + 1, n]
    items[1] if n == 0 else items[0] + heap_b(n - 1)
fn heap_b(n: int in 0..) -> int:
    7 if n == 0 else 1 + heap_a(n - 1)

# The number gets smaller only once in each round.
fn hop(n: int in 0..) -> int:
    1 + land(n)
fn land(n: int in 0..) -> int:
    0 if n == 0 else 2 * hop(n - 1)
"""
TREES = """
type Tree =
    Leaf(value: int)
    Pair(left: Tree, right: Tree)
    Node(children: Trees)
record Trees(items: Tree...)
type Pairs =
    Num(value: int)
    Both(left: Pairs, right: Pairs)
type Links =
    End
    Link(value: int, rest: Links)
"""
WALKS = TREES + """
fn pairs(tree: Pairs) -> int:
    match tree:
        Num:
            tree.value
        Both:
            pairs(tree.left) - 2 * pairs(tree.right)

fn links(list: Links) -> int:
    match list:
        End:
            0
        Link:
            1 + links(list.rest)

# One function for a node and one for its children. Each item waits for the rest.
fn total(tree: Tree) -> int:
    match tree:
        Leaf:
            tree.value
        Pair:
            total(tree.left) + 2 * total(tree.right)
        Node:
            total_from(tree.children, 0)
fn total_from(trees: Trees, i: int in 0..) -> int:
    total(trees[i]) + total_from(trees, i + 1) if i < len(trees) else 0

# The same with a running sum, so only the way down waits.
fn added(tree: Tree, sum: int) -> int:
    match tree:
        Leaf:
            sum + tree.value
        Pair:
            added(tree.right, added(tree.left, sum))
        Node:
            added_from(tree.children, 0, sum)
fn added_from(trees: Trees, i: int in 0.., sum: int) -> int:
    with { requires: i <= len(trees) }
    added_from(trees, i + 1, added(trees[i], sum)) if i != len(trees) else sum

# Without a place: the list gets shorter.
fn first(tree: Tree) -> int:
    match tree:
        Leaf:
            tree.value
        Pair:
            first(tree.left) * 2
        Node:
            1 + rest(tree.children)
fn rest(trees: Trees) -> int:
    0 if len(trees) == 0 else first(trees[0]) + rest(trees[1:])

# An error deep in a tree.
fn picked(tree: Pairs) -> int:
    match tree:
        Num:
            [3, 1, 4, 1, 5][tree.value]
        Both:
            picked(tree.left) + picked(tree.right)

# Ordinary functions above walks.
fn all(trees: Trees, i: int in 0.., best: int) -> int:
    if i < len(trees):
        let here = total(trees[i])
        all(trees, i + 1, here if best < here else best)
    else:
        best
fn wrapped(tree: Pairs) -> int:
    pairs(Both(tree, Both(Num(1), tree)))
fn wrapped_left(tree: Pairs) -> int:
    pairs(Both(Both(Num(1), tree), Num(2)))
fn wrapped_node(tree: Tree) -> int:
    total(Node([tree, Leaf(1), tree]))
fn either(a: Pairs, b: Pairs, which: bool) -> int:
    let chosen = (a if which else b)
    pairs(chosen) + 1

# Two lists that change places. The room needs the longer one.
fn swap_a(a: Trees, b: Trees, n: int in 0..) -> int:
    len([...a, 1]) + swap_b(b, a, n - 1) if 0 < n else 0
fn swap_b(a: Trees, b: Trees, n: int in 0..) -> int:
    len([...a, 1]) + swap_a(a, b, n)
""" + "".join(f"""
# Different ways to say that the place is in the list.
fn place_{at}(trees: Trees, i: int in 0..) -> int:
    {text}
""" for at, text in enumerate((
    "1 + place_0(trees, i + 1) if len(trees) > i else 0",
    "1 + place_1(trees, i + 1) if i + 1 <= len(trees) else 0",
    "1 + place_2(trees, 1 + i) if len(trees) >= i + 1 else 0",
    "0 if len(trees) <= i else 1 + place_3(trees, i + 1)",
    "1 + place_4(trees, i + 2) if i - 1 < len(trees) - 1 else 0",
    "0 if i >= len(trees) or i == 20 else 1 + place_5(trees, i + 1)"))) + """
record T(items: T...)
# The caller tests the place, and the contract passes it on.
fn caller(tree: T, i: int in 0..) -> int:
    1 + tested(tree, i) if i < len(tree) else 0
fn tested(tree: T, i: int in 0..) -> int:
    with { requires: i < len(tree) }
    caller(tree[i], 0) + caller(tree, i + 1)
"""


compare_calls = functools.partial(contracts.compare, entrance=native_recursion.entrance)


def height(value):
    return 1 + max(map(height, value), default=0) if type(value) is tuple else 0


def path(value):
    return 1 + len(value) + max(map(path, value), default=0) if type(value) is tuple else 0


def basic():
    return (PROGRAMS / "basic.sr").read_text(encoding="utf-8")


def frame(values):
    return 24 + 16 * values


ROOM = {
    "factorial": lambda n: n * frame(1),
    "fib": lambda n: n * frame(1),
    "sum_to": lambda n: n * frame(1),
    "mixed": lambda n, a, b: n * frame(3),
    "nested": lambda n, a: n * frame(1),
    "zigzag": lambda n, turn, a: n * frame(1),
    "sum_list": lambda t: len(t) * (frame(1) + area(len(t) - 1)) + area(len(t) - 1),
    "inner_sum": lambda t: len(t) * frame(1) + (len(t) + 1) * area(max(0, len(t) - 2)),
    "stairs": lambda n, _k, _a: n * (frame(0) + 2 * area(2)) + 2 * area(2),
    "parity": lambda n: n * frame(0),
    "chooses": lambda n, a: n * frame(2),
    "fails": lambda n, t: n * frame(2),
    "outer": lambda n: n * frame(1) + n * frame(1),
    "wraps": lambda n: (n + 1) * frame(1),
    "even": lambda n: 0,
    "odd": lambda n: 0,
    "ring_a": lambda n: n * frame(0),
    "ring_b": lambda n: n * frame(0),
    "left": lambda n, a: n * frame(2),
    "right": lambda n, a: n * frame(2),
    "heap_a": lambda n: n * (frame(1) + area(3)) + area(3),
    "heap_b": lambda n: n * (frame(1) + area(3)) + area(3),
    "hop": lambda n: (2 * n + 1) * frame(0),
    "pairs": lambda tree: height(tree) * frame(1),
    "links": lambda list_: height(list_) * frame(0),
    "total": lambda tree: path(tree) * frame(2),
    "total_from": lambda trees, i: path(trees) * frame(2),
    "added": lambda tree, sum_: height(tree) * frame(2),
    "added_from": lambda trees, i, sum_: height(trees) * frame(2),
    "picked": lambda tree: height(tree) * (frame(1) + area(5)) + area(5),
    "all": lambda trees, i, best: path(trees) * frame(2),
    "wrapped": lambda tree: 2 * area(3) + area(2) + (2 + max(1, height(tree))) * frame(1),
    "wrapped_left": lambda tree: 2 * area(3) + 2 * area(2) + (2 + max(1, height(tree))) * frame(1),
    "wrapped_node": lambda tree: area(3) + 2 * area(2) + (7 + max(3, path(tree))) * frame(2),
    "either": lambda a, b, which: max(height(a), height(b)) * frame(1),
    **dict.fromkeys(("swap_a", "swap_b"), lambda a, b, n: (  # the new list is made from ``a`` and ``[1]``
        (2 * n + 1) * frame(1) + (2 * n + 2) * (area(max(len(a), len(b)) + 1) + area(1)))),
    **{f"place_{at}": lambda trees, i: path(trees) * frame(0) for at in range(6)},
}


def few(rng, most):
    return rng.randrange(most)


DRAWS = {
    "factorial": lambda rng: (few(rng, 21),),
    "fib": lambda rng: (few(rng, 12),),
    "sum_to": lambda rng: (rng.choice((few(rng, 9), few(rng, 2000))),),
    "mixed": lambda rng: (few(rng, 40), rng.randint(-9, 9), rng.randint(-9, 9)),
    "nested": lambda rng: (few(rng, 8), rng.randint(-2, 9)),
    "zigzag": lambda rng: (few(rng, 30), rng.random() < .5, rng.randint(-3, 3)),
    "sum_list": lambda rng: (numbers(rng, 20),),
    "inner_sum": lambda rng: (numbers(rng, 20),),
    "stairs": lambda rng: (few(rng, 9), few(rng, 30), rng.randint(-3, 3)),
    "parity": lambda rng: (few(rng, 50),),
    "chooses": lambda rng: (few(rng, 8), rng.randint(0, 4)),
    "fails": lambda rng: (few(rng, 7), numbers(rng, 9)),
    "outer": lambda rng: (few(rng, 30),),
    "wraps": lambda rng: (few(rng, 30),),
    "even": lambda rng: (rng.choice((few(rng, 9), few(rng, 5000))),),
    "odd": lambda rng: (few(rng, 9),),
    "ring_a": lambda rng: (few(rng, 50),),
    "ring_b": lambda rng: (few(rng, 50),),
    "left": lambda rng: (few(rng, 7), rng.randint(-3, 3)),
    "right": lambda rng: (few(rng, 7), rng.randint(-3, 3)),
    "heap_a": lambda rng: (few(rng, 20),),
    "heap_b": lambda rng: (few(rng, 20),),
    "hop": lambda rng: (few(rng, 20),),
}


def tree(rng, most):
    kind = rng.randrange(3) if most else 0
    if kind == 0:
        return "leaf", rng.randint(-5, 5)
    if kind == 1:
        one = tree(rng, most - 1)
        return "pair", one, one if rng.random() < .3 else tree(rng, most - 1)  # the same part twice
    return "node", trees(rng, most - 1)


def trees(rng, most):
    return tuple(tree(rng, most) for _ in range(rng.randrange(4)))


def nest(rng, most):
    return tuple(nest(rng, most - 1) for _ in range(rng.randrange(4))) if most else ()


def pairs(rng, most, values=(-5, 5)):
    if most == 0 or rng.random() < .2:
        return "num", rng.randint(*values)
    return "both", pairs(rng, most - 1, values), pairs(rng, most - 1, values)


def links(length):
    found = ("end",)
    for value in range(length):
        found = "link", value, found
    return found


TREE_DRAWS = {
    "pairs": lambda rng: (pairs(rng, 6),),
    "links": lambda rng: (links(few(rng, 60)),),
    "total": lambda rng: (tree(rng, 5),),
    "total_from": lambda rng: (trees(rng, 4), few(rng, 5)),
    "added": lambda rng: (tree(rng, 5), rng.randint(-3, 3)),
    "added_from": lambda rng: (lambda one: (one, rng.randint(0, len(one)), 1))(trees(rng, 4)),
    "first": lambda rng: (tree(rng, 5),),
    "picked": lambda rng: (pairs(rng, 3, (0, 4) if rng.random() < .5 else (-1, 6)),),
    "all": lambda rng: (trees(rng, 4), few(rng, 3), 0),
    "wrapped": lambda rng: (pairs(rng, 4),),
    "wrapped_left": lambda rng: (pairs(rng, 4),),
    "wrapped_node": lambda rng: (tree(rng, 4),),
    "either": lambda rng: (pairs(rng, 4), pairs(rng, 4), rng.random() < .5),
    "swap_a": lambda rng: (trees(rng, 1), trees(rng, 1), few(rng, 7)),
    "swap_b": lambda rng: (trees(rng, 1), trees(rng, 1), few(rng, 7)),
    **{f"place_{at}": lambda rng: (trees(rng, 2), few(rng, 5)) for at in range(6)},
    "caller": lambda rng: (nest(rng, 4), few(rng, 3)),
    "tested": lambda rng: (lambda one: (one, few(rng, len(one))))((nest(rng, 2), *nest(rng, 4))),
}


def compare_walks(rng, count, directory):
    state = load(parse(WALKS))
    assert not check_state(state), check_state(state)[0]
    names = [line[3:].partition("(")[0] for line in WALKS.splitlines() if line.startswith("fn ")]
    made, image = built(state, names, directory, native_recursion)
    assert not image.problems, image.problems
    for name, draw in TREE_DRAWS.items():
        rooms = ROOM if name in ROOM else None
        print(f"{name}: {compare_calls(made, image, [(name, draw(rng)) for _ in range(count)], rooms)}", flush=True)
    wide = ("node", (("leaf", 1),) * 30)  # much longer than it is high
    compare_calls(made, image, [("first", (wide,)), ("first", (("pair", wide, wide),))], None)
    compare_calls(made, image, [("links", (links(20_000),))], {"links": lambda _: 20_001 * frame(0)})
    most = native_recursion.DEEPEST
    for name, args in (("links", (links(most),)), ("all", ((("node", (("leaf", 1),) * most),), 0, 0))):
        args = native_recursion.entrance(args)
        status = native.run(image, made, [lambda at, a=(name, args): unsupported(at, *a)])
        assert not status[0], f"{name} with too much to wait for: {status[0]}"
    print("deep walks passed")


def compare_expressions(rng, count, directory):
    """programs/expressions.sr as native code."""
    state = load(parse((PROGRAMS / "expressions.sr").read_text(encoding="utf-8")))
    names = ["value_of", "sum_of", "product_of", "names_in", "names_from"]
    made, image = built(state, names, directory, native_recursion)
    assert not image.problems, image.problems
    cases = []
    for _ in range(count):
        e, values = expression(rng, 5), numbers(rng, 4)
        items = tuple(expression(rng, 3) for _ in range(rng.randrange(4)))
        cases += [("value_of", (e, values)), ("sum_of", (items, values, rng.randrange(3), 1)),
                  ("product_of", (items, values, rng.randrange(3))), ("names_in", (e,)), ("names_from", (items, 0))]
    print(f"expressions: {compare_calls(made, image, cases, None)}", flush=True)


def compare(rng, count, directory):
    text = basic() + LINKS
    state = load(parse(text))
    assert not check_state(state), check_state(state)[0]
    names = [line[3:].partition("(")[0] for line in text.splitlines() if line.startswith("fn ")]
    made, image = built(state, [name for name in names if name != "endless"], directory, native_recursion)
    assert not image.problems, image.problems
    for name, draw in DRAWS.items():
        tally = compare_calls(made, image, [(name, draw(rng)) for _ in range(count)], ROOM)
        print(f"{name}: {tally}", flush=True)
    numbered = [name for name in DRAWS if name not in ("sum_list", "inner_sum", "even", "odd")]  # lists, and loops that then never end
    cases = [(name, (-rng.randint(1, 5), *DRAWS[name](rng)[1:])) for name in numbered for _ in range(4)]
    for name, args in cases:
        refusal = native_recursion.refused(state, EntityID(name), args)
        assert native.exact(refusal) == made.hosted(name, args)[0][1], f"{name}{args}"
    print(f"broken contracts: {compare_calls(made, image, cases, outside=True)}")


RECORDS = "record Ints(items: int...)\n"
RECURSION = "fn f(n: int in 0..) -> int:\n    if n == 0:\n        0\n    else:\n{}\n"
RING = """
record T(items: T...)
fn f(x: T, i: int in 0.., j: int in 0..) -> int:
    f0(x, i, j)
{}"""
# (why, text, part of the reason). The function is f.
REFUSED = [
    ("the same number again", "fn f(n: int in 0..) -> int:\n    if n == 0:\n        0\n    else:\n        1 + f(n)\n",
     "no proven limit"),
    ("a number that can be below 0", "fn f(n: int) -> int:\n    if n == 0:\n        0\n    else:\n        1 + f(n - 1)\n",
     "no proven limit"),
    ("a step of 0", "fn f(n: int in 0..) -> int:\n    if n == 0:\n        0\n    else:\n        1 + f(n - 0)\n",
     "no proven limit"),
    ("one call gets smaller and the other does not", """
fn f(n: int in 0.., m: int in 0..) -> int:
    if n == 0 or m == 0:
        0
    elif n < m:
        1 + f(n - 1, m)
    else:
        1 + f(n, m - 1)
""", "no proven limit"),
    ("a tail call makes it larger", """
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    elif n == 7:
        f(n + 9)
    else:
        1 + f(n - 1)
""", "no proven limit"),
    ("a part that is as long", RECORDS + """
fn f(t: Ints) -> int:
    if len(t) == 0:
        0
    else:
        1 + f(t[0:len(t)])
""", "no proven limit"),
    ("a result that can be a list", RECORDS + """
fn f(n: int in 0..) -> Ints:
    if n == 0:
        []
    else:
        [n, ...f(n - 1)]
""", "its result can be a list"),
    ("no result type", "fn f(n: int in 0..):\n    if n == 0:\n        0\n    else:\n        1 + f(n - 1)\n",
     "its result can be a list"),
    ("a depth above it that changes", """
fn g(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n - 1)
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + f(n - 1) + g(f(n - 1) * f(n - 1))
""", None),
    ("a depth far below it that changes", """
fn g(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n - 1)
fn h(n: int in 0..) -> int:
    g(n * n) + 1
fn f(n: int in 0.., m: int in 0..) -> int:
    if n == 0:
        0
    elif n == 7:
        f(n - 1, m + 1)
    else:
        h(m) + f(n - 1, m)
""", "is not known before"),
    ("too many places", RECURSION.format("".join(f"        let x{i} = f(n - 1)\n" for i in range(210)) + "        n"),
     "too many places"),
    ("a long expression", RECURSION.format("        [f(n - 1)" + ", n" * 900 + "][0]"), "too much is left to do"),
    ("a long sum", RECURSION.format("        f(n - 1)" + " + n" * 300), "too much is left to do"),
    ("a circle where nothing gets smaller", """
fn g(n: int in 0..) -> int:
    1 + f(n)
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n)
""", "no proven limit"),
    ("a circle where only one of two ways gets smaller", """
fn g(n: int in 0.., m: int in 0..) -> int:
    if n == m:
        1 + f(n, m)
    else:
        1 + f(n - 1, m) if 0 < n else 0
fn f(n: int in 0.., m: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n, m)
""", "no proven limit"),
    ("a circle that makes it larger on the way", """
fn g(n: int in 0..) -> int:
    1 + f(n + 1)
fn f(n: int in 0..) -> int:
    if n < 2:
        0
    else:
        1 + g(n - 2)
""", "no proven limit"),
    ("a circle with a list as a result", RECORDS + """
fn g(n: int in 0..) -> Ints:
    [f(n), f(n)]
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n - 1)[0]
""", "its result can be a list"),
    ("a place that may be past the end", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    if i == 7:
        0
    else:
        1 + f(trees, i + 1)
""", "no proven limit"),
    ("a place that is past the end", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    if i < len(trees):
        0
    else:
        1 + f(trees, i + 1)
""", "no proven limit"),
    ("a place that may be at the end", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    1 + f(trees, i + 1) if i <= len(trees) else 0
""", "no proven limit"),
    ("a test of the next place that is one too weak", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    0 if i > len(trees) else 1 + f(trees, i + 1)
""", "no proven limit"),
    ("a test of the place before", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    1 + f(trees, i + 1) if i - 1 < len(trees) else 0
""", "no proven limit"),
    ("a test that only excludes more than the length", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    0 if len(trees) < i else 1 + f(trees, i + 1)
""", "no proven limit"),
    ("a place that moves by 0", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    1 + f(trees, i + 0) if i < len(trees) else 0
""", "no proven limit"),
    ("a test of another list", TREES + """
fn f(trees: Trees, more: Trees, i: int in 0..) -> int:
    1 + f(trees, trees, i + 1) if len(more) > i else 0
""", "no proven limit"),
    ("too many ways to choose", RING.format("".join(f"""
fn f{at}(x: T, i: int in 0.., j: int in 0..) -> int:
    f{at + 1}(x[0], i, j) if 0 < len(x) else 0
""" for at in range(12)) + """
fn f12(x: T, i: int in 0.., j: int in 0..) -> int:
    1 + f13(x, i, j)
fn f13(x: T, i: int in 0.., j: int in 0..) -> int:
    f12(x, i, j) if i == j else f(x, i, j)
"""), "too many ways"),
    ("a shorter list that starts again", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    if i < len(trees):
        1 + f(trees, i + 1)
    elif 0 < len(trees):
        1 + f(trees[1:], 0)
    else:
        0
""", "no proven limit"),
    ("a part, or the whole", TREES + """
fn f(tree: Pairs, down: bool) -> int:
    match tree:
        Num:
            tree.value
        Both:
            1 + f((tree.left if down else tree), down)
""", "no proven limit"),
    ("a list that stays the same", TREES + """
fn f(trees: Trees, i: int in 0..) -> int:
    if i < len(trees):
        1 + f(trees, 0)
    else:
        0
""", "no proven limit"),
]


def refusals(directory):
    for why, text, reason in REFUSED:
        if reason is None:  # the contract does not hold, so it does not get this far
            assert check_state(load(parse(text))), why
            continue
        state = load(parse(text))
        assert not check_state(state), (why, check_state(state)[0])
        names = [line[3:].partition("(")[0] for line in text.splitlines() if line.startswith("fn ")]
        try:
            built(state, names, directory, native_recursion)
        except native.Refused as error:
            assert reason in str(error), f"{why}: {error}"
        else:
            raise AssertionError(f"{why}: accepted")
    print(f"refused: {len(REFUSED)}")


DEEP = """
fn down(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + down(n - 1)

fn twice(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + down(n) + twice(n - 1)

fn above(n: int in 0..) -> int:
    down(n) + 1
"""


def depths(directory):
    """The hosted limit of 100,000 waiting calls: below it results agree, and above it native
    code does not start."""
    made, image = built(load(parse(DEEP)), ["down", "twice", "above"], directory, native_recursion)
    most = native_recursion.DEEPEST
    compare_calls(made, image, [("down", (most,)), ("down", (5000,)), ("twice", (60,)), ("above", (most - 1,))], {
        "above": lambda n: n * frame(0),
        "down": lambda n: n * frame(0), "twice": lambda n: n * frame(1) + n * frame(0)})
    for name, n in (("down", most + 1), ("down", 2**62), ("down", 2**63 - 1), ("twice", most // 2 + 1),
                    ("above", 2**62)):
        status = native.run(image, made, [lambda at, a=(name, (n,)): unsupported(at, *a)])
        assert not status[0], f"{name}({n}): {status[0]}"
    # An ordinary function knows its room, and the recursion that it calls refuses to start.
    status = native.run(image, made, [lambda at: unsupported(at, "above", (most + 1,), run=True)])
    assert not status[0], f"above({most + 1}): {status[0]}"
    print("depths passed")


LAYERS = 24
CIRCLE = 40
MISSING = """
fn g(n: int) -> int:
    n

fn lengths(n: int in 0.., t: Ints) -> int:
    if n == 0:
        len([...t, ...t])
    elif n == 7:
        len([...t, n, ...t])
    else:
        let rest = t[1:]
        rest[0] + g(n) + lengths(n - 1, t)
"""


def unusual(directory):
    """Programs that once were too slow to translate or gave code that LLVM refused."""
    text = "fn g0(a: int) -> int:\n    a + 1\n" + "".join(
        f"fn g{i}(a: int) -> int:\n    g{i - 1}(a) - g{i - 1}(a + 1)\n" for i in range(1, LAYERS + 1))
    text += RECURSION.format(f"        g{LAYERS}(n) + f(n - 1)")
    start = time.monotonic()
    made, image = built(load(parse(text)), ["f", *(f"g{i}" for i in range(LAYERS + 1))], directory / "layers",
                        native_recursion)
    compare_calls(made, image, [("f", (0,)), ("g5", (3,))], None)
    assert time.monotonic() - start < 60, "the time to translate grows with the number of ways to a function"
    made, image = built(load(parse(RECORDS + MISSING)), ["lengths"], directory / "missing", native_recursion)
    compare_calls(made, image, [("lengths", (0, (1, 2))), ("lengths", (7, (1, 2)))], None)
    # Each name stands for the one before it, in two ways.
    start = time.monotonic()
    names = "".join(f"        let x{i} = (x{i - 1} if n < {i} else x{i - 1})\n" for i in range(1, 41))
    made, image = built(load(parse(f"""fn f(n: int in 0.., m: int in 0..) -> int:
    if n == 0:
        m
    else:
        let x0 = (m if n < 3 else 1)
{names}        1 + f(n - 1, x40)
""")), ["f"], directory / "names", native_recursion)
    compare_calls(made, image, [("f", (5, 9))], {"f": lambda n, m: n * frame(0)})
    assert time.monotonic() - start < 60, "the time to translate grows with the number of ways to a value"
    # Many functions in one circle, with arguments that stay the same and say nothing about the depth.
    start = time.monotonic()
    made, image = built(load(parse("record T(items: T...)\n" + "".join(f"""
fn f{at}(x: T, env: T, a: int, i: int in 0..) -> int:
    1 + f{(at + 1) % CIRCLE}(x[0], env, a, i) if 0 < len(x) else len(env)
""" for at in range(CIRCLE)))), [f"f{at}" for at in range(CIRCLE)], directory / "circle", native_recursion)
    nested = ()
    for _ in range(100):
        nested = (nested,)
    compare_calls(made, image, [("f0", (nested, (), 1, 2)), ("f7", (nested, nested, 1, 2))],
                  dict.fromkeys(("f0", "f7"), lambda x, *_: height(x) * frame(0)))
    assert time.monotonic() - start < 120, "the time to translate grows with the ways to choose arguments"
    print("unusual programs passed")


def unsupported(image, name, args, run=False):
    """The size of a call is refused, or the call itself, which then must not write to its storage."""
    inputs = native.place(args)
    out, symbols = image.out.start, image.symbols[EntityID(name)]
    more = (0, 2**62, out + native.ERROR_BYTES, out) if run else (out + native.ERROR_BYTES + 16, out)
    status, _ = image.call(symbols[run], inputs[-1].start, *more)
    assert status == native.UNSUPPORTED, f"status {status}"


# -- random functions ----------------------------------------------------------

HELP = """
fn place(t: Ints, one: int, i: int in 0..) -> int:
    if i < len(t):
        i if t[i] == one else place(t, one, i + 1)
    else:
        0 - 1

fn tens(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        10 + tens(n - 1)
"""


def random_function(rng, own):
    """A function that calls itself in random places of random expressions."""
    left = [rng.randint(1, 3)]  # self calls that may still be written
    names = ["a", "b", "n"]

    def call():
        left[0] -= 1
        return f"{own}(n - {rng.choice((1, 1, 1, 2) if two else (1,))}, {whole(1)}, {whole(1)}, t)"

    def whole(depth):
        kind = rng.randrange(12 if depth else 3)
        if kind in (3, 4, 5) and left[0]:
            return call()
        if kind == 6:
            return f"({whole(depth - 1)} + {whole(depth - 1)})"
        if kind == 7:
            return f"({whole(depth - 1)} - {whole(depth - 1)})"
        if kind == 8:
            return f"({whole(depth - 1)} if {condition(depth - 1)} else {whole(depth - 1)})"
        if kind == 9:
            return rng.choice((f"t[{whole(depth - 1)}]", "t[n - 1]", "len(t)"))
        if kind == 10:
            return rng.choice((f"place(t, {whole(depth - 1)}, 0)", "tens(n)", f"[{whole(depth - 1)}, {whole(depth - 1)}][0]",
                               f"len([n, {whole(depth - 1)}])"))
        return str(rng.randint(-2, 3)) if kind == 0 else rng.choice(names)

    def condition(depth):
        return rng.choice((f"{whole(depth)} < {whole(depth)}", f"{whole(depth)} == {whole(depth)}"))

    def block(pad, depth):
        kind = rng.randrange(4) if depth else 0
        if kind == 1:
            name = f"x{rng.randrange(10**9)}"
            text = f"{pad}let {name} = {whole(2)}\n"
            names.append(name)
            text += block(pad, depth - 1)
            names.remove(name)
            return text
        if kind == 2:
            return (f"{pad}if {condition(1)}:\n{block(pad + '    ', depth - 1)}"
                    f"{pad}else:\n{block(pad + '    ', depth - 1)}")
        if kind == 3 and left[0]:  # often a call in tail position
            return f"{pad}{call()}\n"
        return f"{pad}{whole(3)}\n"

    two = rng.random() < .3
    guard = "    if n < 2:\n" if two else "    if n == 0:\n"
    end = rng.choice(("a", "b - a", "t[a]", "a + len(t)"))
    while True:
        left[0] = rng.randint(1, 3)
        body = block("        ", 3)
        if f"{own}(n" in body:
            return f"fn {own}(n: int in 0.., a: int, b: int, t: Ints) -> int:\n{guard}        {end}\n    else:\n{body}"


def random_circle(rng, at):
    """Up to four functions that walk a tree: some take a node, and some a list of nodes and a place.

    A call with the same node or place goes only to a later function, so each way ends.
    """
    kinds = ["node", *rng.choices(("node", "list"), k=rng.randint(0, 2)), "list"]
    names = [f"c{at}_{i}" for i in range(len(kinds))]
    nodes, lists = ([name for name, kind in zip(names, kinds) if kind == one] for one in ("node", "list"))

    def whole(calls, left, depth=2):
        kind = rng.randrange(10 if depth else 3)
        if kind < 2 or not depth:
            return "[4, 5, 6][a]" if rng.random() < .1 else rng.choice(("a", str(rng.randint(-2, 3)), "a + 1"))
        if kind < 7 and left[0]:
            left[0] -= 1
            return rng.choice(calls)().replace("?", whole(calls, left, depth - 1), 1)
        one, other = whole(calls, left, depth - 1), whole(calls, left, depth - 1)
        if kind % 2:
            return f"({one} if {whole(calls, left, 0)} < {whole(calls, left, 0)} else {other})"
        return f"({one} {rng.choice('+-')} {other})"

    def value(pad, calls):
        left = [2]
        if rng.random() < .3:
            return f"{pad}let b = {whole(calls, left)}\n{pad}{whole(calls, left)} - b"
        return pad + whole(calls, left)

    def later(name, group):
        return [one for one in group if names.index(one) > names.index(name)]

    text = ""
    for name, kind in zip(names, kinds):
        if kind == "node":
            same = [lambda one=one: f"{one}(tree, ?)" for one in later(name, nodes)]
            sides = [lambda one=one, side=side: f"{one}(tree.{side}, ?)" for one in nodes for side in ("left", "right")]
            inner = [lambda one=one: f"{one}(tree.children, {rng.choice('001')}, ?)" for one in lists]
            text += f"""fn {name}(tree: Tree, a: int) -> int:
    match tree:
        Leaf:
            tree.value - a
        Pair:
{value(" " * 12, sides + same)}
        Node:
{value(" " * 12, inner + same)}
"""
        else:
            items = [lambda one=one: f"{one}(trees[i], ?)" for one in nodes]
            steps = [lambda one=one: f"{one}(trees, i + {rng.choice('112')}, ?)" for one in lists]
            same = [lambda one=one: f"{one}(trees, i, ?)" for one in later(name, lists)]
            text += f"""fn {name}(trees: Trees, i: int in 0.., a: int) -> int:
    if i < len(trees):
{value(" " * 8, items + steps + same)}
    else:
        a + len(trees)
"""
    return text, dict(zip(names, kinds))


def circles(seed, programs, directory):
    """Random functions that call each other."""
    tally, found, texts = {}, {}, {}
    while len(found) < programs:
        at = len(texts)
        text, kinds = random_circle(random.Random(f"{seed} circle {at}"), at)
        texts[at] = text
        found.update(kinds)
    state = load(parse(TREES + "".join(texts.values())))
    assert not check_state(state), check_state(state)[0]
    made, image = built(state, [*found], directory, native_recursion)
    assert not image.problems, image.problems
    framed = 0
    for name, kind in found.items():
        if not waits(image, name):  # an ordinary function
            continue
        framed += 1
        rng, cases = random.Random(f"{seed} {name}"), []
        for most in (0, 1, 2, 3, 3, 4):
            cases.append((name, (tree(rng, most), rng.randint(-3, 3)) if kind == "node" else
                          (trees(rng, most), rng.randrange(4), rng.randint(-3, 3))))
        try:
            for outcome, count in compare_calls(made, image, cases, None).items():
                tally[outcome] = tally.get(outcome, 0) + count
        except BaseException:
            print(f"problem in {name} of seed {seed}:\n{texts[int(name[1:].partition('_')[0])]}", flush=True)
            raise
    print(f"random circles: {len(texts)} with {len(found)} functions, {framed} of them wait, {tally}", flush=True)
    assert 4 * framed > len(found) and tally.get("error"), "too little was tested"


def waits(image, name):
    """Whether the code of a function keeps frames. Otherwise it is an ordinary loop."""
    number = image.symbols[EntityID(name)][1].rpartition("_")[2]
    return "label %place0" in image.ir.partition(f"@run{number}(")[2].partition("\n}")[0]


def generated(seed, programs, directory):
    """Starting the hosted compiler takes most of the time, so a program has many functions."""
    tally, loops, waiting = {}, 0, 0
    for first in range(0, 10 * programs, 20):
        if waiting >= programs:
            break
        texts = {f"f{at}": random_function(random.Random(seed * 100_003 + at), f"f{at}")
                 for at in range(first, first + 20)}
        state = load(parse(RECORDS + HELP + "".join(texts.values())))
        made, image = built(state, [*texts, "place", "tens"], directory / str(first), native_recursion)
        assert not image.problems, image.problems
        for name, text in texts.items():
            if not waits(image, name):
                loops += 1
                continue
            waiting += 1
            rng = random.Random(f"{seed} {name}")
            cases = [(name, (n, rng.randint(-3, 5), rng.randint(-3, 5), numbers(rng, 7)))
                     for n in (0, 1, 2, 3, 3, 4, 4, 5) for _ in range(3)]
            try:
                for outcome, count in compare_calls(made, image, cases, None).items():
                    tally[outcome] = tally.get(outcome, 0) + count
            except BaseException:
                print(f"problem in {name} of seed {seed}:\n{text}", flush=True)
                raise
    print(f"random functions: {waiting}, {loops} loops left out, {tally}")
    assert waiting >= programs and min(tally.get("ok", 0), tally.get("error", 0)) > programs, "too little was tested"


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--programs", type=int, default=60)
    options = parser.parse_args()
    native.require_tools()
    print(f"seed {options.seed}", flush=True)
    rng, start = random.Random(options.seed), time.monotonic()
    with TemporaryDirectory() as directory:
        refusals(Path(directory))
        depths(Path(directory) / "depths")
        unusual(Path(directory))
        compare(rng, 30, Path(directory) / "functions")
        compare_walks(rng, 30, Path(directory) / "walks")
        compare_expressions(rng, 40, Path(directory) / "expressions")
        circles(options.seed, max(40, options.programs), Path(directory) / "circles")
        generated(options.seed, options.programs, Path(directory))
    print(f"native recursion passed in {time.monotonic() - start:.0f} s")


if __name__ == "__main__":
    sys.exit(main())
