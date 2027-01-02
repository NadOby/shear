"""GH-329: native code with room from proven contracts gives the hosted results.

    python3 -B -m tests.native_contracts_acceptance [--seed N] [--programs N]

Compares programs/graph.sr, programs/components.sr, the functions below and random ones with the hosted machine.
The room of each call is predicted here from the arguments, without the translator. Each
call runs in exactly that room, which ends at a protected page, and once with room to
spare. Needs the LLVM tools that tests/native_functions_harness.py names;
tests/native_checks.py runs this.
"""
import argparse
import math
import random
import struct
import sys
import time
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from experiments import native_contracts, native_programs
from shear import EntityID, contracts, runtime
from shear.contracts import check_state
from shear.lang import load
from shear.syntax import parse
from tests import native_functions_harness as native
from tests.native_compiler_acceptance import deepest
from tests.test_programs import program

LISTS = """
record Ints(items: int...)

fn has(nodes: Ints, node: int, i: int in 0..) -> bool:
    if i < len(nodes):
        true if nodes[i] == node else has(nodes, node, i + 1)
    else:
        false

# The limit is the length of the input, through the number that counts up.
fn unique(items: Ints, i: int in 0.., done: Ints) -> Ints:
    with {
        requires: len(done) <= i and i <= len(items),
        guarantees: len(result) <= len(items),
    }
    if i < len(items):
        if has(done, items[i], 0):
            unique(items, i + 1, done)
        else:
            unique(items, i + 1, [...done, items[i]])
    else:
        done

# A number needs no room in the caller.
fn how_many(items: Ints) -> int:
    len(unique(items, 0, []))

# New items go in front, so each step writes the whole list again.
fn in_front(items: Ints, i: int in 0.., done: Ints) -> Ints:
    with {
        requires: len(done) <= i and i <= len(items),
        guarantees: len(result) <= len(items),
    }
    if i < len(items):
        if 0 < len(done) and done[0] == items[i]:
            in_front(items, i + 1, done)
        else:
            in_front(items, i + 1, [items[i], ...done])
    else:
        done

# The list is added to itself.
fn double(done: Ints, limit: int in 0..) -> Ints:
    with {
        requires: len(done) <= limit,
        guarantees: len(result) <= limit,
    }
    if 0 < len(done) and len(done) + len(done) <= limit and done[0] < 50:
        double([...done, ...done], limit)
    else:
        done

# Two limited lists are alive at once, and the result is a third one.
fn both(a: Ints, b: Ints) -> Ints:
    with { guarantees: len(result) <= len(a) + len(b) }
    let x = unique(a, 0, [])
    let y = in_front(b, 0, [])
    [...x, ...y]

# The result is built in the last step, from the list that the loop passed on.
fn closed(items: Ints, i: int in 0.., done: Ints) -> Ints | none:
    with {
        requires: len(done) <= i and i <= len(items),
        guarantees: true if result == none else len(result) <= len(items) + 2,
    }
    if i < len(items):
        if items[i] == 7:
            none
        elif has(done, items[i], 0):
            closed(items, i + 1, [items[i]])
        else:
            closed(items, i + 1, [...done, items[i]])
    else:
        [len(done), ...done, i]
"""
# The list of a step is counted once, where it is kept, if it only gets longer.
# A call needs the room of its function, and then only that of its result.


def area(length):
    return 8 + 16 * max(0, length)


def root(parents, node):
    while node < len(parents) and parents[node] < node:
        node = parents[node]
    return node


ROOM = {
    # graph.sr. add_new keeps one list. reach_from keeps one and calls add_new.
    "contains": lambda *_: 0,
    "add_new": lambda _found, _more, _i, limit: area(limit),
    "reach_from": lambda *args: 2 * area(args[-1]),
    "reachable": lambda _graph, _start, _steps, limit: area(1) + 2 * area(limit),
    "has": lambda *_: 0,
    "unique": lambda items, _i, _done: area(len(items)),
    "how_many": lambda items: area(0) + area(len(items)),
    "in_front": lambda items, _i, _done: area(len(items)) + area(len(items) + 1),
    "double": lambda _done, limit: area(limit),
    "both": lambda a, b: 2 * area(0) + area(len(a)) + area(len(b)) + max(
        area(len(b) + 1), area(len(a) + len(b))),
    "closed": lambda items, _i, _done: area(len(items)) + area(len(items) + 2),
    # components.sr. A table with a new value is a second one until the step ends.
    "root": lambda *_: 0,
    "put": lambda table, _place, _value: area(len(table)),
    "join": lambda parents, a, b: 0 if root(parents, a) == root(parents, b) else area(len(parents)),
    "join_edges": lambda graph, *_: 2 * area(len(graph)),
    "count_up": lambda n, _done: area(n),
    "roots": lambda parents, _done: area(len(parents)),
    "components": lambda graph: 2 * area(0) + 3 * area(len(graph)),
    "count_roots": lambda *_: 0,
    "count_components": lambda graph: 2 * area(0) + 3 * area(len(graph)),
}


