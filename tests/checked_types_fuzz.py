"""GH-302: random programs with types on their functions.

    python3 -m tests.checked_types_fuzz [SEED] [PROGRAMS]

Bodies are written towards the declared types, with some mistakes. The checker accepts
or refuses each program. Every call that the machine makes in an accepted program is
observed: a function must receive values of its types in the version that it runs in,
and must return one. In half of the runs another version of the program is activated
at a random call, while the callers of that call are still running.
"""

import argparse
import random
import sys
from unittest import mock

from shear import ActivationRejected, ConstraintResult, ContractRejected, EntityID, Runtime, contracts, machine
from shear.constraints import Constraint, EvaluationContext
from shear.lang import LanguageError, _decode, load, run
from shear.reconcile import reconcile
from shear.relations import relation_of
from shear.syntax import parse

HEAD = """\
type Tree =
    Leaf(value: int)
    Node(left: Tree, right: Tree)
    Many(first: Item, rest: Tree...)
    Note(text: str, by?: int in 0..)
record Pair(a: int in 0.., b: Item)
type Item = Tree | int | none
cell count: int in 0.. = 0
cell best: Item = none
"""
HELPERS = """\
record One(x: int in 0..)
record Two(x: int in 0.., y: int in 0..)
record Opt(x: int in 0.., y?: int in 0..)
record Twos(items: Two...)
type Shape =
    Flat(n: int in 0..)
    Deep(two: Two, n: int in 0..)
"""
SHAPES = {"Leaf": ("int",), "Node": ("Tree", "Tree"), "Many": ("Item", "Tree"), "Note": ("str",)}
FIELDS = {"Leaf": (("value", "int"),), "Node": (("left", "Tree"), ("right", "Tree")),
          "Many": (("first", "Item"), ("rest", "tuple")), "Note": (("text", "str"),)}
TYPES = ("int", "int in 0..", "int in 0..9", "str", "bool", "tuple", "Tree", "Pair", "Item", "0 | 1", "Tree | str", "int | none")
VALUES = (0, 1, 5, 9, 10, -1, "a", "", True, None, (), (1, 2), ("leaf", 1), ("leaf", "a"), ("note", "a"), ("note", "a", 3),
          ("node", ("leaf", 1), ("leaf", 2)), ("many", 4, ("leaf", 5)), ("many", None), (3, None), (3, ("leaf", 1)), (-3, 4), 2, 3, False, (0,), (4,),
          ((3, 1),), ((0, 0), (2, 5)))


