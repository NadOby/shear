"""GH-304: random programs whose functions have conditions in ``with`` blocks.

    python3 -m tests.conditions_fuzz [SEED] [PROGRAMS]

There are four kinds: functions that call each other, often guarded by the condition they
need and sometimes by a wrong one, single claims that follow from some tests or fail to
by one, claims behind tests that call functions or compare values of any type, and claims
that follow from promises with several cases. The checker
accepts or refuses each program. In an accepted program every call is observed: the
arguments must have their types, the condition must hold for them and the guarantee for the
result, as a second, plain evaluator sees them. In half of the runs another version of the program is
activated while callers are still running.
"""

import argparse
import random
import sys
from unittest import mock

from shear import ActivationRejected, ContractRejected, EntityID, Runtime, machine
from shear.lang import LanguageError, _decode, load, run
from shear.reconcile import reconcile
from shear.syntax import parse, render_program
from shear.syntax.types import read
from tests.checked_types_fuzz import fits

INTS = (-3, -1, 0, 1, 2, 3, 4, 7)
TUPLES = ((), (1,), (0, 2), (3, 1, 2), (1, (2, 3)), ((), 5, -1, 4))
KINDS = ("int", "int in 0..", "int in 0..4", "tuple", "")
HEAD = "cell n: int in 0.. = 2\ncell t: tuple = (4, 5)\n"


class Fails(Exception):
    """The plain evaluator has no value."""


def evaluate(node, names):
    """A condition by its meaning, without the machine."""
    kind, *parts = node
    if kind == "lit":
        return parts[0]
    if kind == "arg":
        return names[parts[0]]
    if kind == "if":
        test = evaluate(parts[0], names)
        if type(test) is not bool:
            raise Fails
        return evaluate(parts[1 if test else 2], names)
    held = [evaluate(part, names) for part in parts]
    if kind == "tuple":
        return tuple(held)
    if kind == "eq":
        return repr(held[0]) == repr(held[1])
    if kind == "concat":
        if not all(type(one) is tuple for one in held):
            raise Fails
        return held[0] + held[1]
    if kind in ("len", "item", "slice"):
        if type(held[0]) not in (tuple, str) or not all(type(one) is int for one in held[1:]):
            raise Fails
        if kind == "len":
            return len(held[0])
        if kind == "item":
            if not 0 <= held[1] < len(held[0]):
                raise Fails
            return held[0][held[1]]
        if not 0 <= held[1] <= held[2] <= len(held[0]):
            raise Fails
        return held[0][held[1]:held[2]]
    if not all(type(one) is int for one in held):
        raise Fails
    a, b = held
    return {"add": a + b, "sub": a - b, "mul": a * b, "lt": a < b}[kind]


def true(node, names):
    try:
        return node is None or evaluate(node, names) is True
    except Fails:
        return False


