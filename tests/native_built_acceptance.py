"""GH-359: recursion in native code whose result is built from lists.

Each result is compared with the hosted machine. The room is predicted from the arguments: the
number of calls times the room of one. Replay from the repository root with the pinned LLVM tools:

    python3 -B -m tests.native_built_acceptance --seed 1
"""
import argparse
import functools
import random
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments import native_contracts, native_recursion
from shear import EntityID
from shear.claims import question
from shear.contracts import check_state
from shear.examples.compiler_source import first_compiler_state
from shear.hosted_bootstrap.seed import SOURCE_PATH, compiler_source_state
from shear.lang import load
from shear.syntax import parse
from tests import native_contracts_acceptance as contracts
from tests import native_functions_harness as native
from tests import native_programs_acceptance as programs
from tests import test_claims as listed
from tests import test_proofs as checked
from tests.native_compiler_acceptance import deepest, node_of
from tests.native_compiler_acceptance import seed_descriptors as nodes_of
from tests.native_recursion_acceptance import (
    PROGRAMS, TREES, few, frame, height, links, nest, numbers, pairs, tree, trees, unsupported)
from tests.test_programs import formula
from tests.test_together import nodes_of_all_kinds

EXAMPLES = Path(__file__).resolve().parents[1] / "shear" / "examples"
SORT = (EXAMPLES / "insertion_sort.sr").read_text(encoding="utf-8")
BUILT = TREES + """
record T(items: T...)
record Ints(items: int...)
fn up_to(n: int in 0..) -> Links:
    End() if n == 0 else Link(n, up_to(n - 1))

fn bigger(list: Links) -> Links:
    match list:
        End:
            list
        Link:
            Link(list.value + 1, bigger(list.rest))

# A loop: nothing waits, but each step keeps what it built.
fn reversed(list: Links, done: Links) -> Links:
    match list:
        End:
            done
        Link:
            reversed(list.rest, Link(list.value, done))

# Ordinary functions that give back what a recursion built.
fn backwards(list: Links) -> Links:
    reversed(list, End())
record T2(a: Links, b: Links)
fn both(list: Links, n: int in 0..) -> T2:
    T2(bigger(list), up_to(n))

fn first_of(list: Links) -> int:
    len(both(list, 3)[0]) + len(both(list, 4).b)

fn mirror(tree: Pairs) -> Pairs:
    match tree:
        Num:
            Num(tree.value * 2)
        Both:
            Both(mirror(tree.right), mirror(tree.left))

# A circle: one function for a node and a loop for its children.
fn raised(tree: Tree, by: int) -> Tree:
    match tree:
        Leaf:
            Leaf(tree.value + by)
        Pair:
            let left = raised(tree.left, by)
            Pair(left, raised(tree.right, by + 1))
        Node:
            Node(raised_from(tree.children, 0, by, []))
fn raised_from(trees: Trees, i: int in 0.., by: int, done: Trees) -> Trees:
    with { requires: len(done) <= i and i <= len(trees) }
    if i < len(trees):
        raised_from(trees, i + 1, by, [...done, raised(trees[i], by)])
    else:
        done

# The same with calls that wait, and with a shorter list instead of a place.
fn copied(tree: T) -> T:
    copied_from(tree, 0)
fn copied_from(tree: T, i: int in 0..) -> T:
    with {
        requires: i <= len(tree),
        guarantees: len(result) == len(tree) - i,
    }
    [copied(tree[i]), ...copied_from(tree, i + 1)] if i < len(tree) else []
fn sliced(tree: T) -> T:
    with { guarantees: len(result) == len(tree) }
    [sliced(tree[0]), ...sliced(tree[1:])] if 0 < len(tree) else []

# One call for each item and one for each end: exactly the number of cells.
fn spread(tree: T, i: int in 0..) -> T:
    [spread(tree[i], 0), spread(tree, i + 1)] if i < len(tree) else []

fn spread_both(a: T, b: T) -> T:
    spread([a, b], 0)

# Two functions see each part: one passes it on as it is.
fn passed(tree: Pairs) -> Pairs:
    Both(turned(tree), tree)
fn turned(tree: Pairs) -> Pairs:
    match tree:
        Num:
            tree
        Both:
            Both(passed(tree.right), passed(tree.left))

# An item that is no list costs a call of its own, and so does its place.
type Hole = none | Holes
record Holes(items: Hole...)
fn opened(tree: Hole) -> T:
    [] if tree == none else opened_from(tree, 0)
fn opened_from(tree: Holes, i: int in 0..) -> T:
    [opened(tree[i]), opened_from(tree, i + 1)] if i < len(tree) else []

# An argument that can also be something else than a list.
type Maybe = none | More
record More(left: Maybe, right: Maybe)
fn filled(tree: Maybe) -> T:
    [] if tree == none else filled_more(tree[0], tree[1])
fn filled_more(left: Maybe, right: Maybe) -> T:
    [filled_one(left), [], filled_one(right)]
fn filled_one(tree: Maybe) -> T:
    [] if tree == none else [[]]
fn paths(tree: Maybe) -> T:
    if tree == none:
        []
    else:
        [paths(tree[0]), paths(tree[1])]

# The items are no lists, so the result moves to the start and the rest is used again.
fn down(n: int in 0..) -> Ints:
    with { guarantees: len(result) == n }
    [] if n == 0 else [n, ...down(n - 1)]
fn downs(n: int in 0..) -> int:
    len(down(n)) + down(n + 1)[n]

# An error deep inside, after much was built.
fn checked(list: Links) -> Links:
    match list:
        End:
            list
        Link:
            Link([5, 7, 9][list.value], checked(list.rest))
"""