def numbers(rng, most=12, high=6):
    return tuple(rng.randint(0, high) for _ in range(rng.randrange(most)))


def start(rng):
    """A list, a place in it and a list that is not longer."""
    items = numbers(rng, high=8)
    i = rng.randint(0, len(items))
    return items, i, tuple(rng.randint(0, 9) for _ in range(rng.randint(0, i)))


def graph(rng):
    return tuple(numbers(rng, 5, 9) for _ in range(rng.randrange(9)))


def table(rng, least=0):
    """Parents, and now and then other numbers."""
    return tuple(rng.randint(0, i if rng.random() < 0.9 else 20) for i in range(rng.randrange(least, 12)))


def add_new(rng):
    found = tuple(dict.fromkeys(numbers(rng)))
    return found, numbers(rng, 9, 12), rng.randint(0, 3), len(found) + rng.randrange(6)


def reach_from(rng):
    found = tuple(dict.fromkeys(numbers(rng, high=9)))
    end = rng.randint(0, len(found))
    return graph(rng), found, rng.randint(0, end), end, rng.randrange(5), len(found) + rng.randrange(9)


DRAWS = {
    "contains": lambda rng: (numbers(rng), rng.randint(0, 9), rng.randint(0, 3)),
    "add_new": add_new,
    "reach_from": reach_from,
    "reachable": lambda rng: (graph(rng), rng.randrange(10), rng.randrange(6), rng.randint(1, 12)),
    "has": lambda rng: (numbers(rng), rng.randint(0, 9), rng.randint(0, 3)),
    "unique": start,
    "how_many": lambda rng: (numbers(rng),),
    "in_front": start,
    "double": lambda rng: (done := tuple(rng.randint(40, 50) for _ in range(rng.randrange(5))),
                           len(done) + rng.randrange(70)),
    "both": lambda rng: (numbers(rng), numbers(rng)),
    "closed": start,
    "root": lambda rng: (table(rng), rng.randrange(12)),
    "put": lambda rng: (held := table(rng, 1), rng.randrange(len(held)), rng.randrange(20)),
    "join": lambda rng: (held := table(rng, 1), rng.randrange(len(held)), rng.randrange(len(held))),
    "join_edges": lambda rng: (held := graph(rng), tuple(rng.randint(0, i) for i in range(len(held))),
                               rng.randrange(9), rng.randrange(4)),
    "count_up": lambda rng: (len(done := numbers(rng)) + rng.randrange(9), done),
    "roots": lambda rng: (held := table(rng), numbers(rng, len(held) + 1, 9)),
    "components": lambda rng: (graph(rng),),
    "count_roots": lambda rng: (held := table(rng), rng.randint(0, len(held)), rng.randrange(5)),
    "count_components": lambda rng: (graph(rng),),
}

