"""Generated programs against the GH-282 checker: python3 -B -m tests.contracts_fuzz [SEED] [PROGRAMS] [--module NAME]

The acceptance's interpreter runs programs made of what its own generator rarely
builds: indexes beside lengths, joins, aliases, shadowing, conditions with a ``let``
inside, disequalities, nested clauses and recursion. A claim of Satisfied or Violated
that a run refutes is reduced and printed. ``CASES`` and ``UPDATES`` are checked first.
"""
import argparse
import random
import secrets
import sys
from importlib import import_module
from unittest.mock import patch

from shear import AllOf, AnyOf, IntRange, IsKind, Length, Not, OneOf
from tests.contracts_acceptance import (INT, NATURAL, SAT, SOME, STR, TUPLE, UNK, VIO, Acceptance, contradictions,
                                        exact, key, small, walk)

POOL = (*range(-3, 6), None, True, False, "", "a", "abc", (), (0,), (1, 2), (True, "a", 1), (1, 2, 3, 4), ((), None))
SIMPLE = (INT, TUPLE, STR, NATURAL, SOME, IntRange(0, 2), IntRange(None, 1), IntRange(-2, -1), Length(0, 0),
          Length(2), Length(1, 3), OneOf(0, 1), OneOf(True, 1, None), OneOf((), "", (1, 2)), Not(OneOf(1, True, "")),
          Not(Length(1, 2)), AnyOf(TUPLE, NATURAL), IsKind("bool"))


def lit(value):
    return "lit", value


a, e, i, j, n, v = (("arg", name) for name in "aeijnv")


def inside(body):
    """``body`` where i < len(e)."""
    return "if", ("lt", i, ("len", e)), body, lit(0)


LAST = "sub", ("len", e), lit(1)
LET_LEN = "let", "t", lit((1, 2, 3)), ("len", ("arg", "t"))
INDEXED = {"e": TUPLE, "i": NATURAL, "j": NATURAL}
# Label, parameters, body, requirements, node of the claim, verdict at the level ``ranges``.
CASES = (
    ("guarded index", "ei", inside(("item", e, i)), INDEXED, (2,), SAT),
    ("join keeps a relation of one side", "eij",
     ("let", "n", inside(i)[:3] + (j,), ("item", e, n)), INDEXED, (3,), UNK),
    ("index equal to the length", "ei", ("let", "n", ("len", e), ("item", e, n)), INDEXED, (3,), VIO),
    ("index up to the length", "ei", ("if", ("lt", ("len", e), i), lit(0), ("item", e, i)), INDEXED, (3,), UNK),
    ("index below the length after a shadowing", "ei",
     inside(("let", "e", lit(()), ("item", e, i))), INDEXED, (2, 3), VIO),
    ("alias of the container", "ei", ("let", "v", e, inside(("item", v, i))), INDEXED, (3, 2), SAT),
    ("one past an index that is not the last", "ei",
     inside(("if", ("eq", i, LAST), lit(0), ("item", e, ("add", i, lit(1))))), INDEXED, (2, 3), SAT),
    ("two past an index that is not the last", "ei",
     inside(("if", ("eq", i, LAST), lit(0), ("item", e, ("add", i, lit(2))))), INDEXED, (2, 3), UNK),
    ("a value inside the range is excluded", "i", ("if", ("eq", i, lit(4)), lit(0), ("item", lit((0,) * 9), i)),
     {"i": IntRange(0, 9)}, (3,), UNK),
    ("product of negative numbers", "ij", ("item", lit((1, 2)), ("mul", i, j)),
     {"i": IntRange(-2), "j": IntRange(-2)}, (), UNK),
    ("true is not one", "a", ("if", ("eq", a, lit(True)), ("add", a, lit(1)), lit(0)), {}, (2,), VIO),
    # A name bound inside a condition is not the outer name bound at the same relative place.
    ("length of a name bound in a condition", "i",
     ("let", "v", lit(()), ("if", ("lt", i, LET_LEN), ("item", v, i), lit(0))), INDEXED, (3, 2), VIO),
    ("outer name read beside one bound in a condition", "ia",
     ("let", "v", lit(5), ("if", ("eq", i, ("let", "t", lit("a"), v)), ("add", a, lit(1)), lit(0))),
     {"i": INT}, (3, 2), UNK))