def area(count):
    return 8 + 16 * count


def nodes(value):
    return 1 + sum(map(nodes, value)) if type(value) is tuple else 0


def cells(value):
    return 1 + len(value) + sum(map(cells, value)) if type(value) is tuple else 0


def calls(count, values, room):
    """The room of ``count`` calls that keep so many values and write so many bytes. The last one does not wait."""
    return (count - 1) * (frame(values) + room) + room


ROOM = {
    "up_to": lambda n: calls(n + 1, 1, area(3)),
    "bigger": lambda list_: calls(height(list_) + 1, 1, area(3)),
    "reversed": lambda list_, done: (height(list_) + 1) * area(3),
    "mirror": lambda tree: calls(nodes(tree), 1, area(3)),
    "spread": lambda tree, i: calls(cells(tree), 2, area(2)),
    "spread_both": lambda a, b: area(2) + calls(cells((a, b)), 2, area(2)),
    "passed": lambda tree: calls(2 * nodes(tree), 1, area(3)),
    "opened": lambda tree: calls(2 * max(2 * cells(tree), 1), 2, area(2)),
    "checked": lambda list_: calls(height(list_) + 1, 1, 2 * area(3)),  # the list of numbers too
}
DRAWS = {
    "up_to": lambda rng: (few(rng, 60),),
    "bigger": lambda rng: (links(few(rng, 60)),),
    "reversed": lambda rng: (links(few(rng, 60)), links(few(rng, 4))),
    "backwards": lambda rng: (links(few(rng, 60)),),
    "both": lambda rng: (links(few(rng, 9)), few(rng, 9)),
    "first_of": lambda rng: (links(few(rng, 9)),),
    "mirror": lambda rng: (pairs(rng, 6),),
    "raised": lambda rng: (tree(rng, 5), rng.randint(-3, 3)),
    "raised_from": lambda rng: (lambda one: (one, len(one), 1, trees(rng, 1)[:len(one)]))(trees(rng, 4)),
    "copied": lambda rng: (nest(rng, 4),),
    "copied_from": lambda rng: (lambda one: (one, rng.randint(0, len(one))))(nest(rng, 4)),
    "spread": lambda rng: (nest(rng, 4), few(rng, 3)),
    "spread_both": lambda rng: (nest(rng, 3), nest(rng, 3)),
    "passed": lambda rng: (pairs(rng, 5),),
    "turned": lambda rng: (pairs(rng, 5),),
    "opened": lambda rng: (holes(rng, 4),),
    "opened_from": lambda rng: (holes(rng, 4) or (), few(rng, 3)),
    "sliced": lambda rng: (nest(rng, 4),),
    "paths": lambda rng: (maybe(rng, 5),),
    "filled": lambda rng: (maybe(rng, 3),),
    "down": lambda rng: (few(rng, 30),),
    "downs": lambda rng: (few(rng, 30),),
    "checked": lambda rng: (linked(rng.randrange(3 if rng.random() < .6 else 4) for _ in range(few(rng, 9))),),
}


def maybe(rng, most):
    return (maybe(rng, most - 1), maybe(rng, most - 1)) if most and rng.random() < .7 else None


def holes(rng, most):
    return tuple(holes(rng, most - 1) for _ in range(rng.randrange(4))) if most and rng.random() < .7 else None


def linked(values):
    found = ("end",)
    for value in values:
        found = "link", value, found
    return found


compare_calls = functools.partial(contracts.compare, entrance=native_recursion.entrance)


def names_of(text):
    return [line[3:].partition("(")[0] for line in text.splitlines() if line.startswith("fn ")]


def made_of(text, directory, names=None):
    state = load(parse(text))
    assert not check_state(state), check_state(state)[0]
    made, image = contracts.built(state, names or names_of(text), directory, native_recursion)
    assert not image.problems, image.problems
    assert deepest(image) <= native.STACK, deepest(image)  # of the real frames. The translator only estimates them
    return state, made, image


