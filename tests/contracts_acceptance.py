"""GH-282 frozen acceptance: python3 -B -m tests.contracts_acceptance [--seed N] [--report] [--module NAME]

``experiments/contracts.py`` provides

    Contract(requires={parameter: Constraint}, guarantees=Constraint or None)
    Program(functions={name: (params, body)}, contracts={name: Contract})
        Bodies are input expressions. A callee is named by its link. A function
        without a contract, or a callee without a function, has the default.
    LEVELS = "kinds", "branches", "ranges"
    check(program, level="ranges", only=None, solved=None, budget=None) -> tuple of Claim
        ``only`` limits the functions whose bodies are checked. ``budget`` limits the
        steps of one decision.
    Claim: function, node, role, contract, parameter, constraint, verdict, missing, fixer
        node       path of child positions in the body, () for its root; a call's claims
                   carry the node of the call
        role       "requires", "guarantees" or "operation"; one claim for each clause and
                   for each lt, add, sub, mul, len, item, concat and if, which decides
                   whether its own step can raise (an if: its condition)
        contract   the function whose clause it is; ``function`` for an operation
        verdict    a ConstraintResult
        missing    for Unknown only: ("parameter", name, Constraint) if that constraint,
                   added to the requirements of ``function``, settles the claim;
                   ("expression", node) otherwise; ("budget",) if the budget ran out
        fixer      "caller" or "function"
    facts(*values) -> what is known about an expression with these possible values
    checker(constraint) -> Function of one argument, such facts, that returns
        "satisfied", "violated" or "unknown"
    explain(claim) -> sorted ((name, value), ..), without prose, holding at least
        contract, clause, parameter, constraint, result, must_fix, where (function, node),
        failed for a violated claim and missing for an unknown one
    example(program, claim) -> arguments of ``claim.function`` that reach the failure, or None
    Solved() -> map for ``solved``, with counters hits, misses and stronger
    review(old, new, live=()) -> object with refused (claims) and checked (function names)
    Refused(Exception) with claims; update(runtime, old, new, result) activates or raises it

The checker must not run the program it checks or import this file. ``example`` may run it.
"""
import argparse
import random
import secrets
import sys
import time
from collections import Counter
from importlib import import_module

from shear import AllOf, AnyOf, ConstraintResult, EntityID as ID, IntRange, IsKind, Length, Not, OneOf, Runtime
from shear.canonical import canonical_serialize, canonicalize
from shear.examples.compiler_source import compiler_entities
from shear.lang import Function, LanguageError, function_of, links, load, run
from shear.syntax import parse
from tests.native_compiler_acceptance import NAMES
from tests.test_lang import make_state

SAT, VIO, UNK = ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.UNKNOWN
INT, TUPLE, STR, NONE = map(IsKind, ("int", "tuple", "str", "none"))
NATURAL, SOME, MODE = IntRange(0), AllOf(TUPLE, Length(1)), OneOf(0, 1)
OPERATIONS = {"lt", "add", "sub", "mul", "len", "item", "concat", "if"}


# -- an interpreter that enforces contracts ------------------------------------

class Failed(Exception):
    """A clause or an operation failed; ``args`` is the key of its claim."""


class Exhausted(Exception):
    """A random program ran too long or built too much. The run proves nothing."""


def exact(value):
    """Tells False from 0, unlike Python's equality."""
    return canonical_serialize(canonicalize(value))


def key(claim):
    return claim.function, claim.node, claim.role, claim.parameter