class Writer:
    def __init__(self, rng):
        self.rng, self.serial, self.start = rng, 0, rng.randrange(3)
        self.lines = {}
        for at in range(rng.randrange(2, 5)):
            kinds = tuple(rng.choice(KINDS) for _ in range(rng.randrange(1, 4)))
            self.lines[f"f{at}"] = self.line(kinds, rng.choice(("int", "tuple", "")))

    def line(self, kinds, result):
        """Kinds, result, requires, guarantees and policy of a function. Conditions are
        templates over {0}, {1}, ... and {r}."""
        rng = self.rng
        names = {f"{{{at}}}": kind for at, kind in enumerate(kinds)}
        requires = self.condition(names, 2) if rng.random() < 0.75 else ""
        guarantees = self.condition({**names, "{r}": result}, 1, "{r}") if rng.random() < 0.6 else ""
        return kinds, result, requires, guarantees, "check" if rng.random() < 0.2 else ""

    def number(self, names, depth, must=None):
        rng = self.rng
        ints = [name for name, kind in names.items() if kind.startswith("int")]
        tuples = [f"len({name})" for name, kind in names.items() if kind == "tuple"]
        options = ([one for one in (*ints, *tuples) if must is None or must in one] or [*ints, *tuples]) + (
            [] if must else [str(rng.choice((0, 1, 2, 3)))])
        one = rng.choice(options or ["1"])
        if depth > 0 and rng.random() < 0.5:
            other = self.number(names, depth - 1)
            return f"({one} {rng.choice('++-*')} {other})"
        return one

    def condition(self, names, depth, must=None):
        rng = self.rng
        if depth > 0 and rng.random() < 0.35:
            a, b = self.condition(names, depth - 1, must), self.condition(names, depth - 1)
            return rng.choice((f"({a} and {b})", f"({a} and {b})", f"({a} or {b})", f"(not {a})"))
        if rng.random() < 0.08:
            return f"{rng.choice(tuple(names))} == {rng.choice((*names, '()', '1'))}"
        return f"{self.number(names, 1, must)} {rng.choice(('<', '<=', '==', '>=', '>', '!='))} {self.number(names, 1)}"

    def value(self, kind, scope, depth):
        rng = self.rng
        known = [name for name, held in scope.items() if held == kind or not kind]
        if known and rng.random() < (0.45 if depth else 0.8):
            return rng.choice(known)
        number = lambda: self.value(rng.choice(("int", "int", "int in 0..")), scope, depth - 1)  # noqa: E731
        items = lambda: self.value("tuple", scope, depth - 1)  # noqa: E731
        if depth <= 0:
            return {"tuple": rng.choice(("()", "(1, 2)", "t")), "": "3"}.get(kind) or rng.choice(("0", "1", "2", "n"))
        if kind == "tuple":
            return rng.choice((lambda: f"({number()}, {number()})", lambda: f"({items()} ++ {items()})",
                               lambda: f"slice({items()}, {number()}, {number()})", lambda: f"({number()},)"))()
        return rng.choice((lambda: f"({number()} {rng.choice('+-*')} {rng.choice(('1', '1', '2', number()))})",
                           lambda: f"len({items()})", lambda: f"len({items()})",
                           lambda: f"({number()} if {self.condition(scope, 1)} else {number()})"))()

    def call(self, scope, depth):
        """A call and the condition that it needs."""
        name = self.rng.choice(tuple(self.lines))
        kinds, _, requires, _, policy = self.lines[name]
        other = [one for one, kind in scope.items() if not kind]
        args = [self.rng.choice(other) if other and policy and self.rng.random() < 0.4 else self.value(kind, scope, depth)
                for kind in kinds]
        return name, args, requires.format(*args, r="0")

    def body(self, name, scope, depth, indent):
        rng, pad = self.rng, "    " * indent
        result = self.lines[name][1]
        choice = rng.random()
        if depth <= 0 or choice < 0.12:
            return f"{pad}{self.value(result, scope, 2)}\n"
        if choice < 0.35:
            self.serial += 1
            made, kind = f"v{self.serial}", rng.choice(("int", "tuple"))
            value = self.value(kind, scope, 2)
            if rng.random() < 0.4:
                target, args, _ = self.call(scope, 1)
                value, kind = f"{target}({', '.join(args)})", self.lines[target][1]
            return f"{pad}let {made} = {value}\n" + self.body(name, {**scope, made: kind}, depth - 1, indent)
        if choice < 0.55:
            test = self.condition(scope, 1)
            return (f"{pad}if {test}:\n{self.body(name, scope, depth - 1, indent + 1)}"
                    f"{pad}else:\n{self.body(name, scope, depth - 1, indent + 1)}")
        target, args, needed = self.call(scope, 1)
        text = f"{target}({', '.join(args)})"
        if self.lines[target][1] != result and result:
            text = {"int": f"catch(len({text}))[0] == 1", "tuple": f"({text},)"}[result]
            text = f"len(({text},))" if result == "int" else text
        if not needed or rng.random() < 0.15:
            return f"{pad}{text}\n"
        if rng.random() < 0.1:
            needed = needed.replace("<=", "<") if "<=" in needed else needed.replace("<", "<=")
        if rng.random() < 0.3:
            self.serial += 1
            pre, needed = f"{pad}let v{self.serial} = {needed}\n", f"v{self.serial}"
        else:
            pre = ""
        return (f"{pre}{pad}if {needed}:\n{pad}    {text}\n"
                f"{pad}else:\n{self.body(name, scope, depth - 1, indent + 1)}")

    def function(self, name):
        kinds, result, requires, guarantees, policy = self.lines[name]
        names = [f"p{at}" for at in range(len(kinds))]
        params = ", ".join(f"{one}: {kind}" if kind else one for one, kind in zip(names, kinds))
        text = f"fn {name}({params}){f' -> {result}' if result else ''}:\n"
        clauses = [f"        {word}: {held.format(*names, r='result')},\n" for word, held in (
            ("requires", requires), ("guarantees", guarantees), ("on_unknown", policy)) if held]
        if clauses:
            text += "    with {\n" + "".join(clauses) + "    }\n"
        scope = {**dict(zip(names, kinds)), "n": "cell", "t": "cell"}
        scope = {one: kind for one, kind in scope.items() if kind != "cell"}
        if guarantees and self.rng.random() < 0.7:  # return only what was promised
            self.serial += 1
            made = f"v{self.serial}"
            return text + (f"    let {made} = {self.value(result, scope, 2)}\n    if {guarantees.format(*names, r=made)}:\n"
                           f"        {made}\n    else:\n{self.body(name, scope, self.rng.randrange(1, 4), 2)}")
        return text + self.body(name, scope, self.rng.randrange(1, 5), 1)


