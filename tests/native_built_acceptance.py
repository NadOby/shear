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
from shear.contracts import check_state
from shear.lang import load
from shear.syntax import parse
from tests import native_contracts_acceptance as contracts
from tests import native_functions_harness as native
from tests import native_programs_acceptance as programs
from tests.native_recursion_acceptance import (
    PROGRAMS, TREES, few, frame, height, links, nest, numbers, pairs, tree, trees, unsupported)
from tests.test_programs import formula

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
        compare(rng, 30, Path(directory) / "built")
        compare_programs(rng, 30, Path(directory))
        deep(Path(directory) / "deep")
        broken(rng, Path(directory) / "broken")
        generated(options.seed, options.programs, Path(directory) / "random")
    print(f"native results passed in {time.monotonic() - start:.0f} s")


if __name__ == "__main__":
    sys.exit(main())