def compare(rng, count, directory):
    _, made, image = made_of(BUILT, directory)
    for name, draw in DRAWS.items():
        rooms = ROOM if name in ROOM else None
        print(f"{name}: {compare_calls(made, image, [(name, draw(rng)) for _ in range(count)], rooms)}", flush=True)


# (why, text, part of the reason)
REFUSED = [
    ("the same part twice", """
fn f(tree: Pairs) -> Pairs:
    match tree:
        Num:
            tree
        Both:
            Both(f(tree.left), f(tree.left))
""", "different parts"),
    ("a part, and what is in it", """
fn f(tree: Pairs) -> Pairs:
    match tree:
        Num:
            tree
        Both:
            let left = tree.left
            match left:
                Num:
                    tree
                Both:
                    Both(f(left), f(left.right))
""", "different parts"),
    ("two calls on a number", """
fn f(n: int in 0..) -> Links:
    End() if n < 2 else Link(len(f(n - 1)), f(n - 2))
""", "different parts"),
    ("the rest, and an item in it", """
fn f(trees: Trees, i: int in 0..) -> Tree:
    Pair(g(trees[i], i), f(trees, i + 1)) if i < len(trees) else Leaf(0)
fn g(tree: Tree, i: int in 0..) -> Tree:
    match tree:
        Node:
            Pair(f(tree.children, 0), f(tree.children, 1))
        else:
            tree
""", "different parts"),
    ("an item before the place", """
fn f(tree: T, i: int in 0..) -> T:
    [f(tree[0], 0), f(tree, i + 1)] if i < len(tree) else []
""", "different parts"),
    ("an item, and the rest from it", """
fn f(tree: T, i: int in 0..) -> T:
    [f(tree[i + 1], 0), f(tree, i + 1)] if i + 1 < len(tree) else []
""", "different parts"),
    ("the rest, and an item before it", """
fn f(tree: T, i: int in 0..) -> T:
    [f(tree, i + 1), f(tree[i + 1], 0), f(tree[i], 0)] if i + 1 < len(tree) else []
""", "different parts"),
    ("the item before the place", """
fn f(tree: T, i: int in 0..) -> T:
    [f(tree[i - 1], 1), f(tree[i], 1), f(tree, i + 1)] if 0 < i and i < len(tree) else []
""", "different parts"),
    ("the same part in a condition and after it", """
fn f(tree: T) -> T:
    if 0 < len(tree):
        [f(tree[0])] if len(f(tree[0])) < 5 else []
    else:
        []
""", "different parts"),
    ("a helper that adds items without a limit", """
fn copy(tree: T, i: int in 0.., done: tuple) -> tuple:
    copy(tree, i + 1, [...done, i]) if i < len(tree) else done
fn f(n: int in 0.., tree: T) -> tuple:
    [] if n == 0 else [copy(tree, 0, []), f(n - 1, tree)]
""", "no contract limits"),
    ("a helper that joins what was built", """
fn join(a: tuple, b: tuple) -> tuple:
    [...a, ...b]
fn f(n: int in 0.., tree: T) -> tuple:
    [] if n == 0 else join([n], f(n - 1, tree))
""", "not known before"),
    ("the rest from two places", """
fn f(tree: T, i: int in 0..) -> T:
    [f(tree, i + 1), f(tree, i + 2)] if i < len(tree) else []
""", "different parts"),
    ("one call in a let, and the same one after it", """
fn f(tree: Pairs) -> Pairs:
    match tree:
        Num:
            tree
        Both:
            let left = f(tree.left)
            Both(left, f(tree.left))
""", "different parts"),
    ("a room that grows when a number gets smaller", """
record Ints(items: int...)
fn down(n: int in 0..) -> Ints:
    with { guarantees: len(result) == n }
    [] if n == 0 else [n, ...down(n - 1)]
fn gap(b: int) -> Ints:
    down(3 - b) if b < 4 else []
fn gaps(list: Ints, i: int in 0..) -> tuple:
    [gap(list[i]), gaps(list, i + 1)] if i < len(list) else []
""", "not known before"),
    ("the start again at the end", """
fn f(tree: T, i: int in 0..) -> T:
    if i < len(tree):
        [g(tree[i]), f(tree, i + 1)]
    elif 1 < len(tree):
        [g(tree[0]), g(tree[1])]
    else:
        []
fn g(tree: T) -> T:
    f(tree, 0)
""", "different parts"),
    ("two places that can be the same", """
fn f(tree: T, i: int in 0.., j: int in 0..) -> T:
    [f(tree[i], 0, 0), f(tree[j], 0, 0)] if i < len(tree) and j < len(tree) else []
""", "different parts"),
    ("the whole twice through another function", """
fn f(tree: T) -> T:
    [g(tree), g(tree)]
fn g(tree: T) -> T:
    f(tree[0]) if 0 < len(tree) else []
""", "different parts"),
    ("nothing gets smaller in a loop", """
fn f(n: int in 0.., done: Links) -> Links:
    done if n == 0 else f(n, Link(n, done))
""", "limit"),
    ("a list without a limit is copied", """
fn f(n: int in 0..) -> T:
    [] if n == 0 else [[], ...f(n - 1)]
""", "no contract limits the length"),
    ("a walk over a built result", """
fn f(tree: Pairs) -> Pairs:
    match tree:
        Num:
            tree
        Both:
            Both(f(tree.right), f(tree.left))
fn twice(tree: Pairs) -> Pairs:
    f(f(tree))
""", "not known before"),
]