class Interpreter:
    """Runs input expressions and stops at the first clause that does not hold.

    ``passed`` collects the key of each claim that held. A callee without a function
    returns ``stub(args)``.
    """

    def __init__(self, program, stub=lambda args: args[0] if args else None, fuel=4000):
        self.program, self.stub, self.fuel, self.passed, self.weights = program, stub, fuel, set(), {}

    def hold(self, where, ok):
        if not ok:
            raise Failed(*where)
        self.passed.add(where)

    def sized(self, value):
        """``value``, unless written out in full it would be huge."""
        def weigh(part):
            if type(part) is not tuple:
                return 1
            if id(part) not in self.weights:  # keeps the tuple alive, so its id stays its own
                self.weights[id(part)] = part, 1 + sum(map(weigh, part))
            return self.weights[id(part)][1]
        if weigh(value) > 5000:
            raise Exhausted
        return value

    def meets(self, where, constraint, value):
        if constraint is not None:
            self.hold(where, constraint.evaluate(value) is SAT)

    def call(self, name, args, where=None):
        contract = self.program.contracts.get(name)
        function = self.program.functions.get(name)
        if contract:
            for parameter, constraint in contract.requires.items():
                value = args[function[0].index(parameter)]
                if where:
                    self.meets((*where, "requires", parameter), constraint, value)
                elif constraint.evaluate(value) is not SAT:
                    raise ValueError("the entry arguments break the contract")
        if function is None:
            return self.stub(args)
        result = self.run(name, function[1], (), dict(zip(function[0], args, strict=True)))
        if contract:
            self.meets((name, (), "guarantees", None), contract.guarantees, result)
        return result

    def run(self, name, node, path, scope):
        self.fuel -= 1
        if self.fuel < 0:
            raise Exhausted
        op = node[0]
        if op == "lit":
            return node[1]
        if op == "arg":
            return scope[node[1]]
        if op == "call":
            args = [self.run(name, kid, (*path, at), scope) for at, kid in enumerate(node[2:], 2)]
            return self.call(node[1], args, (name, path))
        if op == "let":
            bound = self.run(name, node[2], (*path, 2), scope)
            return self.run(name, node[3], (*path, 3), scope | {node[1]: bound})
        here = name, path, "operation", None
        if op == "if":
            chosen = self.run(name, node[1], (*path, 1), scope)
            self.hold(here, type(chosen) is bool)
            at = 2 if chosen else 3
            return self.run(name, node[at], (*path, at), scope)
        values = [self.run(name, kid, (*path, at), scope) for at, kid in enumerate(node[1:], 1)]
        if op == "tuple":
            return self.sized(tuple(values))
        a, b = (*values, None)[:2]
        if op == "eq":
            return exact(a) == exact(b)
        ints = type(a) is int and type(b) is int
        if op == "len":
            self.hold(here, type(a) in (tuple, str))
            return len(a)
        if op == "item":
            self.hold(here, type(a) in (tuple, str) and type(b) is int and 0 <= b < len(a))
            return a[b]
        if op == "concat":
            self.hold(here, type(a) is type(b) is tuple)
            return self.sized(a + b)
        self.hold(here, ints)
        if a.bit_length() + b.bit_length() > 4000:
            raise Exhausted
        return {"lt": lambda: a < b, "add": lambda: a + b, "sub": lambda: a - b, "mul": lambda: a * b}[op]()


def contradictions(program, claims, entry, args, **options):
    """Claims that one run refutes, and the key of the failure if it reached one."""
    verdicts, machine, failed = {key(c): c.verdict for c in claims}, Interpreter(program, **options), None
    try:
        machine.call(entry, args)
    except Failed as failure:
        failed = failure.args
    except (Exhausted, RecursionError):
        pass
    wrong = [where for where in machine.passed if verdicts[where] is VIO]
    return wrong + ([failed] if failed and verdicts[failed] is SAT else []), failed, machine.passed


# -- programs ------------------------------------------------------------------

def functions(text):
    return {entity.value: (function.params, function.body) for entity, value in parse(text).values.items()
            if (function := function_of(value))}


def compiler(module):
    source, C = compiler_entities(), module.Contract
    return module.Program({name: (source[ID(name)].params, source[ID(name)].body) for name in NAMES}, {
        "compile_node": C({"d": SOME}, SOME),
        "lower_op": C({"e": SOME, "mode": MODE}, SOME),
        "upper": C({}, OneOf(None, "ADD", "SUB", "MUL", "LT")),
        "evals": C({"e": TUPLE, "i": NATURAL, "acc": TUPLE, "mode": MODE}, TUPLE),
        "child": C({"mode": MODE}),
        "seq_code": C({"e": SOME, "i": NATURAL, "mode": MODE}, SOME),
        "named_tail": C({"e": TUPLE, "mode": MODE}, AllOf(TUPLE, Length(0, 1)))})