FIRST = LISTS[:LISTS.index("# A number needs")] + """
fn take(a: Ints, i: int in 0.., done: Ints, cap: int in 0..) -> Ints:
    with { requires: len(done) <= cap, guarantees: len(result) <= cap }
    if i < len(a) and len(done) < cap:
        if has(done, a[i], 0):
            take(a, i + 1, done, cap)
        else:
            take(a, i + 1, [...done, a[i]], cap)
    else:
        done
"""
SEVEN = (1, 2, 3, 4, 5, 2, 1)
TOO_LARGE = object()  # the last argument of a call that is unsupported
# (what it shows, text after FIRST, calls of main or the reason of a refusal)
CASES = [
    ("a table with one new value in each step", """
fn main(a: Ints, i: int in 0..) -> Ints:
    with { guarantees: len(result) == len(a) }
    if i < len(a):
        main([...a[:i], a[i] * i, ...a[i + 1:]], i + 1)
    else:
        a
""", "no contract limits"),
    ("a part is as long as its ends say", """
fn main(a: Ints, i: int in 0.., done: Ints) -> Ints:
    with {
        requires: len(done) <= len(a),
        guarantees: len(result) <= len(a),
    }
    if i < len(a):
        main(a, i + 1, [...a[:i], a[i] + len(done), ...a[i + 1:]])
    else:
        done[len(done) - 1:] if 0 < len(done) else done
""", [(SEVEN, 0, ()), (SEVEN, 6, (1, 2)), (SEVEN, 7, (1, 2, 3)), (SEVEN, 7, ()), ((), 0, ())]),
    ("an upper limit of the start is not taken from the length", """
fn main(t: Ints, i: int in 0.., n: int) -> Ints:
    with { requires: i <= len(t), guarantees: len(result) <= len(t) }
    if 0 < i and 0 < n:
        main(t, i - 1, n - 1)
    else:
        let u = t[i:]
        u if len(u) <= len(t) else []
""", [((1, 2, 3, 4), i, n) for i in range(5) for n in range(5)]),
    ("the length of a part must be exact where it is subtracted", """
fn main(a: Ints, c: int) -> int:
    let n = (1 if c < 3 else 4)
    let part = a[0:n]
    if len(part) <= 9:
        len(take(a, 0, [], 9 - len(part)))
    else:
        0
""", "the room for this call is not known"),
    ("an item of a part would outlive the step that built it", """
fn pick(a: Ints, i: int in 0.., done: Ints) -> Ints:
    with { requires: len(done) <= len(a), guarantees: len(result) <= len(a) + 2 }
    if i < len(a) and len(done) < len(a):
        if has(done, a[i], 0):
            pick(a, i + 1, done)
        else:
            pick(a, i + 1, [...done, a[i]])
    else:
        let rows = [[len(done), 5], [6, 7]][0:1]
        rows[0]
fn main(a: Ints) -> Ints:
    with { guarantees: len(result) <= len(a) + len(a) + 2 }
    let p = pick(a, 0, [])
    let q = unique(a, 0, [])
    [...p, ...q]
""", "a list that is passed on holds a tuple that was built"),
    ("a part that the program does not have", """
fn main(a: Ints, from: int, to: int) -> Ints:
    with { guarantees: len(result) <= len(a) }
    let part = a[from:to]
    if len(part) <= len(a) and has(part, 3, 0):
        part
    else:
        [...take(a, 0, [], 1), ...part][1:1]
""", [(SEVEN, *ends) for ends in ((0, 7), (2, 3), (3, 3), (7, 7), (4, 7), (3, 2), (-1, 2), (0, 8), (8, 8), (-2, -1), (0, -1),
                                  (2**63 - 1, 2**63 - 1))] + [((), 0, 0), ((), 0, 1)]),
    ("an empty list takes room too", """
fn empty(a: Ints, i: int in 0.., done: Ints) -> Ints:
    with { requires: len(done) <= 0, guarantees: len(result) <= 0 }
    if i < len(a):
        if len(done) < 1:
            empty(a, i + 1, [...done, ...done])
        else:
            done
    else:
        done
fn plain(a: Ints) -> Ints:
    with { guarantees: len(result) <= 2 }
    let e = empty(a, 0, [])
    [len(e), ...e, 9]
fn main(a: Ints, i: int in 0.., e: Ints, sum: int) -> Ints:
    with {
        requires: len(e) <= 0,
        guarantees: len(result) <= 3,
    }
    if i < len(a):
        if i == 0:
            main(a, i + 1, empty(a, 0, []), sum)
        else:
            let big = [i + 50, 77, 78, 79, len(plain(a))]
            main(a, i + 1, e, sum + len(e) + big[1])
    else:
        [sum, len(e), 3]
""", [(SEVEN, 0, (), 0), (SEVEN, 7, (), 0)]),
    ("a second limit counts if the first does not help", """
fn main(a: Ints, i: int in 0.., done: Ints, cap: int in 0..) -> Ints:
    with {
        requires: len(done) <= i and len(done) <= cap,
        guarantees: len(result) <= cap,
    }
    if i < 9 and len(done) < cap:
        if has(done, i, 0):
            main(a, i + 1, done, cap)
        else:
            main(a, i + 1, [i, ...done], cap)
    else:
        done
""", [(SEVEN, 0, (), 9), (SEVEN, 0, (), 2)]),
    ("native code does not read the length of a string", """
fn main(s: str, i: int in 0.., done: Ints) -> Ints:
    with {
        requires: len(done) <= len(s) and 2 <= len(s),
        guarantees: len(result) <= len(s),
    }
    if i < 5:
        if 0 < len(done) and done[0] == i:
            main(s, i + 1, done)
        else:
            main(s, i + 1, [i, i])
    else:
        done
""", "no contract limits the result"),
    ("a loop with an exact size can be read through its contract", """
fn copy(a: Ints, i: int in 0.., done: Ints) -> Ints:
    with {
        requires: len(done) <= i and i <= len(a),
        guarantees: len(result) <= len(a),
    }
    if i < len(a):
        copy(a, i + 1, [...done, a[i]])
    else:
        done
fn main(a: Ints) -> int:
    let c = copy(a, 0, [])
    let d = copy(c, 0, [])
    c[0] + d[0] if 0 < len(c) and 0 < len(d) else len(copy(a, 0, []))
""", [(SEVEN,), ((),)]),
    ("what is subtracted must be exact", """
fn main(a: Ints, c: int) -> int:
    let n = (1 if c < 3 else 5)
    if n <= 9:
        len(take(a, 0, [], 9 - n))
    else:
        0
""", "the room for this call is not known"),
    ("a name that was used as a limit is still not exact", """
fn main(a: Ints, c: int) -> int:
    let n = (1 if c < 3 else 5)
    let x = take(a, 0, [], n)
    len(x) + len(take(a, 0, [], 9 - n)) if n <= 9 else 0
""", "the room for this call is not known"),
    ("one name can be a number or a list", """
fn main(a: Ints, x: 3 | Ints) -> int:
    let y = x
    if y == 3:
        len(take(a, 0, [], y))
    else:
        len(unique(y, 0, []))
""", [(SEVEN, 3), (SEVEN, ()), (SEVEN, (1, 2)), ((), (1, 1, 2, 9)), (SEVEN, SEVEN)]),
    ("the larger branch counts, also for what stays", """
fn main(a: Ints, c: int in 0..) -> Ints:
    with { guarantees: len(result) <= 20 }
    let p = ([] if c < 2 else take(a, 0, [], 6))
    let q = [7, 8, 9]
    let z = [...p, ...q]
    z if len(z) <= 20 else q
""", [(SEVEN, n) for n in range(4)]),
    ("an empty list stays in the storage of its caller", """
fn empty(a: Ints, i: int in 0.., done: Ints) -> Ints:
    with { requires: len(done) <= 0, guarantees: len(result) <= 0 }
    if i < len(a):
        empty(a, i + 1, [...done, ...done])
    else:
        done
fn main(a: Ints) -> Ints:
    with { guarantees: len(result) <= 2 }
    let e = empty(a, 0, [])
    [len(e), ...e, 9]
""", [(SEVEN,), ((),)]),
    ("a list that starts with another list is not the kept list", """
fn main(a: Ints, i: int in 0.., done: Ints) -> Ints:
    with { requires: len(done) <= len(a) + 1, guarantees: len(result) <= len(a) + 1 }
    if i < 3:
        if len(done) < 2:
            main(a, i + 1, [...a, i])
        else:
            main(a, i + 1, done)
    else:
        done
""", [(SEVEN, 0, ()), (SEVEN, 0, (8,)), (SEVEN, 1, (8, 9))]),
    ("a product must be exact in the code", """
fn main(a: Ints, c: int) -> int:
    let n = (-1 if c < 3 else -5)
    len(take(a, 0, [], n * -3)) if n < 0 else 0
""", "the room for this call is not known"),
    ("a product must be exact in a contract", """
fn times(a: Ints, n: int, m: int) -> Ints:
    with { requires: 0 <= n * m, guarantees: len(result) <= n * m }
    take(a, 0, [], n * m)
fn main(a: Ints, c: int) -> int:
    let n = (-1 if c < 3 else -5)
    let m = (-3 if c < 3 else -4)
    len(times(a, n, m)) if 0 <= n * m else 0
""", "the room for this call is not known"),
    ("a number that is too large for the formula", """
fn main(a: Ints) -> int:
    len(take(a, 0, [], 4611686018427387904 * 4))
""", "the formula for the room gets too large"),
    ("a sum that does not fit 64 bits is unsupported", """
fn main(a: Ints, b: int in 0.., cap: int in 0..) -> int:
    let x = take(a, 0, [], b)
    let y = take(a, 0, [], cap)
    len(x) + len(y)
""", [(SEVEN, 3, 2), (SEVEN, 2**58 + 2**57, 2**58 + 2**57 + 1, TOO_LARGE)]),
    ("a room that does not fit 64 bits is unsupported", """
fn main(a: Ints, cap: int in 0..) -> int:
    len(take(a, 0, [], cap))
""", [(SEVEN, 5), (SEVEN, 2**59, TOO_LARGE), (SEVEN, 2**60, TOO_LARGE), (SEVEN, 2**62, TOO_LARGE), (SEVEN, 2**63 - 1, TOO_LARGE)]),
]