# Functions whose room is easy to get wrong, each with arguments that would show it.
ROOMS = TREES + """
record T(items: T...)
record Ints(items: int...)
fn row(m: int in 0.., v: int) -> Ints:
    with { guarantees: len(result) == m }
    [] if m == 0 else [v, ...row(m - 1, v)]

# A number that starts again at a literal: in a circle, and in one function.
fn starts_a(t: T, n: int in 0..) -> tuple:
    [starts_b(t[0], 50)] if 0 < len(t) else row(n, 1)
fn starts_b(t: T, k: int in 0..) -> tuple:
    [row(k, 2), starts_a(t[0], 50)] if 0 < len(t) else row(k, 1)
fn starts_c(t: T, m: int in 0..) -> tuple:
    [starts_c(t[0], 30), row(m, 1)] if 0 < len(t) else row(m, 2)

# A list that was an item before.
fn item_a(t: T, u: T) -> tuple:
    [item_b(t[1:], t[0]), row(len(u), 1)] if 0 < len(t) else row(len(u), 1)
fn item_b(t: T, u: T) -> tuple:
    [item_a(t[1:], t[0]), row(len(u), 1)] if 0 < len(t) else row(len(u), 1)
fn lengths(t: T) -> tuple:
    [row(len(t[0]), 1), lengths(t[1:])] if 0 < len(t) else []

# The number of lists in a list that was joined.
fn first_two(t: T) -> tuple:
    [first_two(t[0]), first_two(t[1])] if 1 < len(t) else [[], []]
fn joined(a: T, b: T) -> tuple:
    first_two([...a, ...b])

# A limit for the length says nothing about the parts.
fn same(t: T) -> T:
    with { guarantees: len(result) == len(t) }
    [same(t[0]), ...same(t[1:])] if 0 < len(t) else []
fn three(t: T) -> T:
    [same(t), same(t), same(t)]

# Helpers whose result has no limit in a contract, but one that follows from the arguments.
fn tail(t: T, k: int) -> tuple:
    t[k:]
fn with_place(t: T, k: int) -> tuple:
    [tail(t, k), k]
fn join(a: tuple, b: tuple) -> tuple:
    [...a, ...b]
fn tails(n: int in 0.., t: T) -> tuple:
    [] if n == 0 else [tail(t, 0), with_place(t, 0), join(t, t), tails(n - 1, t)]
fn above(n: int in 0.., t: T) -> tuple:
    [tail(t, 0), tails(n, t)]
fn counted(n: int in 0.., t: T) -> int:
    0 if n == 0 else len(tail(t, 0)) + counted(n - 1, t)
fn filled_up(t: T, n: int in 0.., done: Ints) -> Ints:
    with { requires: len(done) <= 5, guarantees: len(result) <= 5 }
    filled_up(t, n - 1, [...done, len(tail(t, 0)) + len(done)]) if len(done) < 5 and 0 < n else done
"""

# One function of a circle needs more than the other: in what it keeps, and in what it uses for a short time.
# Several pairs, because the translator has its own order, and the large one must come first and last.
PAIRS = range(4)
ROOMS += "".join(f"""
fn keeps_a{at}(n: int in 0..) -> tuple:
    [[n, 1, 2, 3, 4, 5, 6, 7, 8, 9], [n, n, n, n, n], keeps_b{at}(n - 1)] if 0 < n else []
fn keeps_b{at}(n: int in 0..) -> tuple:
    [keeps_a{at}(n - 1)] if 0 < n else []
fn uses_a{at}(n: int in 0..) -> tuple:
    [len(row(90, 1)), uses_b{at}(n - 1)] if 0 < n else []
fn uses_b{at}(n: int in 0..) -> tuple:
    [uses_a{at}(n - 1)] if 0 < n else []
""" for at in PAIRS)


# The number can be far larger than the list, which is the better limit for the part that is taken.
ROOMS += """
fn cut(t: T, m: int in 0..) -> int:
    (len(t[0:m]) if m <= len(t) else 0) + cut(t[1:], 50) if 0 < len(t) else 0
"""
MANY = 30  # numbers, each limited by the next one: the time to translate must not double with each