class Tight:
    """A program whose last claim follows from what it tests, or fails to by one."""

    HEAD = """\
record Pair(low: int, high: int)
cell n: int in 0.. = 2
fn next() -> int:
    n += 1
fn over(x: int, y: int) -> int:
    with { guarantees: x < result and y <= result }
    if x < y:
        y
    else:
        x + 1
fn sure(x: int, y: int) -> int:
    with { guarantees: x < y }
    if x < y:
        x
    else:
        raise("no", x)
fn sorted(x: int, y: int) -> Pair:
    with { guarantees: result.low <= result.high and result.low + result.high == x + y }
    if x < y:
        Pair(x, y)
    else:
        Pair(y, x)
fn either(x: int, y: int) -> int:
    with { guarantees: result == x or result == y + 1 }
    if x == 0:
        y + 1
    else:
        x
"""
    ATOMS = ("a", "b", "c", "len(t)", "len(u)")

    def __init__(self, rng):
        self.rng, self.serial, self.start = rng, 0, rng.randrange(3)
        self.scope = [*self.ATOMS, "0"]

    def side(self):
        rng = self.rng
        one = rng.choice(self.scope)
        if rng.random() < 0.5:
            one += rng.choice((" + ", " - ")) + rng.choice((*self.scope, "1", "1", "2"))
        return f"2 * ({one})" if rng.random() < 0.1 else one

    def test(self):
        return self.side(), self.rng.choice(("<", "<", "<=", "==", "!=", ">")), self.side()

    def lines(self, pad):
        """A value with a name, a call or nothing."""
        rng = self.rng
        self.serial += 1
        a, b = rng.choice("abc"), rng.choice("abc")
        made = f"v{self.serial}"
        text, names = rng.choice((
            (f"let {made} = {a} - {b}", [made]), (f"let {made} = t ++ u", [f"len({made})"]),
            (f"let {made} = t[1:]", [f"len({made})"]), (f"let {made} = u[{a}:{b}]", [f"len({made})"]),
            (f"let {made} = over({a}, {b})", [made]), (f"sure({a}, {b})", []), (f"let {made} = next()", [made]),
            (f"let {made} = sorted({a}, {b})", [f"{made}.low", f"{made}.high"]),
            (f"let {made} = either({a}, {b})", [made]), (f"let {made} = ({a}, ({b}, t))", [f"{made}[0]", f"len({made}[1][1])"]),
            (f"let {made} = {a} * {b}", [made, f"{a} * {b}"]), (f"let {made} = {a} if {a} < {b} else {b}", [made])))
        self.scope += names * 3
        return f"{pad}{text}\n"

    def program(self):
        rng = self.rng
        pad, text, tests, ends = "    ", "", [], ""
        for _ in range(rng.randrange(1, 4)):
            if rng.random() < 0.45:
                text += self.lines(pad)
            test = self.test()
            tests.append(test)
            whole = "{} {} {}".format(*test)
            if rng.random() < 0.2:
                whole += rng.choice((" and ", " or ")) + "{} {} {}".format(*self.test())
            if rng.random() < 0.25:
                whole = f"not ({whole})"
            text += f"{pad}if {whole}:\n"
            if rng.random() < 0.2:  # go on where the test failed
                known = list(self.scope)
                text += f"{self.lines(pad + '    ')}{pad}    0\n{pad}else:\n"
                self.scope = known
            else:
                ends = f"{pad}else:\n{pad}    0\n" + ends
            pad += "    "
        # The claim is the sum of two tests, moved by at most one.
        (a, _, b), (c, _, d) = rng.choice(tests), rng.choice((*tests, ("0", "<", "0")))
        args = [f"{a} + {c}" if c != "0" else a, f"{b} + {d}" if d != "0" else b]
        claim = "x{} {} y".format(rng.choice(("", "", "", " + 1", " - 1")), rng.choice(("<", "<=", "<=", "==", "!=")))
        if rng.random() < 0.3:
            claim = f"0 {rng.choice(('<', '<='))} y - x"
        return (f"{self.HEAD}fn need(x, y):\n    with {{ requires: {claim} }}\n    0\n"
                f"fn main(a: int, b: int, c: int, t: tuple, u: tuple):\n{text}{pad}need({', '.join(args)})\n{ends}")