VALUES = (None, True, False, 0, 1, 2, 3, -1, -5, 7, 10, "", "a", "add", (), (0,), (1, 2), ("a", (1,)), (None, 0, -1))
WIDE = (*VALUES, *range(-2000, 2000), *(sign * 2**bit for bit in range(11, 70) for sign in (1, -1)),
        *(("x",) * size for size in range(20)))
CLAUSES = (INT, TUPLE, STR, NATURAL, IntRange(0, 10), IntRange(None, 3), SOME, Length(0, 2), OneOf(0, 1),
           OneOf(None, "a"), AnyOf(NONE, INT), AnyOf(TUPLE, STR), Not(NONE), Not(IntRange(0, 0)),
           AllOf(IntRange(0), Not(OneOf(2))))


class Random:
    """A program of three functions with random clauses, biased towards guarded use."""

    def __init__(self, rng):
        self.rng = rng
        self.params = {name: ("x", "y")[:rng.randrange(1, 3)] for name in ("main", "f", "g")}

    def leaf(self, scope):
        rng = self.rng
        return ("arg", rng.choice(scope)) if rng.random() < .65 else ("lit", rng.choice(VALUES))

    def test(self, scope, depth):
        a, b, pick = self.leaf(scope), self.leaf(scope), self.rng.randrange(5)
        return (("eq", a, b), ("lt", a, ("len", b)), ("lt", a, b), ("eq", ("len", a), ("lit", self.rng.randrange(3))),
                ("eq", a, ("lit", None)))[pick]

    def expression(self, scope, depth):
        rng = self.rng
        if not depth or rng.random() < .15:
            return self.leaf(scope)
        make = lambda: self.expression(scope, depth - 1)  # noqa: E731
        op = rng.choice(("if", "if", "if", "let", "call", "call", "add", "sub", "mul", "len", "item", "concat", "tuple"))
        if op == "if":
            return "if", self.test(scope, depth), make(), make()
        if op == "let":
            name = f"v{len(scope)}"
            return "let", name, make(), self.expression((*scope, name), depth - 1)
        if op == "call":
            name = rng.choice(("f", "g"))
            return ("call", name, *(self.leaf(scope) if rng.random() < .5 else make() for _ in self.params[name]))
        if op == "tuple":
            return ("tuple", *(make() for _ in range(rng.randrange(3))))
        if op == "len":
            return "len", make()
        if op == "item":
            return "item", self.leaf(scope), self.leaf(scope)
        return op, make(), make()

    def program(self, module):
        pick = lambda: self.rng.choice(CLAUSES)  # noqa: E731
        return module.Program(
            {name: (params, self.expression(params, 4)) for name, params in self.params.items()},
            {name: module.Contract({p: pick() for p in params if self.rng.random() < .7},
                                   pick() if self.rng.random() < .5 else None)
             for name, params in self.params.items()})


def allowed(program, name, rng, count):
    """Arguments that meet the requirements of ``name``."""
    params, contract = program.functions[name][0], program.contracts.get(name)
    pools = [[v for v in VALUES if not contract or p not in contract.requires
              or contract.requires[p].evaluate(v) is SAT] for p in params]
    return [tuple(map(rng.choice, pools)) for _ in range(count)] if all(pools) else []