class Writer:
    """The text of one program with functions f0, f1, ... of fixed names."""

    def __init__(self, rng, count, wrong):
        self.rng, self.wrong, self.serial = rng, wrong, 0
        self.lines = {f"f{at}": (tuple(self.type() for _ in range(rng.randrange(1, 3))), rng.choice((*TYPES, "")))
                      for at in range(count)}

    def type(self):
        return "" if self.rng.random() < 0.12 else self.rng.choice(TYPES)

    def fresh(self):
        self.serial += 1
        return f"v{self.serial}"

    def leaf(self, kind, scope):
        rng = self.rng
        known = [name for name, held in scope.items() if held == kind]
        if known and rng.random() < 0.6:
            return rng.choice(known)
        if kind in ("", "any") or rng.random() < self.wrong:
            return rng.choice((*scope, "1", '"a"', "none", "()", "count", "best"))
        return {"int": rng.choice(("3", "-2", "count")), "int in 0..": rng.choice(("0", "12", "count")),
                "int in 0..9": "7", "str": '"s"', "bool": "true", "tuple": "(1, 2)", "Tree": "Leaf(4)",
                "Pair": "Pair(1, none)", "Item": rng.choice(("best", "none", "2")), "0 | 1": "1",
                "Tree | str": '"t"', "int | none": "none"}[kind]

    def expr(self, kind, scope, depth):
        rng = self.rng
        if depth <= 0 or rng.random() < 0.15:
            return self.leaf(kind, scope)
        makers = [name for name, (_, result) in self.lines.items() if result == kind]
        if makers and rng.random() < 0.3:
            name = rng.choice(makers)
            args = ", ".join(self.expr(one or "any", scope, depth - 1) for one in self.lines[name][0])
            return f"apply(ref({name}), ({args},))" if rng.random() < 0.08 else f"{name}({args})"
        inner = lambda one: self.expr(one, scope, depth - 1)  # noqa: E731
        options = [lambda: f"({inner(kind)} if {self.condition(scope, depth - 1)} else {inner(kind)})"]
        if kind == "Tree":
            shape = rng.choice(tuple(SHAPES))
            options += [lambda: f"{shape}({', '.join(map(inner, SHAPES[shape]))})"] * 3
        elif kind == "Pair":
            options += [lambda: f"Pair({inner('int in 0..')}, {inner('Item')})"] * 2
        elif kind.startswith("int"):
            low = "int in 0.." if " in " in kind else "int"
            options += [lambda: f"({inner(low)} {rng.choice('+*' if ' in ' in kind else '+-*')} {inner(low)})",
                        lambda: f"len({inner('tuple')})", lambda: f"{inner('Pair')}[0]"]
        elif kind == "tuple":
            options += [lambda: f"({inner('int')}, {inner('any')})", lambda: f"({inner('tuple')} ++ {inner('tuple')})",
                        lambda: f"{inner('tuple')}[{rng.randrange(2)}:{rng.randrange(1, 4)}]"]
        elif kind == "Item":
            options += [lambda: inner("Tree"), lambda: inner("int"), lambda: f"{inner('Pair')}[1]"]
        elif kind == "bool":
            options += [lambda: self.condition(scope, depth - 1)]
        elif kind == "any":
            options += [lambda: f"catch({inner('int')})", lambda: f"inspect({inner('any')})",
                        lambda: f"catch({inner('Tree')})[1]"]
        return rng.choice(options)()

    def condition(self, scope, depth):
        rng, name = self.rng, self.rng.choice((*scope, "best", "count"))
        if depth > 0 and rng.random() < 0.25:
            a, b = self.condition(scope, depth - 1), self.condition(scope, depth - 1)
            return rng.choice((f"({a} and {b})", f"({a} or {b})", f"(not {a})", f"({a} if {b} else {a})"))
        return rng.choice((
            f"{name} == {rng.choice(('0', '1', 'none', 'true', '()', '3', rng.choice((*scope, 'best'))))}",
            f"inspect({name})[0] == {rng.choice(('`int`', '`str`', '`tuple`', '`none`', '`bool`'))}".replace("`", '"'),
            f"{name}[0] == {rng.choice(('`leaf`', '`node`', '`many`', '`note`', '1'))}".replace("`", '"'),
            f"len({name}) {rng.choice(('==', '<', '>', '!='))} {rng.randrange(4)}",
            f"{name} {rng.choice(('<', '<=', '>', '>='))} {rng.randrange(-1, 11)}",
            f"{name} < {rng.choice(tuple(scope))}"))

    def block(self, kind, scope, depth, indent):
        rng, pad = self.rng, "    " * indent
        trees = [name for name, held in scope.items() if held == "Tree"]
        choice = rng.random()
        if depth <= 0 or choice < 0.2:
            return f"{pad}{self.expr(kind, scope, 2)}\n"
        if choice < 0.45:
            name, held = self.fresh(), rng.choice((*TYPES, "any"))
            return f"{pad}let {name} = {self.expr(held, scope, 2)}\n" + self.block(
                kind, {**scope, name: held}, depth - 1, indent)
        if choice < 0.6 and trees:
            name, text = rng.choice(trees), ""
            for shape in rng.sample(tuple(FIELDS), rng.randrange(1, 4)):
                text += f"{pad}    {shape}:\n" + self.block(
                    kind, scope | {f"{name}.{field}": held for field, held in FIELDS[shape]}, depth - 2, indent + 2)
            return f"{pad}match {name}:\n{text}{pad}    else:\n" + self.block(kind, scope, depth - 2, indent + 2)
        if choice < 0.8:
            # A test, and then a value that is right only because of it.
            name = rng.choice(tuple(scope))
            held, test = rng.choice((("int", 'inspect({})[0] == "int"'), ("str", 'inspect({})[0] == "str"'),
                                     ("int in 0..", "{} > -1"), ("int in 0..9", "{0} >= 0 and {0} < 10"),
                                     ("int | none", '{0} == none or inspect({0})[0] == "int"'), ("0 | 1", "{0} == 0 or {0} == 1"),
                                     ("Tree", '{}[0] == "leaf"'), ("tuple", "len({}) == 2")))
            inside, outside = scope | {name: held}, scope
            if rng.random() < 0.15:
                inside, outside = outside, inside
            return (f"{pad}if {test.format(name)}:\n{self.block(kind, inside, depth - 1, indent + 1)}"
                    f"{pad}else:\n{self.block(kind, outside, depth - 1, indent + 1)}")
        if choice < 0.9:
            return (f"{pad}if {self.condition(scope, 2)}:\n{self.block(kind, scope, depth - 1, indent + 1)}"
                    f"{pad}else:\n{self.block(kind, scope, depth - 1, indent + 1)}")
        cell, held = rng.choice((("count", "int in 0.."), ("best", "Item")))
        return f"{pad}{cell} = {self.expr(held, scope, 2)}\n" + self.block(kind, scope, depth - 1, indent)

    def difference(self):
        """A function whose result is right only because of a comparison before it. Parts may be missing."""
        rng = self.rng
        result = rng.choice(("Two", "Two | none", "Opt", "Twos", "Shape", "One"))
        a, b = rng.choice((("a", "b"), ("b", "a"), ("o.x", "a"), ("a", "3"), ("all[0].x", "b")))
        sign, rest = rng.choice((("<=", ""), ("<", ""), ("<", " - 1"), ("<=", " - 1"), ("<=", " + 1")))

        def pair(part):
            return rng.choice((
                f"Two({part}, 1)", f"Two(0, {part})", f"Two({part}, {part})", f"[{part}] ++ [2]", f"[7, {part}, 1][1:3]",
                f"[{part}, 0][0:n]", f"[{part}, 0, 1][n:3]", f"[1, {part}] if c else [{part}]", f"[...o, {part}]", "o",
                f"[{part}, ...o]", f"[{part}, 0] if c else none"))

        def made(part):
            lines = []
            if rng.random() < 0.3:
                lines, part = [f"let d = {part}"], "d"
            text = {"Opt": lambda: rng.choice((pair(part), f"[{part}]")), "One": lambda: rng.choice((f"[{part}]", "o")),
                    "Twos": lambda: rng.choice((f"[{pair(part)}]", f"[{pair(part)}, ...all]", f"[...all, {pair(part)}]")),
                    "Shape": lambda: rng.choice((f"Flat({part})", f"Deep({pair(part)}, {part})", f"Flat({part}) if c else none")),
                    }.get(result, lambda: pair(part))()
            if rng.random() < 0.3:
                lines, text = [*lines, f"let v = {text}"], "v"
            return "".join(f"        {line}\n" for line in (*lines, text))

        less, more = f"{b} - {a}{rest}", f"{a} - {b}"
        if rng.random() < 0.15:
            less, more = more, less
        zero = {"Two | none": "none", "Twos": "all", "Opt": "o", "Shape": "Flat(0)", "One": "[0]"}.get(result, "Two(0, 0)")
        last = made(more) if rng.random() < 0.3 else f"        {zero}\n"
        test = f"{a} {sign} {b}" if "all" not in a else f"0 < len(all) and {a} {sign} {b}"
        return (HELPERS + f"fn apart(a: int in 0.., b: int, n: int in 0..2, c: bool, o: Opt, all: Twos) -> {result}:\n"
                f"    if {test}:\n{made(less)}    else:\n{last}")

    def function(self, name):
        params, result = self.lines[name]
        scope = {f"p{at}": kind or "any" for at, kind in enumerate(params)}
        line = ", ".join(f"p{at}: {kind}" if kind else f"p{at}" for at, kind in enumerate(params))
        return (f"fn {name}({line}){f' -> {result}' if result else ''}:\n"
                + self.block(result or "any", scope, self.rng.randrange(1, 4), 1))