def chain(length, calls):
    """Functions that each call the one before ``calls`` times."""
    text = FIRST
    for at in range(length):
        before = f"c{at - 1}(a)" if at else "take(a, 0, [], 4)"
        text += f"fn c{at}(a: Ints) -> int:\n    len({before})\n" if not at else (
            f"fn c{at}(a: Ints) -> int:\n    {' + '.join([before] * calls)}\n")
    return text + f"fn main(a: Ints) -> int:\n    c{length - 1}(a)\n"


CASES += [("a formula does not grow with the number of paths to a function", chain(14, 2), [(SEVEN,)]),
          ("calls that need too much stack", chain(58, 1), "the native stack bound")]



def lets(length):
    """Each list is made of earlier ones in two ways, so its formula can double."""
    text = FIRST + """fn main(a: Ints, p: int in 0.., q: int in 0..) -> int:
    let x0 = take(a, 0, [], p)
    let y0 = take(a, 0, [], q)
"""
    for at in range(1, length + 1):
        text += (f"    let x{at} = ([...x{at - 1}, ...x0] if p < {at} else [...y{at - 1}, ...y0])\n"
                 f"    let y{at} = ([...y{at - 1}, 1] if p < {at} else x{at - 1})\n")
    return text + f"    len(x{length})\n"


CASES += [("lists made of earlier ones", lets(4), [(SEVEN, 1, 9), (SEVEN, 9, 2), (SEVEN, 2, 2)]),
          ("a formula that gets too large is given up in time", lets(40), "the formula for the room gets too large")]