def many(directory):
    names = [f"p{at}" for at in range(MANY)]
    text = f"""
fn f(t: T, {", ".join(f"{name}: int in 0.." for name in names)}) -> tuple:
    with {{ requires: {" and ".join(f"{a} <= {b}" for a, b in zip(names, names[1:]))} }}
    [row(p0, 1), f(t[1:], {", ".join(f"{name} + 1" for name in names)})] if 0 < len(t) else []
"""
    start = time.process_time()
    try:
        made_of(ROOMS + text, directory)
    except native.Refused as error:
        assert "not known before" in str(error), error
    else:
        raise AssertionError("a number that grows has no limit")
    assert time.process_time() - start < 60, "the time to translate doubles with each number"


def full(depth, width):
    return tuple(full(depth - 1, width) for _ in range(width)) if depth else ()


def line(depth):
    return (line(depth - 1),) if depth else ()


def rooms(directory):
    wide, lists = full(1, 40), [full(depth, width) for depth in range(4) for width in range(4)]
    cases = [(name, (line(depth), n)) for name in ("starts_a", "starts_b", "starts_c") for depth in range(5) for n in (0, 1)]
    cases += [(name, (t, u)) for name in ("item_a", "item_b") for t in ((), (wide,), ((), wide, wide), (wide,) * 3)
              for u in ((), ((),))]
    cases += [("lengths", (t,)) for t in ((), (wide,), (wide,) * 3, ((), full(1, 9)))]
    cases += [("joined", (a, b)) for a in ((), ((),), (full(3, 2),)) for b in ((), (full(3, 2),), (full(3, 2),) * 2)]
    cases += [(f"{name}{at}", (n,)) for name in ("keeps_a", "keeps_b", "uses_a", "uses_b") for at in PAIRS
              for n in range(4)]
    cases += [(name, (t,)) for name in ("same", "three") for t in lists]
    cases += [(name, (n, t)) for name in ("tails", "above", "counted") for n in (0, 1, 3) for t in lists[::3]]
    cases += [("filled_up", (t, n, done)) for t in lists[::5] for n in (0, 2, 9) for done in ((), (1, 2, 3))]
    cases += [("cut", (t, m)) for t in lists for m in (0, 2, 2**40, 2**62)]
    many(directory / "many")
    _, made, image = made_of(ROOMS, directory)
    print(f"rooms: {compare_calls(made, image, cases, None)}", flush=True)


def refusals(directory):
    for why, text, reason in REFUSED:
        try:
            made_of(TREES + "record T(items: T...)\n" + text, directory)
        except native.Refused as error:
            assert reason in str(error), f"{why}: {error}"
        else:
            raise AssertionError(f"{why}: accepted")
    print(f"refused: {len(REFUSED)}", flush=True)


def formulas(rng, count):
    """What is said about a formula holds for the values of its arguments."""
    atoms = [(kind, i) for kind in ("param", "len", *native_contracts.MEASURES) for i in range(2)]
    sure = limited = 0
    for _ in range(count):
        values = {one: rng.randint(-4 if one[0] == "param" else 0, 4) for one in atoms}

        def value(one):
            return one[0] + sum(factor * (values[part] if part in values else (
                (lambda a, b: a * b) if part[0] == "mul" else max)(*map(value, part[1:]))) for part, factor in one[1])

        def made(most):
            if not most or rng.random() < .3:
                return rng.choice((native_contracts.number(rng.randint(-3, 3)), native_contracts.atom(*rng.choice(atoms))))
            a, b = made(most - 1), made(most - 1)
            return rng.choice((native_contracts.add, native_contracts.sub, native_contracts.mul, native_contracts.greater))(a, b)

        one = made(4)
        if native_contracts.positive(one):
            sure += 1
            assert value(one) >= 0, f"{one} with {values}"
        known = {part: (rng.random() < .8, rng.random() < .5, rng.randrange(3)) for part in atoms}

        def leaf(part, most):
            some, exact, more = known[part]
            if not some or not (exact or most):
                return None
            return native_contracts.number(values[part] + (0 if exact else more))

        limit = native_contracts.swap(one, leaf, True, lambda part: part[0] != "param")
        if limit is not None:
            limited += 1
            assert value(limit) >= value(one), f"{one} with {values}: limit {limit}"
    assert min(sure, limited) > count // 20, (sure, limited)
    print(f"formulas: {count}, never below 0: {sure}, with a limit: {limited}", flush=True)


