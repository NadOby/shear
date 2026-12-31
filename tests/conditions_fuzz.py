"""GH-304: random programs whose functions have conditions in ``with`` blocks.

    python3 -m tests.conditions_fuzz [SEED] [PROGRAMS]

There are two kinds: functions that call each other, often guarded by the condition they
need and sometimes by a wrong one, and single claims that follow from some tests or fail to
by one. The checker
accepts or refuses each program. In an accepted program every call is observed: the
condition must hold for the arguments and the guarantee for the result, as a second,
plain evaluator sees them. In half of the runs another version of the program is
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
        self.rng, self.serial = rng, 0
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
        kinds, _, requires, _, _ = self.lines[name]
        args = [self.value(kind, scope, depth) for kind in kinds]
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
        self.rng, self.serial = rng, 0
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


class Fuzz:
    def __init__(self):
        self.proven = self.unproven = self.reached = 0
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
                args = [rng.choice(TUPLES if kind == "tuple" else INTS) for kind in kinds]
                self.observed(rng, state, name, args, newer if turn % 2 else None)

    def tight(self, rng):
        text = Tight(rng).program()
        state = load(parse(text))
        try:
            Runtime(state)
        except ContractRejected:
            self.unproven += 1
            return
        self.proven += 1
        small = [("tuple", tuple(range(size))) for size in range(4)]
        before = self.checked
        for _ in range(60):
            args = [rng.randrange(-2, 4) for _ in "abc"] + [rng.choice(small)[1] for _ in "tu"]
            self.observed(rng, state, "main", args, None)
        self.reached += self.checked > before

    def newer(self, rng, writer, parts, state):
        new = dict(parts)
        for name in rng.sample(tuple(parts), rng.randrange(1, 3)):
            kinds, result, *_ = writer.lines[name]
            if rng.random() < 0.6:
                writer.lines[name] = writer.line(kinds, result)
            new[name] = writer.function(name)
        return reconcile(state, HEAD + "".join(new.values()))

    def observed(self, rng, state, name, args, newer):
        runtime, original = Runtime(state), machine._open
        at, seen = rng.randrange(1, 5), 0

        def contract(version, entity):
            if version.id not in KNOWN:
                KNOWN.clear()
                KNOWN[version.id] = read(version).signatures
            found = KNOWN[version.id].get(entity)
            return None if found is None else ([name for name, _ in found.params], found.clauses)

        def opened(activation, given, *more, **others):
            nonlocal seen
            values = [_decode(value) for value in given]
            if not all(map(small, values)) or seen > 60:
                raise Enough
            result = original(activation, given, *more, **others)
            version, entity = activation.hold.version.state, activation.entity
            found = contract(version, entity)
            if found is not None:
                clauses, names = found[1], dict(zip(found[0], values))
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
            names = {**dict(zip(found[0], args)), "result": _decode(answer)}
            assert true(clauses.guarantees, names), (f"{name}{tuple(args)} gave {answer!r}", render_program(state))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", nargs="?", type=int, default=random.randrange(10**6))
    parser.add_argument("programs", nargs="?", type=int, default=600)
    options = parser.parse_args()
    print(f"GH-304 random programs with conditions: seed {options.seed}", flush=True)
    fuzz = Fuzz()
    for at in range(options.programs):
        try:
            rng = random.Random(options.seed * 100_003 + at)
            fuzz.program(rng) if at % 4 == 0 else fuzz.tight(rng)
        except BaseException:
            print(f"problem in program {at} of seed {options.seed}", flush=True)
            raise
    print(", ".join(f"{name} {count}" for name, count in vars(fuzz).items()))
    assert fuzz.accepted > options.programs // 40 and fuzz.reached > options.programs // 40 and fuzz.checked and fuzz.results and fuzz.updates and fuzz.blocked, (
        "too little was tested")


if __name__ == "__main__":
    sys.exit(main())