ONE = {"g": ({}, INT)}
MAIN = "fn main(n):\n    let b = g(n)\n    g(n) + 1\n\nfn g({}):\n    {}\n"
PAIR = "fn main(n):\n    g(1, \"a\")\n\nfn g({}):\n    x\n"
TYPED = {"g": ({"x": INT, "y": STR}, None)}
OPEN, HALF = "fn main(n):\n    g(n, \"a\")\n\n\nfn g({}):\n    x + 1\n", {"g": ({"x": INT}, None)}
FIRST = MAIN.format("x", "1"), ONE
# Label, old and new text with contracts, running functions, whether the update must be refused.
UPDATES = (
    ("weaker guarantee", FIRST, (MAIN.format("x", "\"a\""), {"g": ({}, STR)}), {"main"}, True),
    ("stronger guarantee", FIRST, (MAIN.format("x", "2"), {"g": ({}, NATURAL)}), {"main"}, False),
    ("one more parameter", FIRST, (MAIN.format("x, y", "1"), ONE), {"main"}, True),
    ("one parameter less", FIRST, (MAIN.format("", "1"), ONE), {"main"}, True),
    ("callee removed", FIRST, ("fn main(n):\n    n\n", {}), {"main"}, True),
    ("parameters exchanged", (PAIR.format("x, y"), TYPED), (PAIR.format("y, x"), TYPED), (), True),
    # ``x`` was Unknown and then receives "a".
    ("exchanged, undecided before", (OPEN.format("x, y"), HALF), (OPEN.format("y, x"), HALF), (), True),
    ("exchanged, undecided before, running", (OPEN.format("x, y"), HALF), (OPEN.format("y, x"), HALF), {"main"}, True))