def compare_programs(rng, count, directory):
    """Ordinary programs that build lists and trees."""
    draws = {
        "sorted_tree": {
            "tree_of": lambda: (numbers(rng, 12), rng.randrange(9)),
            "insert": lambda: (sorted_tree(rng), rng.randint(-9, 9), rng.randrange(9)),
            "insert_all": lambda: (sorted_tree(rng), numbers(rng, 9), rng.randrange(4), rng.randrange(9)),
            "contains": lambda: (sorted_tree(rng), rng.randint(-9, 9)),
            "sum_between": lambda: (sorted_tree(rng), rng.randint(-9, 9), rng.randint(-9, 9)),
            "joined": lambda: (rng.choice(("full", sorted_tree(rng))), 1, rng.choice(("full", sorted_tree(rng)))),
        },
        "derivative": {
            "derivative": lambda: (formula(rng, 5),),
            "value_at": lambda: (formula(rng, 5), rng.randint(-3, 3)),
            "plus": lambda: (formula(rng, 1), formula(rng, 1)),
            "times": lambda: (formula(rng, 1), formula(rng, 1)),
            "power": lambda: (formula(rng, 1), rng.randrange(4)),
            "raised": lambda: (rng.randint(-3, 3), rng.randrange(9), 1),
        },
        "insertion_sort": {
            "insert": lambda: (rng.randint(-9, 9), tuple(sorted(numbers(rng, 20)))),
            "insertion_sort": lambda: (numbers(rng, 20),),
        },
    }
    def encoding():
        items = (1, *numbers(rng, 3))
        i = rng.randint(1, len(items))
        return items, i, 7, rng.randint(1, 5), tuple((at, 1) for at in range(rng.randrange(i)))

    draws["rle"] = {"encode": lambda: (numbers(rng, 20),), "encode_from": encoding}
    # A short list of runs can stand for any number of items, so nothing limits the result.
    too_long = dict.fromkeys(("decode_from", "decode_run", "decode", "roundtrip"), "number of calls")
    refused = {"rle": too_long | programs.RAISES}
    for program, functions in draws.items():
        text = SORT if program == "insertion_sort" else (PROGRAMS / f"{program}.sr").read_text(encoding="utf-8")
        others = programs.EXPECTED[program][0] if program in refused else {}  # tested there
        assert set(names_of(text)) == {*functions, *others, *refused.get(program, ())}, f"{program}: a function without a test"
        for name, reason in refused.get(program, {}).items():
            try:
                made_of(text, directory / name, programs.needed(load(parse(text)), name))
            except native.Refused as error:
                assert reason in str(error), f"{name}: {error}"
            else:
                raise AssertionError(f"{name}: accepted")
        _, made, image = made_of(text, directory / program, [*functions])
        cases = [(name, draw()) for name, draw in functions.items() for _ in range(count)]
        print(f"{program}: {compare_calls(made, image, cases, None)}", flush=True)


def sorted_tree(rng):
    def add(tree, value):
        if tree[0] == "empty":
            return "branch", tree, value, tree
        _, left, held, right = tree
        return ("branch", add(left, value), held, right) if value < held else ("branch", left, held, add(right, value))

    return functools.reduce(add, numbers(rng, 12), ("empty",))


def deep(directory):
    """Long lists and many steps, and arguments that the hosted machine would refuse too."""
    _, made, image = made_of(BUILT, directory)
    compare_calls(made, image, [("bigger", (links(3000),)), ("reversed", (links(3000), ("end",))),
                                ("up_to", (3000,)), ("down", (300,))], {
        "bigger": lambda _: calls(3002, 1, area(3)), "reversed": lambda *_: 3002 * area(3),
        "up_to": lambda n: calls(n + 1, 1, area(3)), "down": lambda n: None})
    wide = nest(random.Random(1), 2)
    for _ in range(12):  # the same part many times: few tuples in memory, and many for a walk
        wide = (wide, wide)
    compare_calls(made, image, [("copied", (wide,)), ("sliced", (wide,))], None)
    for _ in range(80):
        wide = (wide, wide)
    status = native.run(image, made, [lambda at: unsupported(at, "copied", native_recursion.entrance((wide,)))])
    assert not status[0], status[0]
    most = native_recursion.DEEPEST
    for name, args in (("up_to", (most + 1,)), ("up_to", (2**62,)), ("down", (2**62,))):
        status = native.run(image, made, [lambda at, a=(name, native_recursion.entrance(args)): unsupported(at, *a)])
        assert not status[0], f"{name}: {status[0]}"
    print("deep results passed", flush=True)