# (why, text, the function that is refused, part of the reason)
REFUSED = [
    ("no contract", "fn f(items: tuple, done: tuple) -> tuple:\n"
     "    if len(done) < len(items):\n        f(items, [...done, len(done)])\n    else:\n        done\n",
     "f", "the accumulator may only be"),
    ("items that are lists", """
record Pairs(items: tuple...)
fn f(n: int in 0.., done: Pairs, limit: int in 0..) -> Pairs:
    with {
        requires: len(done) <= limit,
        guarantees: len(result) <= limit,
    }
    if len(done) < limit and len(done) < n:
        f(n, [...done, [n, n]], limit)
    else:
        done
""", "f", "the accumulator may only be"),
    ("two lists", """
record Ints(items: int...)
fn f(n: int in 0.., a: Ints, b: Ints, limit: int in 0..) -> Ints:
    with {
        requires: len(a) <= limit and len(b) <= limit,
        guarantees: len(result) <= limit,
    }
    if len(a) < limit and len(b) < limit and len(a) < n:
        f(n, [...a, len(b)], [len(a), ...b], limit)
    else:
        a
""", "f", "more than one list"),
    ("a limit that grows", """
record Ints(items: int...)
fn f(n: int in 0.., done: Ints, limit: int in 0..) -> int:
    with { requires: len(done) <= limit }
    if len(done) < n:
        f(n, [...done, n], limit + 1)
    else:
        len(done)
""", "f", "not known before"),
    ("a limit that a changing number is taken from", """
record Ints(items: int...)
fn f(n: int in 0.., done: Ints, m: int in 0..) -> Ints:
    with {
        requires: len(done) <= m - n and n <= m,
        guarantees: len(result) <= m,
    }
    if 0 < n:
        f(n - 1, [...done, len(done)], m)
    else:
        done
""", "f", "not known before"),
    ("a second list without a limit", """
record Ints(items: int...)
fn f(n: int in 0.., done: Ints, last: tuple, limit: int in 0..) -> Ints:
    with {
        requires: len(done) <= limit,
        guarantees: len(result) <= limit,
    }
    if len(done) < limit and len(done) < n:
        f(n, [...done, len(last)], [n, n], limit)
    else:
        done
""", "f", "a step passes on a value it built"),
]
# What a contract says about f(a, n, m) and its result, and the limits that follow: of the
# result, of the list a and of the number n. They are compared at many values.
LIMITS = [
    ("len(a) <= n", "len(result) <= n", lambda a, n, m: n, lambda a, n, m: n, None),
    ("len(a) < n", "not n < len(result)", lambda a, n, m: n, lambda a, n, m: n - 1, None),
    ("n == len(a)", "len(result) == len(a)", lambda a, n, m: a, lambda a, n, m: n, lambda a, n, m: a),
    ("len(a) <= m - n and n <= m", "len(result) <= m - n",
     lambda a, n, m: m - n, lambda a, n, m: m - n, lambda a, n, m: m),
    ("true", "len(result) <= 2 * m + 1", lambda a, n, m: 2 * m + 1, None, None),
    ("true", "len(result) <= n * m - 3 * (n + 1)", lambda a, n, m: n * m - 3 * n - 3, None, None),
    ("true", "true if result == none else len(result) <= m", lambda a, n, m: m, None, None),
    ("true", "result == none or len(result) <= m", lambda a, n, m: m, None, None),
    ("true", "len(result) <= m if inspect(result)[0] == \"tuple\" else true", lambda a, n, m: m, None, None),
    ("true", "true if inspect(result)[0] == \"none\" else len(result) <= m", lambda a, n, m: m, None, None),
    ("true", "len(result) <= m if n < 3 else len(result) <= n", lambda a, n, m: max(m, n), None, None),
    # Both limits are kept, for one may not help.
    ("true", "len(result) <= m and len(result) <= n", lambda a, n, m: (m, n), None, None),
    # One case has no limit, so there is none.
    ("true", "len(result) <= m if n < 3 else true", None, None, None),
    ("true", "len(result) <= m or len(result) == n + 7 or n == 3", None, None, None),
    ("true", "m <= len(result)", None, None, None),
    ("true", "len(result) <= m * n or true", None, None, None),
    # s is a string, whose length native code does not read.
    ("len(a) <= len(s)", "len(result) <= len(s)", None, None, None),
    ("len(a) <= len(s) and len(a) <= n", "len(result) <= len(s) + m and len(result) <= m",
     lambda a, n, m: m, lambda a, n, m: n, None),
]


def at(formula, values):
    """The value of a formula where the parameters have these values, or a list has this length."""
    total, terms = formula
    for (kind, *operands), factor in terms:
        found = values[operands[0]] if kind in ("param", "len") else (
            math.prod if kind == "mul" else max)(at(one, values) for one in operands)
        total += factor * found
    return total