class Shapes:
    """Three functions whose expressions mostly have the kind their place needs: "e" a tuple, "i" an integer."""

    def __init__(self, rng, clauses):
        self.rng, self.clauses = rng, clauses
        self.params = {name: ("e", "i", "j")[:rng.randrange(1, 4)] for name in ("main", "f", "g")}
        self.kinds = {name: rng.choice("ei") for name in self.params}

    def maybe(self, chance):
        return self.rng.random() < chance

    def leaf(self, scope, kind):
        fits = [name for name, known in scope.items() if known == kind]
        if self.maybe(.8) and fits:
            return "arg", self.rng.choice(fits)
        near = range(-1, 4) if kind == "i" else ((), (0,), (1, 2), (5, 6, 7))
        if self.maybe(.2):
            return "arg", self.rng.choice([*scope])
        return lit(self.rng.choice(near if self.maybe(.9) else POOL))

    def test(self, scope, depth):
        """Mostly an index beside a length, on either side."""
        size = "len", self.leaf(scope, "e")
        x = self.rng.choice((self.leaf(scope, "i"), size))
        y = self.rng.choice((self.leaf(scope, "i"), size, size, self.make(scope, 1, "i")))
        if self.maybe(.15):
            return "eq", self.leaf(scope, "e"), self.rng.choice((self.leaf(scope, "e"), lit(self.rng.choice(POOL))))
        if self.maybe(.15):
            y = self.let(scope, 0, "i")
        if depth > 0 and self.maybe(.08):
            return "if", self.test(scope, 0), self.test(scope, 0), lit(self.maybe(.5))
        return self.rng.choice(("eq", "lt", "lt")), *self.rng.choice(((x, y), (y, x)))

    def let(self, scope, depth, kind):
        name, held = self.rng.choice(("e", "i", "v", "w")), self.rng.choice("ei")  # often shadows
        bound = self.leaf(scope, held) if self.maybe(.4) else self.make(scope, depth, held)
        return "let", name, bound, self.make(scope | {name: held}, depth, kind)

    def make(self, scope, depth, kind):
        rng = self.rng
        if depth <= 0 or self.maybe(.08):
            return self.leaf(scope, kind)
        pick = rng.randrange(12)
        if pick < 4:
            return "if", self.test(scope, depth - 1), *(self.make(scope, depth - 1, kind) for _ in range(2))
        if pick < 7:
            return self.let(scope, depth - 1, kind)
        if pick == 7:
            name = rng.choice([n for n in self.params if self.kinds[n] == kind] or [*self.params])
            return "call", name, *(self.make(scope, depth - 2, "e" if p == "e" else "i") for p in self.params[name])
        if pick < 10:  # read an item, mostly behind a guard that is right or nearly so
            box, at = self.leaf(scope, "e"), self.make(scope, 1, "i") if self.maybe(.5) else self.leaf(scope, "i")
            if self.maybe(.3):  # one side of a join is a good index
                x = self.leaf(scope, "i")
                sides = rng.sample((x, self.leaf(scope, "i")), 2)
                at = "if", ("lt", x, ("len", box)), *sides
            size, read = ("len", box), ("let", "u", ("item", box, at), self.make(scope, depth - 2, kind))
            size = rng.choice((size, size, ("sub", size, lit(rng.randrange(-1, 2)))))
            other = self.make(scope, depth - 2, kind)
            guard = rng.choice((("if", ("lt", at, size), read, other), ("if", ("lt", size, at), other, read),
                                ("if", ("eq", size, at), other, read), read))
            return "if", ("lt", at, lit(rng.choice((0, 0, 1)))), other, guard
        if kind == "e":
            return rng.choice(("concat", "concat", "tuple")), *(self.make(scope, depth - 1, "e") for _ in range(2))
        if self.maybe(.4):
            return "len", self.make(scope, depth - 1, "e")
        return rng.choice(("add", "sub", "sub", "mul")), self.make(scope, depth - 1, "i"), self.make(scope, 0, "i")

    def program(self, module):
        def clause(kind):
            if self.maybe(.65):
                return TUPLE if kind == "e" else self.rng.choice((INT, NATURAL))
            return self.rng.choice(self.clauses)
        def body(name):  # half of them start with a let
            scope = {p: "e" if p == "e" else "i" for p in self.params[name]}
            return self.rng.choice((self.let, self.make))(scope, 4, self.kinds[name])
        return module.Program(
            {name: (params, body(name)) for name, params in self.params.items()},
            {name: module.Contract({p: clause("e" if p == "e" else "i") for p in params if self.maybe(.9)},
                                   clause(self.kinds[name]) if self.maybe(.35) else None)
             for name, params in self.params.items()})


def nested(rng, depth=2):
    """A clause that mixes kinds, ranges and lengths."""
    if not depth or rng.random() < .3:
        return rng.choice(SIMPLE)
    parts = [nested(rng, depth - 1) for _ in range(rng.randrange(1, 4))]
    return rng.choice((AllOf(*parts), AnyOf(*parts), Not(parts[0])))


def verdicts(module, program):
    """Claims at the last level, which keeps what the others decide, without the slow search for missing facts."""
    with patch.object(module, "explain_unknowns", lambda program, name, items, level: [i.claim for i in items]):
        return module.check(program)


def wrong(module, program, entry, args):
    try:
        return contradictions(program, verdicts(module, program), entry, args)[0]
    except (KeyError, ValueError):  # a reduced program that lost a name, or arguments it does not allow
        return []


def replaced(body, path, new):
    return new if not path else (*body[:path[0]], replaced(body[path[0]], path[1:], new), *body[path[0] + 1:])


def smaller(module, program):
    """Programs with one clause less, or one expression replaced by a part of it."""
    for name, contract in program.contracts.items():
        fewer = [(contract.requires.keys() - {part}, contract.guarantees) for part in contract.requires]
        for kept, guarantee in fewer + [(contract.requires.keys(), None)] * (contract.guarantees is not None):
            less = module.Contract({p: contract.requires[p] for p in kept}, guarantee)
            yield module.Program(program.functions, program.contracts | {name: less})
    for name, (params, body) in program.functions.items():
        for path, node in walk(body):
            if node[0] not in ("lit", "arg"):
                for new in (lit(0), lit(()), *(kid for kid in node[1:] if type(kid) is tuple)):
                    less = params, replaced(body, path, new)
                    yield module.Program(program.functions | {name: less}, program.contracts)