def broken(rng, directory):
    """Arguments that break a contract: the entrance refuses them, and native code that is called
    anyway stays inside its storage."""
    state, made, image = made_of(BUILT, directory)
    cases = [("up_to", (-rng.randint(1, 5),)) for _ in range(5)]
    cases += [("raised_from", (trees(rng, 3), rng.randint(5, 9), 0, ())) for _ in range(5)]
    cases += [("raised_from", (trees(rng, 2), 0, 0, (("leaf", 1),) * rng.randint(1, 9))) for _ in range(9)]
    cases += [("copied_from", (nest(rng, 3), rng.randint(4, 9))) for _ in range(5)]
    cases += [("mirror", (5,)), ("bigger", ((1, 2, 3),)), ("bigger", (("link", 1),)), ("copied", ((1, 2),)),
              ("raised", (("node", 5), 1)), ("paths", ((1, 2),)), ("sliced", ((3, (4,)),))]
    for name, args in cases:
        refusal = native_recursion.refused(state, EntityID(name), args)
        assert native.exact(refusal) == made.hosted(name, args)[0][1], f"{name}{args}"
    print(f"broken contracts: {compare_calls(made, image, cases, outside=True)}", flush=True)


# -- random functions ----------------------------------------------------------

def random_builders(rng, at):
    """Up to four functions that build a tree from a tree. Each step works on different parts."""
    kinds = ["node", *rng.choices(("node", "loop", "wait"), k=rng.randint(0, 2)), rng.choice(("loop", "wait"))]
    names = [f"b{at}_{i}" for i in range(len(kinds))]
    nodes = [name for name, kind in zip(names, kinds) if kind == "node"]
    lists = [(name, kind) for name, kind in zip(names, kinds) if kind != "node"]

    def number():
        return "[4, 5, 6][a]" if rng.random() < .05 else rng.choice(("a", "a + 1", "1 - a", "0"))

    def joined(parts):
        """A tree from these parts, in random shapes."""
        if len(parts) == 1:
            one, = parts
            return rng.choice((one, f"Pair({one}, Leaf({number()}))", f"Node([{one}, tree])"))
        a, b = parts if rng.random() < .5 else parts[::-1]
        return rng.choice((f"Pair({a}, {b})", f"Node([{a}, {b}, Leaf({number()})])", f"Node([Pair({b}, {a})])"))

    def chosen(make):
        """Two branches may use the same part, because only one of them runs."""
        return make() if rng.random() < .6 else f"({make()} if {number()} < {number()} else {make()})"

    def call_list(trees, place):
        name, kind = rng.choice(lists)
        return f"{name}({trees}, {place}, {number()}{', []' if kind == 'loop' else ''})"

    def sides():
        parts = [f"{rng.choice(nodes)}(tree.{side}, {number()})" for side in ("left", "right")]
        kind = rng.randrange(6)
        return joined(parts[kind % 2:][:1] if kind < 2 else parts)

    text = ""
    for name, kind in zip(names, kinds):
        later = [one for one in nodes if names.index(one) > names.index(name)]
        if kind == "node":
            whole = chosen(sides)
            if later and rng.random() < .5:
                whole = f"({rng.choice(later)}(tree, a) if {number()} < {number()} else {whole})"
            leaf = rng.choice(("tree", "Leaf(tree.value + a)", "Pair(tree, tree)"))
            children = chosen(lambda: f"Node({call_list('tree.children', 0)})")
            text += f"""fn {name}(tree: Tree, a: int) -> Tree:
    match tree:
        Leaf:
            {leaf}
        Pair:
            {whole}
        Node:
            {children}
"""
        elif kind == "loop":
            text += f"""fn {name}(trees: Trees, i: int in 0.., a: int, done: Trees) -> Trees:
    with {{ requires: len(done) <= i and i <= len(trees) }}
    if i < len(trees):
        {name}(trees, i + 1, {number()}, [...done, {rng.choice(nodes)}(trees[i], {number()})])
    else:
        done
"""
        else:
            text += f"""fn {name}(trees: Trees, i: int in 0.., a: int) -> Trees:
    with {{
        requires: i <= len(trees),
        guarantees: len(result) == len(trees) - i,
    }}
    [{rng.choice(nodes)}(trees[i], {number()}), ...{name}(trees, i + 1, {number()})] if i < len(trees) else []
"""
    return text, dict(zip(names, kinds))


def generated(seed, programs, directory):
    tally, found, texts = {}, {}, {}
    while len(found) < programs:
        at = len(texts)
        texts[at], kinds = random_builders(random.Random(f"{seed} builder {at}"), at)
        found.update(kinds)
    _, made, image = made_of(TREES + "".join(texts.values()), directory)
    for name, kind in found.items():
        rng, cases = random.Random(f"{seed} {name}"), []
        for most in (0, 1, 2, 3, 3, 4):
            one = tree(rng, most) if kind == "node" else trees(rng, most)
            a = rng.randint(-2, 3)
            cases.append((name, (one, a) if kind == "node" else (one, 0, a, ()) if kind == "loop" else
                          (one, rng.randint(0, len(one)), a)))
        try:
            for outcome, count in compare_calls(made, image, cases, None).items():
                tally[outcome] = tally.get(outcome, 0) + count
        except BaseException:
            print(f"problem in {name} of seed {seed}:\n{texts[int(name[1:].partition('_')[0])]}", flush=True)
            raise
    print(f"random builders: {len(texts)} with {len(found)} functions, {tally}", flush=True)
    assert tally["ok"] > 3 * programs and tally.get("error"), "too little was tested"