def signature(state, entity):
    """The declared types as stored, read without the checker."""
    value = state.values.get(EntityID(f"{entity.value}.signature"))
    if value is None:
        return {}, None
    params, result = _decode(relation_of(value).payload)

    def constraint(node):
        return None if node is None else Constraint.from_content(node)

    return {name: constraint(node) for name, node in params}, constraint(result)


def fits(constraint, value, state):
    return constraint is None or constraint.evaluate(value, EvaluationContext(), state) is ConstraintResult.SATISFIED


class Enough(Exception):
    """A run that would not end by itself."""


def large(value, most=20_000):
    """Whether a value is too large to be copied or checked. A program that puts a value
    twice into a tuple at every call, or squares a number, would never end."""
    todo = [value]
    while todo and most:
        most -= 1
        one = todo.pop()
        if isinstance(one, tuple):
            todo += one
        elif isinstance(one, int) and one.bit_length() > most:
            return True
    return bool(todo)


class Fuzz:
    def __init__(self):
        self.accepted = self.refused = self.related = self.calls = self.updates = self.blocked = self.results = 0

    def program(self, rng):
        writer = Writer(rng, rng.randrange(2, 5), rng.choice((0, 0.02, 0.1, 0.25)))
        parts = {name: writer.function(name) for name in writer.lines}
        extra, related = self.difference(rng, writer) if rng.random() < 0.5 else ("", False)
        text = HEAD + extra + "".join(parts.values())
        try:
            state = load(parse(text))
        except ValueError as error:  # a mistake of the writer
            assert "SourceError" in type(error).__name__, (text, error)
            return
        try:
            runtime = Runtime(state)
        except ContractRejected as error:
            assert error.failures, text
            self.refused += 1
            return
        self.accepted += 1
        self.related += related
        updates = [self.newer(rng, writer, parts, state, extra) for _ in range(2)]
        for name in (*writer.lines, *("apart",) * bool(extra)):
            types = signature(state, EntityID(name))[0].values() or [None] * len(writer.lines[name][0])
            pools = [[one for one in VALUES if fits(kind, one, state)] for kind in types]
            for turn in range(9):
                args = [rng.choice(pool if turn else VALUES) for pool in pools]
                self.observed(rng, text, state, name, args, (None, *updates)[turn % 3])
        assert runtime.active.state is state

    def difference(self, rng, writer):
        """Mostly a function that is accepted, because only those run, and whether relations proved a part for it."""
        sharper = contracts._Walk.sharper
        for _ in range(12):
            found = []

            def watched(walk, fact, *more):
                after = sharper(walk, fact, *more)
                found.extend([True] * (after is not fact))
                return after

            text = writer.difference()
            with mock.patch.object(contracts._Walk, "sharper", watched):
                related = not contracts.check_state(load(parse(HEAD + text))) and bool(found)
            if related or rng.random() < 0.03:
                break
        return text, related

    def newer(self, rng, writer, parts, state, extra):
        """An update that changes one or two functions, and sometimes a line or a type."""
        old_lines = dict(writer.lines)
        for name in rng.sample(tuple(parts), rng.randrange(1, 3)):
            if rng.random() < 0.6:
                params, result = writer.lines[name]
                changed = tuple(writer.type() if rng.random() < 0.4 else one for one in params)
                writer.lines[name] = changed, rng.choice(TYPES) if rng.random() < 0.4 else result
        others = rng.choice((0.2, 1))  # callers have to follow a changed line
        new = {name: writer.function(name) if writer.lines[name] != old_lines[name] or rng.random() < others else part
               for name, part in parts.items()}
        writer.lines = old_lines
        head = HEAD
        if rng.random() < 0.3:
            head = head.replace(*rng.choice((("Item = Tree | int | none", "Item = Tree | int | none | str"),
                                             ("    Leaf(value: int)\n", "    Leaf(value: int)\n    Dot()\n"),
                                             ("text: str, by?: int in 0..", "text: str"),
                                             ("a: int in 0..", "a: int"))))
        try:
            return reconcile(state, head + extra + "".join(new.values()))
        except ValueError:
            return None

    def observed(self, rng, text, state, name, args, newer):
        runtime = Runtime(state)
        at, seen, original = rng.randrange(1, 5), [0], machine._open

        def opened(activation, values, *more, **others):
            # A cell can grow at every call too, as in ``count = count * count``.
            if large((*values, *runtime.active.cells.values())):
                raise Enough
            result = original(activation, values, *more, **others)
            version, entity = activation.hold.version, activation.entity
            for (parameter, constraint), value in zip(signature(version.state, entity)[0].items(), values):
                assert fits(constraint, value, version.state), (
                    f"{entity.value} got {value!r} for {parameter} of {constraint}", name, args, text)
            seen[0] += 1
            if seen[0] > 150:
                raise Enough
            self.calls += 1
            if newer is not None and seen[0] == at:
                try:
                    runtime.activate(newer)
                    self.updates += 1
                except ActivationRejected as error:
                    self.blocked += isinstance(error, ContractRejected) and error.failures[0].running
            return result

        with mock.patch.object(machine, "_open", opened):
            try:
                answer = run(runtime, EntityID(name), *args, call_depth_limit=25)
            except Enough:
                return
            except (LanguageError, ValueError) as error:
                assert hasattr(error, "error"), (text, name, args, error)
                return
        if large(answer):
            return
        self.results += 1
        assert fits(signature(state, EntityID(name))[1], answer, state), (f"{name} returned {answer!r}", args, text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", nargs="?", type=int, default=random.randrange(10**6))
    parser.add_argument("programs", nargs="?", type=int, default=1500)
    options = parser.parse_args()
    print(f"GH-302 random typed programs: seed {options.seed}", flush=True)
    fuzz = Fuzz()
    for at in range(options.programs):
        try:
            fuzz.program(random.Random(options.seed * 100_003 + at))
        except BaseException:
            print(f"problem in program {at} of seed {options.seed}")
            raise
    print(", ".join(f"{name} {count}" for name, count in vars(fuzz).items()))
    assert fuzz.accepted > options.programs // 20 and fuzz.related > options.programs // 20 and fuzz.updates and fuzz.blocked, "too little was tested"


if __name__ == "__main__":
    sys.exit(main())