def reduce(module, program, entry, args):
    while found := next((p for p in smaller(module, program) if wrong(module, p, entry, args)), None):
        program = found
    return program


def fixed(module):
    failed = []
    for label, params, body, requires, node, verdict in CASES:
        contract = module.Contract({p: requires[p] for p in params if p in requires})
        claims = module.check(module.Program({"main": (tuple(params), body)}, {"main": contract}))
        got = {key(c): c.verdict for c in claims}["main", node, "operation", None]
        failed += [] if got is verdict else [f"{label}: {got.value}, expected {verdict.value}"]
    for label, old, new, live, refuse in UPDATES:
        if bool(module.review(small(module, *old), small(module, *new), live).refused) is not refuse:
            failed.append(f"{label}: the update must {'' if refuse else 'not '}be refused")
    # An integer ``e`` would "settle" the addition only because ``len(e)`` then always fails.
    program = module.Program({"main": (("e", "a"), ("add", ("len", e), a))}, {})
    missing = {key(c): c.missing for c in module.check(program)}["main", (), "operation", None]
    return failed + ([] if missing[:2] == ("parameter", "a") else [f"missing fact of an addition: {missing}"])


def arguments(program, name, rng, count=24):
    """Different arguments that meet the requirements of ``name``."""
    requires, params = program.contracts[name].requires, program.functions[name][0]
    pools = [[v for v in POOL if p not in requires or requires[p].evaluate(v) is SAT] for p in params]
    made = [tuple(map(rng.choice, pools)) for _ in range(count)] if all(pools) else []
    return {exact(args): args for args in made}.values()


def generated(module, rng, programs):
    runs = failures = settled = 0
    decided, acceptance = {SAT: 0, VIO: 0, UNK: 0}, Acceptance(module, False)
    clauses = [*SIMPLE, *(nested(rng) for _ in range(20))]  # few, because loading a checker is slow
    for number in range(programs):
        program = Shapes(rng, clauses).program(module)
        claims = verdicts(module, program)
        for claim in claims:
            decided[claim.verdict] += 1
        for name in program.functions:
            for args in arguments(program, name, rng):
                bad, failed, _ = contradictions(program, claims, name, args)
                runs, failures = runs + 1, failures + bool(failed)
                if bad:
                    program = reduce(module, program, name, args)
                    return (f"program {number}: {name}{args} refutes {wrong(module, program, name, args)}\n"
                            f"  functions {program.functions}\n  contracts {program.contracts}")
        if number % 40 == 0:
            try:
                settled += acceptance.settled(program, module.check(program))
            except AssertionError as error:
                return f"program {number}: {error}\n  functions {program.functions}\n  contracts {program.contracts}"
    print(f"{runs} runs, {failures} reached a failure, claims "
          f"{ {verdict.value: count for verdict, count in decided.items()} }, {settled} missing facts settle")
    return None


def main():
    parser = argparse.ArgumentParser(description="GH-282 generated contract programs")
    parser.add_argument("seed", type=int, nargs="?", default=None)
    parser.add_argument("programs", type=int, nargs="?", default=500)
    parser.add_argument("--module", default="experiments.contracts")
    options = parser.parse_args()
    seed, module = secrets.randbits(32) if options.seed is None else options.seed, import_module(options.module)
    failed = fixed(module)
    print(*(f"FAIL {line}" for line in failed), sep="\n") if failed else print("fixed cases pass")
    print(f"python3 -B -m tests.contracts_fuzz {seed} {options.programs} --module {options.module}", flush=True)
    if found := generated(module, random.Random(seed), options.programs):
        print(f"FAIL {found}")
    return bool(failed or found)


if __name__ == "__main__":
    sys.exit(main())