def proofs(seed, questions, directory):
    """shear/proof.sr as native code, with proofs that hold and damaged ones."""
    text = (EXAMPLES.parent / "proof.sr").read_text(encoding="utf-8")
    state, made, image = made_of(text, directory)
    rng, cases, outside = random.Random(seed), [], []
    for rows, apart, proof in checked.proofs(seed, questions):
        size = checked.width(rows, apart)
        cases.append(("confirmed", (rows, apart, proof, size, checked.MOST)))
        for _ in range(4):
            bad = checked.changed(proof, rng.choice(checked.numbers(proof)), rng.choice(checked.OTHER))
            args = rows, apart, bad, size, rng.choice((len(rows), checked.MOST))
            refusal = native_recursion.refused(state, EntityID("confirmed"), args)
            (outside if refusal else cases).append(("confirmed", args))
    assert outside and len(cases) > questions // 2, "too little was tested"
    print(f"proofs: {compare_calls(made, image, cases, None)}, "
          f"not accepted at the entrance: {compare_calls(made, image, outside, outside=True)}", flush=True)
    # A sum of more than 64 bits is refused, so it never counts as confirmed.
    large = ((2**62, 1), (2**62, -1)), (), ((), ("sum", ((0, 1), (1, 1)))), 2, 9
    assert made.hosted("confirmed", large)[0][0] == "ok"
    found = native.run(image, made, [lambda at: contracts.examine(
        at, "confirmed", large, ("unsupported",), None, entrance=native_recursion.entrance)])
    assert not any(found), found


def claims(seed, programs, directory):
    """shear/claims.sr as native code lists the claims of every program here, of each kind of code and of random ones."""
    _, made, image = made_of((EXAMPLES.parent / "claims.sr").read_text(encoding="utf-8"), directory)
    states = [state for _, state in (*listed.programs(), *listed.each_kind())] + [*listed.random_programs(seed, programs)]
    cases = [("claims", question(state, entity)) for state in states for entity in listed.functions_of(state)]
    tally = compare_calls(made, image, cases, None)
    assert tally == {"ok": len(cases)}, tally
    print(f"the claims: {tally}", flush=True)


def compiler(directory):
    """shear/compiler.sr as native code compiles each node of itself, of the first compiler and of every kind (GH-395)."""
    text = SOURCE_PATH.read_text(encoding="utf-8")
    # The host's nodes need neither of these two: one asks for the kind of a value, the other reads code.
    names = [name for name in names_of(text) if name not in ("lower", "self_lower")]
    state, made, image = made_of(text, directory, names)
    rows = [row for one in (compiler_source_state(), first_compiler_state()) for row in nodes_of(one)]
    # The values are less deep than in the other test: the harness walks them by recursion.
    rows += [node_of(state, entity) for state, entity, _ in nodes_of_all_kinds(20)]
    hosted = [made.hosted("compile_node", (value,))[0] for _, value, _ in rows]
    wrong = [(node, one) for (node, _, chunk), one in zip(rows, hosted) if one != ("ok", native.exact(chunk))]
    # One node has a function where a name belongs. The harness cannot give a function to native code.
    assert [one for _, one in wrong] == [("unsupported",)], wrong[:3]
    rows = [row for row, one in zip(rows, hosted) if one[0] == "ok"]
    tally = compare_calls(made, image, [("compile_node", (value,)) for _, value, _ in rows], None)
    assert tally == {"ok": len(rows)} and len(rows) > 6000, tally
    print(f"the compiler: {tally}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--programs", type=int, default=60)
    options = parser.parse_args()
    native.require_tools()
    print(f"seed {options.seed}", flush=True)
    rng, start = random.Random(options.seed), time.monotonic()
    with TemporaryDirectory() as directory:
        formulas(rng, 20000)
        refusals(Path(directory))
        rooms(Path(directory) / "rooms")
        compare(rng, 30, Path(directory) / "built")
        compare_programs(rng, 30, Path(directory))
        deep(Path(directory) / "deep")
        broken(rng, Path(directory) / "broken")
        generated(options.seed, options.programs, Path(directory) / "random")
        proofs(options.seed, 200, Path(directory) / "proofs")
        claims(options.seed, 50, Path(directory) / "claims")
        compiler(Path(directory) / "compiler")
    print(f"native results passed in {time.monotonic() - start:.0f} s")


if __name__ == "__main__":
    sys.exit(main())