class Mixed:
    """A claim behind tests that call functions, some of which fail, or that compare values
    which may be a tuple or something else. A claim that is always wrong finds a way that
    the checker thinks impossible."""

    HEAD = """\
record One(p: int)
record Two(p: int, q: int)
cell n: int in 0.. = 2
fn next() -> int:
    n += 1
fn less(x: int, y: int) -> bool:
    with { guarantees: x < y }
    if x < y:
        true
    else:
        raise("no", x)
fn small(x: int) -> int:
    with { guarantees: result <= 2 and x > 0 }
    if x > 0:
        1
    else:
        raise("no", x)
fn large(x: int) -> int:
    with { guarantees: result > 0 and x > 0 }
    if x > 0:
        x
    else:
        raise("no", x)
fn below(x: int, y: int) -> bool:
    with { guarantees: result == (x < y) }
    x < y
fn same(x):
    with { guarantees: result == x }
    x
fn never(x):
    with { requires: false }
    0
"""
    KINDS = ("", "", "One | int", "Two | int", "One | none", "Two | none", "none | int in 1..1",
             "none | int in 2..2", "tuple", "int in 0..1 | tuple", "str | Two")
    VALUES = (0, 1, 2, -1, (), (0,), (1,), (0, 1), (1, 1), None, "", "ab", True)

    def __init__(self, rng):
        self.rng, self.serial, self.calls = rng, 0, rng.random() < 0.5
        self.kinds = ["int", "int", rng.choice(("int", "int in 0..")), "bool"] if self.calls else [
            rng.choice(self.KINDS) for _ in range(rng.randrange(3, 6))]
        self.word = rng.choice(("int", "tuple", "")) if not self.calls and rng.random() < 0.6 else ""
        if self.word:
            self.kinds = ["", *(("none | int in 1..1", "none | int in 2..2") if self.word == "int" else ("One | int", "Two | int")), ""]
        self.names = list("abcdef"[:len(self.kinds)])
        self.truths = ["d"] if self.calls else []

    def one(self):
        """A name. One is much more frequent, so that tests and claims are often about the same."""
        names = [name for name in self.names if name not in self.truths]
        return names[0] if self.calls and self.rng.random() < 0.4 else self.rng.choice(names)

    def test(self, depth, pure=False):
        rng = self.rng
        if depth > 0 and rng.random() < 0.7:
            a, b = self.test(depth - 1, pure), self.test(depth - 1, pure)
            return rng.choice((f"({a} and {b})", f"({a} and {b})", f"({a} or {b})", f"(not {a})"))
        a, b = self.one(), self.one()
        if not self.calls:
            return rng.choice((f"{a} == {b}", f"{a} == {b}", f"{a} == {b}", f"{a} != {b}", f"{a} == ({b},)", f"len({a}) == len({b})",
                               f"len({a}) < 2", f"{a} == {rng.choice(('()', '1', 'none'))}", f"{a} == {b} ++ {self.one()}"))
        if self.truths and not pure and rng.random() < 0.35:
            return rng.choice(self.truths)
        if pure or rng.random() < 0.4:
            return f"{a} {rng.choice(('<', '<=', '==', '!='))} {rng.choice((b, '0', '1', f'{b} + 1'))}"
        # What the last two promise decides these tests, wherever the call happened.
        return rng.choice((f"less({a}, {b})", f"below({a}, {b})", *[f"small({a}) > {rng.choice('1222')}", f"large({a}) > {rng.choice('0001')}"] * 3,
                           f"large({a}) <= {b}", f"next() > {a}", f"small({a}) * {b} > 2"))

    def body(self, depth, pad):
        rng = self.rng
        if not depth:
            return f"{pad}{f'never({self.one()})' if rng.random() < (0.2 if self.calls else 0.4) else f'need({self.one()}, {self.one()})'}\n"
        if rng.random() < 0.3:
            self.serial += 1
            made, known = f"v{self.serial}", (list(self.names), list(self.truths))
            if rng.random() < 0.5:
                text = f"{pad}let {made} = {self.test(2)}\n"
                self.truths.append(made)
            else:
                text = f"{pad}let {made} = {f'large({self.one()})' if self.calls else f'same({self.one()})'}\n"
            self.names.append(made)
            text += self.body(depth - 1, pad)
            self.names, self.truths = known
            return text
        if self.word:
            return self.two_ways(pad)
        if self.calls and rng.random() < 0.6:  # a call that happens only sometimes
            test = f"{self.test(0)} {rng.choice(('and', 'or'))} {self.test(0)}"
        elif self.calls or rng.random() < 0.3:
            test = self.test(2)
        else:  # many values are equal
            chain = rng.sample(self.names, min(len(self.names), rng.randrange(3, 6)))
            test = " and ".join(f"{a} == {b}" for a, b in zip(chain, chain[1:]))
        ways = [self.body(depth - 1, pad + "    "), f"{pad}    0\n"]
        rng.shuffle(ways)
        return f"{pad}if {test}:\n{ways[0]}{pad}else:\n{ways[1]}"

    def two_ways(self, pad):
        """What is known of a name differs between two ways, and a later test narrows it."""
        rng, word, (a, p, q, n) = self.rng, self.word, self.names[:4]
        if rng.random() < 0.3:
            p, q = q, p
        part, other = (n, a) if word == "int" else (f"len({n})", f"len({a})")
        ways = [f'(inspect({a})[0] == "{word}" and inspect({n})[0] == "{word}" and {other} {rng.choice(("==", "==", "<", "<="))} {part})',
                f'({a} == {q} and inspect({n})[0] == "{word}" and {part} == {rng.choice("12")})']
        rng.shuffle(ways)
        end = f"{part} != {rng.choice('12')}" if rng.random() < 0.7 else f"{part} < {rng.choice('12')}"
        return (f"{pad}if {' or '.join(ways)}:\n{pad}    if {a} == {p}:\n{pad}        if {end}:\n{pad}            never(1)\n"
                f"{pad}        else:\n{pad}            0\n{pad}    else:\n{pad}        0\n{pad}else:\n{pad}    0\n")

    def program(self):
        rng = self.rng
        params = ", ".join(f"{name}: {kind}" if kind else name for name, kind in zip(self.names, self.kinds))
        known = self.names, self.truths
        self.names, self.truths = ["x", "y"], []
        claim = self.test(1, True) if rng.random() < 0.2 else rng.choice(
            ("x > 0", "x > 0", "x > 0", "x > 0", "x < y", "x <= 2") if self.calls else ("x == y", "x != y", "not (x == y and x == 1)"))
        self.names, self.truths = known
        return (f"{self.HEAD}fn need(x, y):\n    with {{ requires: {claim} }}\n    0\n"
                f"fn main({params}):\n{self.body(rng.randrange(1, 4), '    ')}")

    def arguments(self):
        rng = self.rng
        few = rng.sample(self.VALUES, 2)  # so that values are often equal
        if self.word:  # the one that is not of the kind that the test asks for, and another
            few = [None, rng.choice((1, 2))] if self.word == "int" else [rng.choice((0, 1)), rng.choice(((1,), (0, 1)))]
        choices = {"int": range(-2, 4), "int in 0..": range(4), "bool": (True, False), "One | int": (0, 1, 2, (0,), (1,)),
                   "Two | int": (0, 1, 2, (0, 1), (1, 1)), "One | none": (None, (0,), (1,)), "Two | none": (None, (0, 1), (1, 1)),
                   "none | int in 1..1": (None, 1), "none | int in 2..2": (None, 2),
                   "tuple": ((), (0,), (1,), (0, 1), (1, 1)), "int in 0..1 | tuple": (0, 1, (), (1,)), "str | Two": ("", "ab", (0, 1))}
        found = []
        for kind in self.kinds:
            fit = choices.get(kind, self.VALUES)
            fit = few if self.word and not kind else fit
            both = [one for one in few if any(repr(one) == repr(other) for other in fit)]
            found.append(rng.choice(both if both and rng.random() < 0.7 else fit))
        return found