# Text, contracts, the claim (function, role, parameter), then its verdict at each level.
# A ``None`` parameter and role "operation" selects the only operation of the named op.
S, V, U = SAT, VIO, UNK
F = "fn f(x):\n    x\n\n"
CASES = (
    (F + "fn main():\n    f(\"a\")\n", {"f": ({"x": INT}, None)}, ("main", "requires", "x"), (V, V, V)),
    (F + "fn main(n):\n    f(n)\n", {"f": ({"x": INT}, None), "main": ({"n": INT}, None)},
     ("main", "requires", "x"), (S, S, S)),
    (F + "fn main(n):\n    f(n + 1)\n", {"f": ({"x": NATURAL}, None), "main": ({"n": NATURAL}, None)},
     ("main", "requires", "x"), (U, U, S)),
    (F + "fn main(n):\n    f(n - 1000)\n", {"f": ({"x": NATURAL}, None), "main": ({"n": IntRange(0, 10)}, None)},
     ("main", "requires", "x"), (U, U, V)),
    (F + "fn main(n):\n    if n == none:\n        0\n    else:\n        f(n)\n",
     {"f": ({"x": INT}, None), "main": ({"n": AnyOf(NONE, INT)}, None)}, ("main", "requires", "x"), (U, S, S)),
    (F + "fn main(n):\n    if n == \"a\":\n        f(n)\n    else:\n        0\n",
     {"f": ({"x": OneOf("a", "b")}, None)}, ("main", "requires", "x"), (U, S, S)),
    (F + "fn main(n):\n    if n < 0:\n        0\n    else:\n        f(n)\n",
     {"f": ({"x": NATURAL}, None), "main": ({"n": INT}, None)}, ("main", "requires", "x"), (U, U, S)),
    (F + "fn main(n):\n    f(n)\n", {"f": ({"x": INT}, None)}, ("main", "requires", "x"), (U, U, U)),
    ("fn main(op):\n    if op == \"add\":\n        \"ADD\"\n    else:\n        none\n",
     {"main": ({}, OneOf(None, "ADD"))}, ("main", "guarantees", None), (S, S, S)),
    ("fn main(e):\n    concat(e, (1,))\n", {"main": ({"e": TUPLE}, SOME)}, ("main", "guarantees", None), (U, U, S)),
    ("fn main(e):\n    concat(e, (1,))\n", {"main": ({"e": TUPLE}, Length(0, 0))}, ("main", "guarantees", None),
     (U, U, V)),
    (F + "fn main(n):\n    f(g(n))\n\nfn g(y):\n    0\n", {"f": ({"x": NATURAL}, None), "g": ({}, NATURAL)},
     ("main", "requires", "x"), (U, U, S)),
    ("fn main(e, i):\n    if i < len(e):\n        item(e, i)\n    else:\n        none\n",
     {"main": ({"e": TUPLE, "i": NATURAL}, None)}, ("main", "item", None), (U, U, S)),
    ("fn main(e, i):\n    item(e, i)\n", {"main": ({"e": TUPLE, "i": NATURAL}, None)}, ("main", "item", None), (U, U, U)),
    ("fn main(e, i):\n    let last = len(e) - 1\n    item(e, last)\n", {"main": ({"e": SOME, "i": INT}, None)},
     ("main", "item", None), (U, U, S)),
    ("fn main(e, i):\n    if i < len(e):\n        main(e, i + 1)\n    else:\n        i\n",
     {"main": ({"e": TUPLE, "i": NATURAL}, NATURAL)}, ("main", "guarantees", None), (U, U, S)),
)


def walk(body, path=()):
    yield path, body
    if body[0] not in ("lit", "arg"):
        for at, kid in enumerate(body):
            if at and type(kid) is tuple:
                yield from walk(kid, (*path, at))


def small(module, text, contracts):
    return module.Program(functions(text), {name: module.Contract(*clause) for name, clause in contracts.items()})


def pick(program, claims, function, role, parameter):
    if role in OPERATIONS:
        nodes = {path for path, node in walk(program.functions[function][1]) if node[0] == role}
        found = [c for c in claims if c.function == function and c.role == "operation" and c.node in nodes]
    else:
        found = [c for c in claims if (c.function, c.role, c.parameter) == (function, role, parameter)]
    assert len(found) == 1, f"expected one claim, got {found}"
    return found[0]


def tally(claims):
    return dict(Counter(c.verdict.value for c in claims))


# -- criteria ------------------------------------------------------------------