def reading():
    """The limits that contracts stand for. Nothing is proven here, so the check is switched off."""
    for requires, guarantees, *wanted in LIMITS:
        text = f"""record Ints(items: int...)
fn f(a: Ints, n: int, m: int, s: str) -> Ints | none:
    with {{
        requires: {requires},
        guarantees: {guarantees},
    }}
    none
"""
        with mock.patch.object(contracts, "check_state", lambda _state: ()), \
                mock.patch.object(runtime, "_check_contracts", lambda *_: None):
            found = native_contracts.limits(load(parse(text)), [EntityID("f")])[EntityID("f")]
        for got, want in zip((found.result, found.lists.get(0, ()), found.numbers.get(1, ())), wanted):
            for values in product((0, 1, 5), (-4, 0, 3, 9), (-2, 0, 4, 8)):
                expected = () if want is None else want(*values)
                expected = expected if type(expected) is tuple else (expected,)
                answer = tuple(at(one, values) for one in got)
                assert answer == expected, f"{requires}; {guarantees}: {answer} for {values}, expected {expected}"
    simple = load(parse("fn f(n: int) -> int:\n    with { on_unknown: check }\n    n\n"))
    for state, patch in ((simple, None), (program("basic"), ("not", "proven"))):
        try:
            with mock.patch.object(contracts, "check_state", lambda one: patch or ()):
                native_contracts.limits(state, [EntityID("f")] if patch is None else [])
        except ValueError:
            continue
        raise AssertionError("limits must be proven")
    print(f"limits from contracts: {len(LIMITS)}")


def built(state, names, directory, translator=native_contracts):
    made = native.Program(state, names)
    known = native_contracts.limits(state, [*made.functions])

    class Given:  # in place of a fresh process, which passes on the functions only
        def request(self, _action, functions):
            try:
                image = translator.translate(
                    functions, {hidden: known[made.names[hidden]] for hidden in functions
                                if made.names[hidden] in known})
            except native_contracts.Refused as error:
                return ("refused", error.function, error.node, str(error)), {}
            return ("image", image.ir, image.symbols, image.limited), {}

    image = native.translate(Given(), made, directory)
    assert deepest(image) <= native.STACK, deepest(image)  # of the real frames. The translator only estimates them
    return made, image