class Enough(Exception):
    """A run that would not end soon."""


def small(value, most=400):
    todo = [value]
    while todo and most:
        most -= 1
        one = todo.pop()
        if isinstance(one, tuple):
            todo += one
        elif isinstance(one, int) and abs(one) > 10**6:
            return False
    return not todo


KNOWN = {}  # the signatures of the last version


class Cased:
    """Promises with several cases, handed from one call to the next.

    The calls happen in any order, some only in one way, with values that may be ``none``.
    A claim compares two of the values, or stands where the checker thinks nothing arrives.
    """

    HEAD = """\
type Limit = none | int
record Step(done: bool, left: Limit)
"""
    # Each function in some versions. Each version keeps its own promise, if it gives a result.
    HELPERS = {
        "less": ("(x: Limit) -> Limit", (
            ("result == none if x == none else result < x", "none if x == none else x - 1"),
            ("result == none if x == none else result <= x", "x"),
            ("result == 0 if x == none else (result == none or result < x)", "0 if x == none else (none if x < 1 else x - 2)"),
            ("result == none or (x != none and result < x)", "none"))),
        "step": ("(x: Limit) -> Step", (
            ("result.left == none if x == none else result.left <= x",
             "[true, none] if x == none else ([false, x] if x < 1 else [true, x - 1])"),
            ("result.left == x if result.done else x == none", "[false, x] if x == none else [true, x]"),
            ("(result.done and result.left == none) if x == none else (not result.done or result.left < x)",
             "[true, none] if x == none else ([false, none] if x == 0 else [true, x - 1])"))),
        "pick": ("(d: bool, x: Limit, y: Limit) -> Limit", (
            ("result == x if d else result == y", "x if d else y"),
            ("result == x or (not d and result == y)", "x if d else y"),
            ("result == y if x == none else result == x", "y if x == none else x"))),
        "sign": ("(x: Limit) -> int", (
            ("result == 2 if x == none else (result == 1 if x > 0 else (result == 0 if x == 0 else result == -1))",
             "2 if x == none else (1 if x > 0 else (0 if x == 0 else -1))"),
            ("result == 0 if x == none else result > x", "0 if x == none else x + 1"))),
        "fits": ("(x: Limit, y: Limit) -> bool", (
            ("(x != none and y != none and x < y) if result else true", "x != none and y != none and x < y"),
            ("x == none if result else (y == none or x != none)", 'x == none if x == none or y == none else (false if x < 3 else raise("no", x))'))),
        "next": ("() -> Limit", (("result == none or result > 0", "let now = n\n    none if now == 0 else now"), ("result != none and result >= 0", "n"))),
    }

    def __init__(self, rng):
        self.rng, self.serial, self.start = rng, 0, rng.randrange(3)
        self.versions = {name: rng.randrange(len(ways)) for name, (_, ways) in self.HELPERS.items()}

    def heads(self):
        found = [self.HEAD, f"cell n: int in 0.. = {self.start}\n"]
        for name, (line, ways) in self.HELPERS.items():
            promise, body = ways[self.versions[name]]
            found.append(f"fn {name}{line}:\n    with {{ guarantees: {promise} }}\n    {body}\n")
        return "".join(found)

    def call(self, limits, flags):
        rng = self.rng
        a, b = (f"less({rng.choice(limits)})" if rng.random() < 0.2 else rng.choice(limits) for _ in "ab")
        return rng.choice(((f"less({a})", "limit"), (f"less({a})", "limit"), (f"step({a})", "step"), (f"step({a})", "step"),
                           (f"pick({rng.choice(flags)}, {a}, {b})", "limit"), (f"sign({a})", "limit"),
                           (f"fits({a}, {b})", "flag"), (f"step(step({a}).left)", "step"), ("next()", "limit"), (a, "limit")))

    def test(self, limits, flags, depth=1):
        rng = self.rng
        if depth and rng.random() < 0.4:
            one, two = self.test(limits, flags, 0), self.test(limits, flags, 0)
            return rng.choice((f"({one} and {two})", f"({one} or {two})", f"(not {one})"))
        a, b = rng.choice(limits), rng.choice(limits)
        return rng.choice((f"{a} == none", f"{a} == none", f"{a} != none", f"{a} == {b}", f"{a} == {rng.choice((0, 1, 2))}",
                           f"({a} != none and {a} > {rng.choice((0, 1))})", f"({a} != none and {b} != none and {a} < {b})",
                           rng.choice(flags), f"fits({a}, {b})"))

    def body(self, depth, pad, limits, flags):
        rng = self.rng
        if not depth:
            latest = limits[-3:]  # so that a claim is often about what the calls gave
            return f"{pad}{'never()' if rng.random() < 0.3 else f'need({rng.choice(limits)}, {rng.choice(latest)})'}\n"
        if rng.random() < 0.65:
            self.serial += 1
            made = f"v{self.serial}"
            value, kind = self.call(limits, flags)
            if kind == "limit" and rng.random() < 0.25:  # a call that happens only sometimes
                value = f"{value} if {self.test(limits, flags)} else {rng.choice(limits)}"
            text = f"{pad}let {made} = {value}\n"
            limits = [*limits, *([made] if kind == "limit" else [f"{made}.left"] if kind == "step" else [])]
            flags = [*flags, *([made] if kind == "flag" else [f"{made}.done"] if kind == "step" else [])]
            return text + self.body(depth - 1, pad, limits, flags)
        ways = [self.body(depth - 1, pad + "    ", limits, flags), f"{pad}    0\n"]
        rng.shuffle(ways)
        return f"{pad}if {self.test(limits, flags)}:\n{ways[0]}{pad}else:\n{ways[1]}"

    def main(self):
        rng = self.rng
        claim = rng.choice(("y == none if x == none else y <= x", "y == none if x == none else y < x", "y == none or x != none",
                            "x == none or y != none", "x == y", "x != y", "x == none or y == none or y <= x", "y != none", "y == none",
                            "y != none and y >= 0", "y == x or y == none", "x != none if y == none else y > 0"))
        return (f"fn need(x: Limit, y: Limit):\n    with {{ requires: {claim} }}\n    0\n"
                f"fn never():\n    with {{ requires: false }}\n    0\n"
                f"fn main(a: Limit, b: Limit, d: bool):\n{self.body(rng.randrange(2, 6), '    ', ['a', 'b'], ['d'])}")