class Acceptance:
    def __init__(self, module, report):
        self.module, self.report, self.failed = module, report, []

    def step(self, label, action):
        begun = time.monotonic()
        try:
            note = action()
        except AssertionError as error:
            self.failed.append(label)
            print(f"FAIL {label}: {error}", flush=True)
        else:
            print(f"PASS {label} ({time.monotonic() - begun:.1f}s)" + (
                f": {note}" if self.report and note else ""), flush=True)

    def verdict(self, constraint, known):
        entity = ID("checker")
        return ConstraintResult(run(Runtime(make_state({entity: self.module.checker(constraint)})), entity, known))

    def checkers(self, rng):
        decided = 0
        for clause in CLAUSES:
            entity = ID("checker")
            runtime = Runtime(make_state({entity: self.module.checker(clause)}))
            decide = lambda *v: ConstraintResult(run(runtime, entity, self.module.facts(*v)))  # noqa: B023, E731
            for value in VALUES:
                assert decide(value) is clause.evaluate(value), f"{clause} on {value!r}"
            for _ in range(12):
                many = [rng.choice(VALUES) for _ in range(rng.randrange(2, 7))]
                results, got = {clause.evaluate(v) for v in many}, decide(*many)
                assert got is UNK or results == {got}, f"{clause} on {many}: {got}"
                decided += got is not UNK
        return f"{len(CLAUSES)} clauses, {decided} decided on several values"

    def complete(self, program, claims):
        """One claim for each clause and operation, each with the fields it needs."""
        wanted = Counter()
        for name, (_, body) in program.functions.items():
            contract = program.contracts.get(name)
            if contract and contract.guarantees is not None:
                wanted[name, (), "guarantees", None] += 1
            for path, node in walk(body):
                if node[0] in OPERATIONS:
                    wanted[name, path, "operation", None] += 1
                if node[0] == "call" and node[1] in program.contracts:
                    wanted.update((name, path, "requires", p) for p in program.contracts[node[1]].requires)
        assert Counter(map(key, claims)) == wanted, "claims do not match the clauses and operations"
        for claim in claims:
            assert (claim.missing is not None) == (claim.verdict is UNK), f"missing fact of {claim}"
            assert claim.fixer == ("caller" if claim.role == "requires" else "function")
            assert claim.contract == self.owner(program, claim), claim

    @staticmethod
    def owner(program, claim):
        if claim.role != "requires":
            return claim.function
        node = program.functions[claim.function][1]
        for at in claim.node:
            node = node[at]
        return node[1]

    def oracle(self, rng):
        """The interpreter agrees with the hosted machine where no contract is involved."""
        runs = 0
        for _ in range(250):
            made = Random(rng).program(self.module)
            program = self.module.Program(made.functions, {})
            entities = {}
            for name, (params, body) in program.functions.items():
                entities[ID(name)] = Function(params, body)
                entities[ID(f"{name}.links")] = links(ID(name), f=ID("f"), g=ID("g"))
            runtime = Runtime(make_state(entities))
            for args in allowed(program, "main", rng, 4):
                try:
                    mine = exact(Interpreter(program).call("main", args))
                except Failed:
                    mine = None
                except (Exhausted, RecursionError):
                    continue
                try:
                    hosted = exact(run(runtime, ID("main"), *args))
                except LanguageError:
                    hosted = None
                assert mine == hosted, f"main{args} differs from the hosted machine in {program.functions}"
                runs += 1
        return f"{runs} runs"

    def monotone(self, program):
        reports = [self.module.check(program, level) for level in self.module.LEVELS]
        for claims in reports:
            self.complete(program, claims)
        for low, high in zip(reports, reports[1:]):
            after = {key(c): c.verdict for c in high}
            for claim in low:
                assert claim.verdict is UNK or after[key(claim)] is claim.verdict, f"a higher level lost {claim}"
        return reports

    def useful(self):
        for text, contracts, wanted, verdicts in CASES:
            program = small(self.module, text, contracts)
            for level, claims, verdict in zip(self.module.LEVELS, self.monotone(program), verdicts, strict=True):
                got = pick(program, claims, *wanted).verdict
                assert got is verdict, f"{level}: {got}, expected {verdict} for {wanted} in\n{text}"
        return f"{len(CASES)} programs at {len(self.module.LEVELS)} levels"

    def settled(self, program, claims):
        """Adding a missing constraint settles its claim. Returns how often that was asked."""
        count = 0
        for claim in claims:
            if claim.missing and claim.missing[0] == "parameter":
                _, name, constraint = claim.missing
                assert any(constraint.evaluate(v) is SAT for v in WIDE), f"nothing can meet the missing fact of {claim}"
                contract = program.contracts.get(claim.function) or self.module.Contract({}, None)
                requires = contract.requires
                more = AllOf(requires[name], constraint) if name in requires else constraint
                changed = self.module.Program(program.functions, program.contracts | {
                    claim.function: self.module.Contract({**requires, name: more}, contract.guarantees)})
                after = {key(c): c.verdict for c in self.module.check(changed)}
                assert after[key(claim)] is SAT, f"the missing fact does not settle {claim}"
                count += 1
        return count

    def random_programs(self, rng, count=400):
        totals, runs, failures, asked, blind = Counter(), 0, 0, 0, 0
        for number in range(count):
            program = Random(rng).program(self.module)
            reports = self.monotone(program)
            asked += self.settled(program, reports[-1]) if number % 8 == 0 else 0
            totals.update(tally(reports[-1]))
            for name in program.functions:
                for args in allowed(program, name, rng, 12):
                    for claims in reports:
                        wrong, failed, _ = contradictions(program, claims, name, args)
                        assert not wrong, f"{name}{args} contradicts {wrong} in {program}"
                    runs, failures = runs + 1, failures + bool(failed)
                    # The comparison itself must notice a checker that says Satisfied too often.
                    blind += bool(failed) and not contradictions(program, [
                        self.always(c) for c in reports[-1]], name, args)[0]
        assert failures > runs / 20 and not blind, f"{failures} failures in {runs} runs, {blind} unnoticed"
        assert totals["satisfied"] and totals["violated"] and totals["unknown"] and asked, dict(totals)
        return f"{runs} runs, {failures} reached a failure, claims {dict(totals)}, {asked} missing facts added"

    @staticmethod
    def always(claim):
        return type("Claim", (), {"function": claim.function, "node": claim.node, "role": claim.role,
                                  "parameter": claim.parameter, "verdict": SAT})()

    def compiler_runs(self, rng):
        program = compiler(self.module)
        reports = self.monotone(program)
        node, seen, runs = lambda: rng.choice((*VALUES, ("lit", 1), ("arg", "x"))), set(), 0
        ops = sorted({n[1] for _, n in walk(program.functions["lower_op"][1])
                      if n[0] == "lit" and type(n[1]) is str} | {"zzz"})
        for op in ops:
            for size in range(9):
                for _ in range(6):
                    e = (op, *(node() if rng.random() < .5 else tuple(node() for _ in range(rng.randrange(4)))
                               for _ in range(size)))
                    e = ("label", "l", e) if rng.random() < .1 else e
                    for name, args in (("compile_node", ((e, "extra"),)), ("lower_op", (e, rng.choice((0, 1))))):
                        for claims in reports:
                            wrong, failed, passed = contradictions(program, claims, name, args)
                            assert not wrong, f"{name}{args} contradicts {wrong}"
                        seen |= passed | ({failed} if failed else set())
                        runs += 1
        for bad in VALUES:
            for name in NAMES:
                params = program.functions[name][0]
                args = tuple(bad if rng.random() < .5 else rng.choice(VALUES) for _ in params)
                try:
                    wrong = contradictions(program, reports[-1], name, args)[0]
                except ValueError:
                    continue
                assert not wrong, f"{name}{args} contradicts {wrong}"
        self.settled(program, reports[-1])
        return f"{runs} runs reached {len(seen)} of {len(reports[-1])} claims"

    def compiler_report(self):
        program, lines = compiler(self.module), []
        for level in self.module.LEVELS:
            claims = self.module.check(program, level)
            clauses = [c for c in claims if c.role != "operation"]
            lines.append(f"\n  {level:9} clauses {tally(clauses)}"
                         f"  operations {tally([c for c in claims if c.role == 'operation'])}")
        for claim in clauses:
            if claim.verdict is not SAT:
                lines.append(f"\n    {claim.function}{claim.node} {claim.contract}.{claim.parameter} "
                             f"{claim.verdict.value}: {claim.missing}")
        return "".join(lines)

    def errors(self):
        text = ("fn take(items, count):\n    items\n\nfn size(n):\n    \"many\"\n\n"
                "fn main(row, n):\n    let a = take(row, 0 - 1)\n    let b = take(\"row\", n)\n    take(row, n)\n")
        contracts = {"take": ({"items": TUPLE, "count": NATURAL}, None), "size": ({}, INT),
                     "main": ({"row": TUPLE, "n": INT}, None)}
        program = small(self.module, text, contracts)
        claims = {key(c): c for c in self.module.check(program)}
        first, second, last = (2,), (3, 2), (3, 3)
        wanted = {("main", first, "requires", "count"): (VIO, "caller", "take"),
                  ("main", second, "requires", "items"): (VIO, "caller", "take"),
                  ("size", (), "guarantees", None): (VIO, "function", "size"),
                  ("main", last, "requires", "count"): (UNK, "caller", "take")}
        for where, (verdict, fixer, owner) in wanted.items():
            claim = claims[where]
            assert claim.verdict is verdict, f"{where} is {claim.verdict}"
            told = self.module.explain(claim)
            assert list(told) == sorted(told) and all(type(pair) is tuple and len(pair) == 2 for pair in told)
            canonicalize(told)
            told = dict(told)
            assert told["must_fix"] == fixer and told["contract"] == owner, told
            assert told["where"] == (where[0], where[1]) and told["clause"] == where[2], told
            assert told["parameter"] == where[3] and told["constraint"] == claim.constraint, told
            assert told["result"] == verdict.value, told
            assert ("failed" in told, "missing" in told) == (verdict is VIO, verdict is UNK), told
        assert claims["main", last, "requires", "count"].missing[:2] == ("parameter", "n")
        others = [c for where, c in claims.items() if where not in wanted and c.verdict is not SAT]
        assert not others or all(c.function == "main" and c.node == second for c in others), others
        # An example is real or absent.
        found = 0
        for index, (text, contracts, wanted, verdicts) in enumerate(CASES):
            program = small(self.module, text, contracts)
            claim = pick(program, self.module.check(program), *wanted)
            args = self.module.example(program, claim)
            if args is not None:
                assert claim.verdict is not SAT, "an example for a satisfied claim"
                assert contradictions(program, [claim, *self.module.check(program)], claim.function, args)[1] == key(
                    claim), f"{args} does not reach the failure of {claim}"
                found += 1
        assert found >= 3, f"only {found} examples"
        return f"{found} failing inputs shown"

    def weakened(self):
        old = compiler(self.module)
        weaker = self.module.Program(old.functions, old.contracts | {
            "seq_code": self.module.Contract(old.contracts["seq_code"].requires, None)})
        done = self.module.review(old, weaker)
        assert done.checked == {"seq_code", "lower_op"}, f"checked {sorted(done.checked)}"
        # What was Unknown before does not count, and ``lower_op`` appends to the result anyway.
        assert not done.refused, done.refused
        chain = small(self.module, "fn a(n):\n    b(n)\n\nfn b(n):\n    c(n)\n\nfn c(n):\n    1\n\nfn d(n):\n    n\n", {
            "a": ({}, INT), "b": ({}, INT), "c": ({}, INT)})
        loose = self.module.Program(chain.functions, chain.contracts | {"c": self.module.Contract({}, None)})
        done = self.module.review(chain, loose)
        assert done.checked == {"b", "c"}, f"checked {sorted(done.checked)}"
        assert [key(c) for c in done.refused] == [("b", (), "guarantees", None)], done.refused
        asked = self.module.Program(chain.functions, chain.contracts | {"c": self.module.Contract({"n": INT}, INT)})
        done = self.module.review(chain, asked)
        assert [key(c) for c in done.refused] == [("b", (), "requires", "n")], done.refused
        same = self.module.review(chain, chain)
        assert not same.checked and not same.refused, "an unchanged program was checked"
        easier = self.module.Program(chain.functions, chain.contracts | {"c": self.module.Contract({}, OneOf(1))})
        assert not self.module.review(chain, easier).refused, "a stronger guarantee was refused"

    def running(self):
        text = "fn g(n):\n    {}\n\nfn arithmetic(n):\n    let before = g(n)\n    {}\n"
        before, after = (text.format("n + 1", "g(n) + 1"), text.format("(n, \"text\")", "len(g(n))"))
        natural = {"arithmetic": ({"n": INT}, INT)}
        old = small(self.module, before, natural | {"g": ({"n": INT}, INT)})
        new = small(self.module, after, natural | {"g": ({"n": INT}, SOME)})
        assert not [c for c in self.module.check(new) if c.role != "operation" and c.verdict is not SAT]
        assert not self.module.review(old, new).refused, "nothing is running"
        assert self.module.review(old, new, live={"g"}).refused == (), "g itself makes no call"
        states = [load(parse(source)) for source in (before, after)]
        runtime = Runtime(states[0])
        frame = runtime.enter(ID("arithmetic"))
        active = runtime.active
        for _ in range(2):
            try:
                self.module.update(runtime, old, new, states[1])
            except self.module.Refused as refusal:
                lost = {(c.function, c.role) for c in refusal.claims}
                assert ("arithmetic", "operation") in lost, refusal.claims
            else:
                raise AssertionError("the update was accepted while its old caller runs")
            assert runtime.active is active and runtime.previous is None, "a refusal changed the runtime"
        assert run(runtime, ID("arithmetic"), 5) == 7
        frame.release()
        self.module.update(runtime, old, new, states[1])
        assert runtime.active is not active and run(runtime, ID("arithmetic"), 5) == 2
        # The same update without the check.
        body = ("fn g(n):\n    n + 1\n\nfn arithmetic(n):\n"
                "    let done = activate(g = fn(n): (n, \"text\"))\n    g(n) + 1\n")
        try:
            run(Runtime(load(parse(body))), ID("arithmetic"), 5, may_activate=True)
        except LanguageError:
            return "refused twice, then accepted; without the check the caller fails"
        raise AssertionError("the unchecked update did not fail")

    def solved(self, rng):
        def verdicts(program, **options):
            return [(key(c), c.verdict) for c in self.module.check(program, **options)]
        cache, notes = self.module.Solved(), []
        program = compiler(self.module)
        plain = verdicts(program)
        for _ in range(2):
            assert verdicts(program, solved=cache) == plain, "the map changed a verdict"
            notes.append((cache.hits, cache.misses, cache.stronger))
        assert notes[1][1] == notes[0][1] and notes[1][0] > notes[0][0], f"the second pass missed: {notes}"
        for _ in range(60):
            made = Random(rng).program(self.module)
            assert verdicts(made, solved=cache) == verdicts(made), "the map changed a verdict"
        cache = self.module.Solved()
        starved = self.module.check(program, solved=cache, budget=0)
        assert all(c.verdict is UNK and c.missing == ("budget",) for c in starved if c.role != "operation")
        assert verdicts(program, solved=cache) == plain, "an exhausted budget was remembered"
        return f"first pass (hits, misses, stronger) {notes[0]}, second {notes[1]}"


def main():
    parser = argparse.ArgumentParser(description="GH-282 contracts acceptance")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--module", default="experiments.contracts", help=argparse.SUPPRESS)
    options = parser.parse_args()
    seed = secrets.randbits(32) if options.seed is None else options.seed
    print(f"seed {seed}", flush=True)
    rng, test = random.Random(seed), Acceptance(import_module(options.module), options.report)
    test.step("2 interpreter", lambda: test.oracle(rng))
    test.step("1 checkers", lambda: test.checkers(rng))
    test.step("3 usefulness", test.useful)
    test.step("2 random programs", lambda: test.random_programs(rng))
    test.step("2 compiler", lambda: test.compiler_runs(rng))
    test.step("4 compiler report", test.compiler_report)
    test.step("5 errors", test.errors)
    test.step("6 weakened guarantee", test.weakened)
    test.step("7 running caller", test.running)
    test.step("8 solved results", lambda: test.solved(rng))
    if test.failed:
        raise SystemExit(f"GH-282 contracts: FAILED {test.failed}")
    print("GH-282 contracts: criteria 1 to 8 passed")


if __name__ == "__main__":
    sys.exit(main())