def examine(image, name, args, expected, need, kept=True, entrance=tuple):
    """One call. ``kept`` says that the arguments keep the contract."""
    inputs = native.place(entrance(args))
    before = [region.bytes() for region in inputs]
    at, (size, call) = inputs[-1].start, image.symbols[EntityID(name)]
    error, root = image.out.start, image.out.start + native.ERROR_BYTES
    blank = bytes([native.FILLS[0]]) * 16
    status, out = image.call(size, at, root + 16, error)
    if not kept and status in (native.LANGUAGE, native.UNSUPPORTED):  # found before the call
        assert out[native.ERROR_BYTES:native.ERROR_BYTES + 16] == blank, "a refusal wrote the root cell"
        for region in inputs:
            region.release()
        return
    assert status == native.OK, f"size ended with {status}"
    answer, = struct.unpack("<Q", out[native.ERROR_BYTES + 16:])
    assert need in (None, answer), f"size {answer}, predicted {need}"
    store = native.Region(answer + native.SPARE)
    regions = [*((r.start, r.end) for r in inputs), (store.start, store.end), *image.image]
    fit, spare = store.end - answer, store.start
    runs = [(fit, room, native.FILLS[0]) for room in sorted({0, answer // 2, max(0, answer - 1)}) if room < answer]
    for address, room, fill in (*runs, (fit, answer, native.FILLS[0]), (spare, answer + native.SPARE, native.FILLS[1])):
        store.fill(fill)
        status, out = image.call(call, at, address, room, root, error)
        assert [region.bytes() for region in inputs] == before, "input changed"
        data, first = store.bytes(), address - store.base
        for outside in (data[:first], data[first + (answer if kept else room):]):
            assert outside.count(fill) == len(outside), "wrote outside the room"
        cell = out[native.ERROR_BYTES:native.ERROR_BYTES + 16]
        if room < answer:
            assert status == native.CAPACITY and cell == blank, f"less room gave status {status}"
            assert data.count(fill) == len(data), "wrote without enough room"
        elif not kept:  # nothing is promised about the result, but it must be one or a refusal
            assert status in (native.OK, native.LANGUAGE, native.UNSUPPORTED, native.LIMIT), status
            if status == native.OK:
                image.decode(cell, regions)
            else:
                assert cell == blank, "a refusal wrote the root cell"
        elif expected[0] == "ok":
            assert status == native.OK, f"status {status}, expected success"
            value = image.decode(cell, regions)
            assert native.exact(value) == expected[1], f"different result {value!r:.200}"
        elif expected[0] == "unsupported":  # random code can make a number of more than 64 bits
            assert status == native.UNSUPPORTED and cell == blank, f"status {status}, expected unsupported"
        else:
            assert status == native.LANGUAGE, f"status {status}, expected a language error"
            assert image.error(out, regions) == expected[1], "different language error"
    for region in (*inputs, store):
        region.release()


def compare(made, image, cases, room=ROOM, outside=False, entrance=tuple):
    """``outside`` are cases whose arguments break the contract. ``entrance`` adds what native code
    needs to know about them: see native_recursion."""
    checks, tally = [], {}
    for name, args in cases:
        expected, _ = made.hosted(name, args)
        if outside:
            assert expected[0] == "error" and "contract_rejected" in expected[1], f"{name}{args} keeps its contract"
        need = room[name](*args) if room and not outside else None
        tally[expected[0]] = tally.get(expected[0], 0) + 1
        checks.append(lambda at, a=(name, args, expected, need, not outside, entrance): examine(at, *a))
    messages = native.run(image, made, checks)
    bad = [f"{name}{args!r:.200}: {message}" for (name, args), message in zip(cases, messages, strict=True)
           if message]
    assert not bad, f"{len(bad)} of {len(cases)} cases differ\n    " + "\n    ".join(bad[:6])
    return tally


def broken(made, state, rng, names):
    """Arguments of the right kinds that break a contract, and the same refusal at the entrance."""
    cases = []
    while len(cases) < 200:
        name = rng.choice(names)
        args = list(DRAWS[name](rng))
        at = rng.randrange(len(args))
        args[at] = numbers(rng) if type(args[at]) is tuple else rng.randint(-5, 3)
        refusal = native_contracts.refused(state, EntityID(name), args)
        expected, _ = made.hosted(name, args)
        rejected = expected[0] == "error" and "contract_rejected" in expected[1]
        assert (refusal is not None) == rejected, f"{name}{args}: {refusal}"
        if rejected:
            assert native.exact(refusal) == expected[1], f"{name}{args}: {refusal} and {expected[1]}"
            cases.append((name, tuple(args)))
    return cases


def check(label, state, names, rng, directory, count=120):
    made, image = built(state, names, directory)
    assert not image.problems, image.problems
    cases = [(name, DRAWS[name](rng)) for name in names for _ in range(count)]
    print(f"{label}: {compare(made, image, cases)}")
    print(f"{label}, broken contracts: {compare(made, image, broken(made, state, rng, names), outside=True)}")


# -- random functions ----------------------------------------------------------

def random_function(rng):
    """A loop over ``items`` that reads and rebuilds ``done`` in random ways."""
    def item():
        return rng.choice(("items[i]", "i", "len(done)", "(done[0] if 0 < len(done) else 3)", "-1"))

    def condition():
        return rng.choice((f"items[i] < {rng.randint(0, 6)}", "has(done, items[i], 0)",
                           f"len(done) < {rng.randint(0, 5)}", "(true if len(done) == 0 else done[0] < items[i])",
                           "has(unique(items, 0, []), i, 0)"))

    def value(depth):
        kind = rng.randrange(11 if depth else 2)
        if kind == 0:
            return "done"
        if kind == 1:
            return f"[...done, {item()}]"
        if kind == 2:
            return f"[{item()}, ...{value(depth - 1)}]"
        if kind == 3:
            return f"[...done, ...{value(depth - 1)}]"
        if kind == 4:
            return f"({value(depth - 1)} if {condition()} else {value(depth - 1)})"
        if kind == 5:
            return "unique(items, 0, [])"
        if kind == 6:
            return f"[...{value(depth - 1)}, {item()}, {item()}]"
        if kind == 7:
            return rng.choice(("[]", "[1, 2]", "items"))
        if kind == 8:  # i is below len(items) here
            return rng.choice(("items[:i]", "items[i:]", "items[i:i + 1]", "(done[1:] if 0 < len(done) else done)",
                               "done[:len(done)]"))
        if kind == 9:
            return f"[...items[:i], {item()}, ...items[i + 1:]]"
        return f"[...{value(depth - 1)}, ...{value(depth - 1)}]"

    def step(pad):
        if rng.random() < 0.3:
            return (f"{pad}if {condition()}:\n{step(pad + '    ')}"
                    f"{pad}else:\n{step(pad + '    ')}")
        if rng.random() < 0.15:
            return f'{pad}"stop"\n'
        if rng.random() < 0.3:  # the new list is an argument at once, and has no name
            base = rng.choice(("done", "done", "items"))
            new = f"[...{base}, {item()}, ...{rng.choice(('[]', '[1]', base))}]"
            return (f"{pad}if len({new}) <= limit:\n{pad}    f(items, i + 1, {new}, limit)\n"
                    f"{pad}else:\n{pad}    done\n")
        name = f"next{rng.randrange(10**9)}"
        return (f"{pad}let {name} = {value(2)}\n{pad}if len({name}) <= limit:\n"
                f"{pad}    f(items, i + 1, {name}, limit)\n{pad}else:\n{pad}    \"full\"\n")

    end = rng.choice(("        done\n", "        len(done)\n", "        [i] if 0 < limit else []\n",
                      "        let last = [...done, ...done]\n        last if len(last) <= limit else done\n"))
    return f"""{LISTS}
fn f(items: Ints, i: int in 0.., done: Ints, limit: int in 0..) -> Ints | int | "full" | "stop":
    with {{
        requires: len(done) <= limit,
        guarantees: len(result) <= limit if inspect(result)[0] == "tuple" else true,
    }}
    if i < len(items):
{step('        ')}    else:
{end}"""


def random_programs(rng, count, directory):
    taken = total = 0
    for at in range(count):
        text = random_function(rng)
        state = load(parse(text))
        assert not check_state(state)
        made, image = built(state, ["f", "has", "unique"], directory / f"random{at}")
        taken += 1
        cases = []
        for _ in range(25):
            items, done = numbers(rng, 7), numbers(rng, 5)
            cases.append(("f", (items, rng.randint(0, 3), done, len(done) + rng.choice((0, 1, 3, 20, 60)))))
        try:
            total += sum(compare(made, image, cases, None).values())
        except AssertionError as error:
            raise AssertionError(f"{error}\n{text}") from error
    print(f"random functions: {taken} compared on {total} cases")


def special(directory):
    for at, (why, text, cases) in enumerate(CASES):
        text = text if text.startswith(FIRST) else FIRST + text
        state = load(parse(text))
        names = [line[3:].partition("(")[0] for line in text.splitlines() if line.startswith("fn ")]
        began = time.monotonic()
        try:
            made, image = built(state, names, directory / f"special{at}")
        except native.Refused as error:
            assert type(cases) is str and cases in str(error), f"{why}: {error}"
            continue
        assert type(cases) is list, f"{why}: must be refused"
        assert time.monotonic() - began < 30, f"{why}: translation takes too long"
        try:
            compare(made, image, [("main", args) for args in cases if args[-1:] != (TOO_LARGE,)], None)
        except AssertionError as error:
            raise AssertionError(f"{why}: {error}") from error
        for args in cases:
            if args[-1] is TOO_LARGE:
                messages = native.run(image, made, [lambda one, a=args[:-1]: unsupported(one, a)])
                assert messages == [None], f"{why}: {args[:-1]}: {messages}"
    print(f"special cases: {len(CASES)}")


def shared():
    """Two branches can use one node for their code, and a name in it stands for something else in each."""
    made = native.Program(load(parse(FIRST + """
fn main(a: Ints, c: int) -> int:
    if c < 3:
        let n = 1
        len(take(a, 0, [], n + 1))
    else:
        let n = 6
        len(take(a, 0, [], n + 1))
""")), ["has", "unique", "take", "main"])
    known = native_contracts.limits(made.runtime.active.state, [*made.functions])
    name = EntityID("main")
    params, body, chunks = made.functions[name]
    places = [node for node, chunk in chunks.items() if any(step[0] == "LETBIND" for step in chunk)]
    (one, two), sizes = places, []
    code = next(step for step in chunks[one] if step[0] == "LETBIND")
    joined = {**chunks, two: tuple(code if step[0] == "LETBIND" else step for step in chunks[two])}
    assert joined != chunks
    for each in (chunks, joined):
        image = native_contracts.translate({**made.functions, name: (params, body, each)}, known)
        number = image.symbols[name][0].removeprefix("native_size_")
        sizes.append(image.ir.partition(f"define internal i32 @size{number}(")[2].partition("\n}")[0])
    assert sizes[0] and sizes[0] == sizes[1], "one node for two branches changes the room"


def unsupported(image, args):
    inputs = native.place(args)
    for symbol, *rest in ((image.symbols[EntityID("main")][0], image.out.start + 216, image.out.start),
                          (image.symbols[EntityID("main")][1], 0, 2**63, image.out.start + 200, image.out.start)):
        status, _ = image.call(symbol, inputs[-1].start, *rest)
        assert status == native.UNSUPPORTED, f"status {status}"


def refusals(directory):
    for at, (why, text, name, reason) in enumerate(REFUSED):
        state = load(parse(text))
        try:
            built(state, [name], directory / f"refused{at}")
        except native.Refused as error:
            assert error.function == EntityID(name) and reason in str(error), f"{why}: {error}"
        else:
            raise AssertionError(f"{why} must be refused")
    # Without the contracts the same functions are refused.
    made = native.Program(program("graph"), ["contains", "add_new"])
    try:
        native_programs.translate(made.functions)
    except native_programs.Refused:
        pass
    else:
        raise AssertionError("add_new must need its contract")
    print(f"refusals: {len(REFUSED) + 1}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--programs", type=int, default=40, help="random functions to compare")
    options = parser.parse_args()
    native.require_tools()
    print(f"seed {options.seed}", flush=True)
    rng = random.Random(options.seed)
    with TemporaryDirectory() as directory:
        root = Path(directory)
        check("graph", program("graph"), ["contains", "add_new", "reach_from", "reachable"], rng, root / "graph")
        check("components", program("components"), ["root", "put", "join", "join_edges", "count_up", "roots",
              "components", "count_roots", "count_components"], rng, root / "components")
        check("lists", load(parse(LISTS)), ["has", "unique", "how_many", "in_front", "double", "both", "closed"],
              rng, root / "lists")
        reading()
        special(root)
        shared()
        refusals(root)
        random_programs(rng, options.programs, root)
    print("native contracts passed")


if __name__ == "__main__":
    sys.exit(main())