class Fuzz:
    def __init__(self):
        self.cased = self.cased_reached = self.uncased = 0
        self.proven = self.unproven = self.reached = self.mixed = self.dropped = 0
        self.accepted = self.refused = self.calls = self.checked = self.updates = self.blocked = self.results = 0

    def program(self, rng):
        writer = Writer(rng)
        parts = {name: writer.function(name) for name in writer.lines}
        state = load(parse(HEAD + "".join(parts.values())))
        if rng.random() < 0.1:
            text = render_program(state)
            assert render_program(load(parse(text))) == text, text
        try:
            Runtime(state)
        except ContractRejected as error:
            assert str(error)
            self.refused += 1
            return
        self.accepted += 1
        newer = self.newer(rng, writer, parts, state)
        for name, (kinds, *_) in writer.lines.items():
            for turn in range(10):
                args = [rng.choice(TUPLES if kind == "tuple" or not kind and rng.random() < 0.3 else INTS) for kind in kinds]
                self.observed(rng, state, name, args, newer if turn % 2 else None)

    def tight(self, rng):
        text = Tight(rng).program()
        state = load(parse(text))
        try:
            runtime = Runtime(state)
        except ContractRejected:
            self.unproven += 1
            return
        self.proven += 1
        small = [("tuple", tuple(range(size))) for size in range(4)]
        before = self.checked
        for _ in range(60):
            args = [rng.randrange(-2, 4) for _ in "abc"] + [rng.choice(small)[1] for _ in "tu"]
            self.observed(rng, state, "main", args, None, runtime)
        self.reached += self.checked > before

    def mix(self, rng):
        writer = Mixed(rng)
        state = load(parse(writer.program()))
        try:
            runtime = Runtime(state)
        except ContractRejected:
            self.dropped += 1
            return
        self.mixed += 1
        for _ in range(40):
            self.observed(rng, state, "main", writer.arguments(), None, runtime)

    def cases(self, rng):
        writer = Cased(rng)
        main = writer.main()
        state = load(parse(writer.heads() + main))
        try:
            runtime = Runtime(state)
        except ContractRejected:
            self.uncased += 1
            return
        self.cased += 1
        for name in rng.sample(tuple(writer.HELPERS), 3):
            writer.versions[name] = rng.randrange(len(writer.HELPERS[name][1]))
        newer, before = reconcile(state, writer.heads() + main), self.checked
        for turn in range(40):
            args = [rng.choice((None, None, -1, 0, 1, 2, 3)), rng.choice((None, 0, 1, 2, 3)), rng.random() < 0.5]
            # A run that activates the newer version gets a runtime of its own.
            self.observed(rng, state, "main", args, newer if turn % 2 else None, None if turn % 2 else runtime)
        self.cased_reached += self.checked > before

    def newer(self, rng, writer, parts, state):
        new = dict(parts)
        for name in rng.sample(tuple(parts), rng.randrange(1, 3)):
            kinds, result, *_ = writer.lines[name]
            if rng.random() < 0.6:
                writer.lines[name] = writer.line(kinds, result)
            new[name] = writer.function(name)
        return reconcile(state, HEAD + "".join(new.values()))

    def observed(self, rng, state, name, args, newer, runtime=None):
        runtime, original = runtime or Runtime(state), machine._open
        at, seen = rng.randrange(1, 5), 0

        def contract(version, entity):
            if version.id not in KNOWN:
                KNOWN.clear()
                KNOWN[version.id] = read(version).signatures
            found = KNOWN[version.id].get(entity)
            return None if found is None else (found.params, found.clauses)

        def opened(activation, given, *more, **others):
            nonlocal seen
            values = [_decode(value) for value in given]
            if not all(map(small, values)) or seen > 60:
                raise Enough
            result = original(activation, given, *more, **others)
            version, entity = activation.hold.version.state, activation.entity
            found = contract(version, entity)
            if found is not None:
                clauses, names = found[1], {one: value for (one, _), value in zip(found[0], values)}
                for (one, constraint), value in zip(found[0], values):
                    assert constraint is None or fits(constraint, value, version), (
                        f"{one} of {entity.value} is {value!r}", name, args, render_program(version), render_program(state))
                assert true(clauses.requires, names), (
                    f"{entity.value}{tuple(values)}", name, args, render_program(version), render_program(state))
                self.checked += clauses.requires is not None
            self.calls += 1
            seen += 1
            if newer is not None and seen == at:
                try:
                    runtime.activate(newer)
                    self.updates += 1
                except ActivationRejected as error:
                    self.blocked += isinstance(error, ContractRejected) and any(one.running for one in error.failures)
            return result

        with mock.patch.object(machine, "_open", opened):
            try:
                answer = run(runtime, EntityID(name), *args, call_depth_limit=25)
            except Enough:
                return
            except LanguageError as error:
                assert hasattr(error, "error"), (error, name, args, render_program(state))
                return
        found = contract(state, EntityID(name))
        if found is not None and found[1].guarantees is not None:
            clauses = found[1]
            self.results += 1
            names = {**{one: value for (one, _), value in zip(found[0], args)}, "result": _decode(answer)}
            assert true(clauses.guarantees, names), (f"{name}{tuple(args)} gave {answer!r}", render_program(state))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", nargs="?", type=int, default=random.randrange(10**6))
    parser.add_argument("programs", nargs="?", type=int, default=600)
    options = parser.parse_args()
    print(f"GH-304 random programs with conditions: seed {options.seed}", flush=True)
    fuzz = Fuzz()

    def enough():
        share = options.programs // 40
        return (min(fuzz.accepted, fuzz.reached, fuzz.mixed) > share and fuzz.cased_reached > options.programs // 100
                and fuzz.checked and fuzz.results and fuzz.updates and fuzz.blocked)

    # Some cases are rare. If a seed misses one, more programs follow.
    for at in range(3 * options.programs + 1):
        if at == 3 * options.programs or at >= options.programs and enough():
            break
        try:
            rng = random.Random(options.seed * 100_003 + at)
            (fuzz.program, fuzz.tight, fuzz.mix, fuzz.tight, fuzz.cases)[at % 5](rng)
        except BaseException:
            print(f"problem in program {at} of seed {options.seed}", flush=True)
            raise
    print(f"{at} programs, at least {options.programs} wanted")
    print(", ".join(f"{name} {count}" for name, count in vars(fuzz).items()))
    assert enough(), "too little was tested"


if __name__ == "__main__":
    sys.exit(main())
