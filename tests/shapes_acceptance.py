"""GH-290 frozen acceptance: python3 -B -m tests.shapes_acceptance [--seed N] [--programs N] [--report]

The interface of tests/contracts_acceptance.py (GH-282) still holds. In addition
``experiments/shapes.py`` provides constraints that ``evaluate`` like the others:

    Part(at, constraint)      a tuple that has the part ``at``, which meets the constraint
    Rest(start, constraint)   a tuple whose parts from ``start`` on all meet it
    Named(name)               meets the definition of ``name``; UNKNOWN until bound

and ``experiments/contracts.py``

    Program(functions, contracts, types={name: Constraint})
        Binds each Named in ``types`` and ``contracts`` to its definition in ``types``.
        A Named that is bound already, as in the contracts of another program, stays
        as it is. ValueError if a name is missing or contains itself outside a part.
    checked(constraint, facts(*values)) -> ConstraintResult of the generated checker
    check(..) also gives a claim with role "covers" for each node
        ("raise", ("lit", "no such shape"), subject): SATISFIED if it cannot be reached,
        otherwise VIOLATED, where ``part`` is a sorted tuple of the first parts that the
        subject can have, or None if they are not known
    check(.., search=False) names no constraint that would settle a claim, which saves most of the time
    review(old, new, live) treats "covers" like the clauses, not like an operation
"""
import argparse
import random
import secrets
import sys
import time
from collections import Counter
from importlib import import_module

from shear import AllOf, AnyOf, ConstraintResult, EntityID as ID, IsKind, Length, OneOf
from shear.canonical import canonical_serialize, canonicalize
from shear.examples.compiler_source import compiler_entities  # noqa: F401  (the checked program)
from tests import native_compiler_acceptance as native
from tests.contracts_acceptance import (INT, NATURAL, NONE, SAT, SOME, STR, TUPLE, UNK, VIO, Exhausted, Failed,
                                        Interpreter, compiler, key, walk)

ANY = None
OTHER_SHAPE = "no such shape"


def lit(value):
    return "lit", value


def arg(name):
    return "arg", name


def item(node, at):
    return "item", node, lit(at)


def is_tag(node, tag):
    return "eq", node, lit(tag)


def unmatched(node):
    return "raise", lit(OTHER_SHAPE), node


# -- types as tables -----------------------------------------------------------
# A type is a list of (first part, fields, rest). A field is ANY, a constraint, the name
# of a type, or a tuple of those that means any one of them. ``rest`` is None if no part
# may follow the fields, or (field,) if any number may.

CHILD, ENTITY = "Child", IsKind("entity_id")
EXPR = {
    "lit": [ANY], "arg": [ANY], "eq": [CHILD] * 2, "if": [CHILD] * 3, "seq": ([], CHILD), "call": ([ANY], CHILD),
    "tuple": ([], CHILD), "inspect": [CHILD], "record": [CHILD] * 2, "len": [CHILD], "item": [CHILD] * 2,
    "slice": [CHILD] * 3, "concat": [CHILD] * 2, "let": [ANY, CHILD, CHILD], "ref": ([ANY], ANY),
    "closure": [TUPLE, TUPLE, CHILD], "apply": ([CHILD], CHILD), "applyv": [CHILD] * 2, "linksof": ([ANY], ANY),
    "read": [ANY], "write": [ANY, CHILD], "code": ([ANY], ANY), "raise": [CHILD] * 2, "label": [ANY, "Expr"],
    "quote": ([ANY], CHILD), "unquote": [CHILD], "function": [CHILD] * 2, "activate": [TUPLE] * 3,
    "trial": [TUPLE, TUPLE, ANY, ANY, TUPLE, TUPLE], "invalid": [ANY], "add": [CHILD] * 2, "sub": [CHILD] * 2,
    "mul": [CHILD] * 2, "lt": [CHILD] * 2}
COMPILER_TYPES = {
    "Expr": [(tag, *((shape, None) if type(shape) is list else (shape[0], (shape[1],)))) for tag, shape in EXPR.items()]
    + [("catch", [CHILD], None), ("catch", [CHILD, ANY], None)],
    CHILD: (ENTITY, "Expr")}


def fits(types, field, value):
    """Whether ``value`` meets a field, read from the tables without the module's constraints."""
    if field is ANY:
        return True
    if type(field) is str:
        return fits(types, types[field], value)
    if type(field) is tuple:
        return any(fits(types, one, value) for one in field)
    if type(field) is not list:
        return field.evaluate(value) is SAT
    return any(
        type(value) is tuple and value and type(value[0]) is type(tag) and value[0] == tag
        and (len(value) == 1 + len(fields) if rest is None else len(value) > len(fields))
        and all(fits(types, one, part) for one, part in zip(fields, value[1:]))
        and (rest is None or all(fits(types, rest[0], part) for part in value[1 + len(fields):]))
        for tag, fields, rest in field)


def as_constraint(shapes, field):
    """The same field as a constraint of the module, or None for ANY."""
    if field is ANY:
        return None
    if type(field) is str:
        return shapes.Named(field)
    if type(field) is tuple:
        return AnyOf(*(as_constraint(shapes, one) for one in field))
    if type(field) is not list:
        return field
    made = []
    for tag, fields, rest in field:
        size = 1 + len(fields)
        parts = [TUPLE, Length(size, size if rest is None else None), shapes.Part(0, OneOf(tag))]
        parts += [shapes.Part(at, as_constraint(shapes, one)) for at, one in enumerate(fields, 1) if one is not ANY]
        if rest is not None and rest[0] is not ANY:
            parts.append(shapes.Rest(size, as_constraint(shapes, rest[0])))
        made.append(AllOf(*parts))
    return AnyOf(*made)


# -- running -------------------------------------------------------------------

class Machine(Interpreter):
    """The frozen interpreter, which also stops at "no such shape"."""

    def run(self, name, node, path, scope):
        if node[0] == "raise":
            self.run(name, node[2], (*path, 2), scope)
            raise Failed(name, path, "covers", None)
        return super().run(name, node, path, scope)


def outcome(machine, entry, args):
    try:
        machine.call(entry, args)
    except Failed as failure:
        return failure.args
    except (Exhausted, RecursionError):
        pass
    return None


def refuted(program, claims, entry, args, **options):
    """Claims that one run refutes, and the key of the failure it reached."""
    verdicts, machine = {key(c): c.verdict for c in claims}, Machine(program, **options)
    failed = outcome(machine, entry, args)
    wrong = [where for where in machine.passed if verdicts[where] is VIO]
    return wrong + ([failed] if failed and verdicts[failed] is SAT else []), failed


# -- generated types, values and programs --------------------------------------

TAGS = "a", "b", "c", "d"


class Typed:
    """Three functions over the random types T and U, mostly used as their types ask."""

    def __init__(self, rng, depth=3):
        self.rng, self.depth = rng, depth
        self.types = {name: self.type() for name in "TU"}
        self.params = {name: {p: rng.choice(("T", "T", "U", INT)) for p in "xyz"[:rng.randrange(1, 4)]}
                       for name in ("main", "f", "g")}
        self.result = {name: rng.choice(("T", "T", "U", INT, ANY)) for name in self.params}
        self.functions = {name: self.function(name) for name in self.params}

    def chance(self, share):
        return self.rng.random() < share

    def field(self):
        return self.rng.choice((INT, INT, NATURAL, STR, TUPLE, "T", "T", "U", ANY, (INT, "T"), (NONE, STR), ("T", "U"),
                                ("T", TUPLE)))

    def shape(self, tag):
        rest = (self.field(),) if self.chance(.2) else None
        return tag, [self.field() for _ in range(self.rng.randrange(4))], rest

    def type(self):
        shapes = [self.shape(tag) for tag in self.rng.sample(TAGS, self.rng.randrange(1, 5))]
        if self.chance(.2):  # one name, two lengths
            shapes.append(self.shape(shapes[0][0]))
        return shapes + [("leaf", [INT], None)]

    # -- values

    def value(self, field, depth=3, types=None):
        """A value that meets ``field``."""
        rng, types = self.rng, types or self.types
        if field is ANY:
            field = rng.choice((INT, STR, TUPLE, NONE, "T"))
        if type(field) is str:
            field = types[field]
        if type(field) is tuple:
            return self.value(rng.choice(field), depth, types)
        if type(field) is list:
            tag, fields, rest = field[-1] if depth <= 0 else rng.choice(field)
            many = rng.randrange(3) if rest and depth > 0 else 0
            return tag, *(self.value(one, depth - 1, types) for one in (*fields, *(rest or ()) * many))
        pool = {INT: (-3, 0, 1, 2, 7), NATURAL: (0, 1, 2, 5), STR: ("", "a", "b", "long"), NONE: (None,),
                TUPLE: ((), (1,), ("a", 1), ("leaf", 2), (0, 1, 2))}
        return rng.choice(pool[field])

    def nearly(self, value):
        """The value with one mistake."""
        if type(value) is not tuple or not value or self.chance(.2):
            return self.rng.choice((None, 5, "a", (), ("a",), ("leaf",), True))
        at = self.rng.randrange(len(value))
        return self.rng.choice((value[:-1], (*value, 0), (*value[:at], self.nearly(value[at]), *value[at + 1:]),
                                ("d", *value[1:])))

    # -- expressions; ``scope`` maps names to fields

    def leaf(self, scope, want):
        names = [name for name, field in scope.items() if self.same(field, want)]
        if names and self.chance(.8):
            return arg(self.rng.choice(names))
        if self.chance(.1):
            return arg(self.rng.choice([*scope]))
        return lit(self.value(want, 1) if self.chance(.9) else self.nearly(self.value(want, 1)))

    @staticmethod
    def same(field, want):
        return field is not ANY and (field is want or type(field) is str and field == want)

    def test(self, scope):
        rng = self.rng
        x, y = arg(rng.choice([*scope])), arg(rng.choice([*scope]))
        guard = "eq", ("len", x), lit(rng.randrange(1, 5))
        return rng.choice((guard, guard, ("lt", ("len", x), lit(rng.randrange(5))), ("eq", x, y),
                           is_tag(item(x, 0), rng.choice(TAGS)), ("eq", item(x, 0), item(y, 0)),
                           ("eq", x, lit(self.value("T", 1))), ("eq", item(x, 1), lit(rng.randrange(3))),
                           ("if", is_tag(item(x, 0), rng.choice(TAGS)), lit(True), is_tag(item(x, 0), "leaf"))))

    def match(self, scope, depth, want):
        """An ``if`` chain over the shapes of a typed variable, sometimes with a mistake."""
        rng = self.rng
        names = [name for name, field in scope.items() if type(field) is str]
        if not names:
            return self.make(scope, depth - 1, want)
        name = rng.choice(names)
        shapes, x = [*self.types[scope[name]]], arg(name)
        rng.shuffle(shapes)
        if self.chance(.15):
            shapes.pop()
        linked = self.chance(.6)
        first = arg("op") if linked else item(x, 0)
        inner = {k: v for k, v in scope.items() if k != "op"} | ({"op": STR} if linked and name != "op" else {})
        body = unmatched(x) if self.chance(.75) else self.make(inner, depth - 1, want)
        for tag, fields, rest in shapes:
            held, reads = dict(inner), []
            for at, field in enumerate((*fields, *(rest or ())), 1):
                if self.chance(.6):
                    if self.chance(.08):
                        at += 1
                    held[f"p{at}"] = field
                    reads.append((f"p{at}", item(x, at)))
            branch = self.make(held, depth - 1, want)
            for bound, read in reversed(reads):
                branch = "let", bound, read, branch
            body = "if", is_tag(first, "typo" if self.chance(.03) else tag), branch, body
        return ("let", "op", item(x, 0), body) if linked else body

    def build(self, scope, depth, want):
        tag, fields, rest = self.rng.choice(self.types[want])
        many = self.rng.randrange(3) if rest else 0
        parts = [self.make(scope, depth - 2, one) for one in (*fields, *(rest or ()) * many)]
        if parts and self.chance(.05):
            parts.pop()
        cut = self.rng.randrange(len(parts) + 1)
        if self.chance(.2):
            return "concat", ("tuple", lit(tag), *parts[:cut]), ("tuple", *parts[cut:])
        return "tuple", lit(tag), *parts

    def make(self, scope, depth, want):
        rng = self.rng
        if type(want) is tuple:
            want = rng.choice(want)
        if depth <= 0 or self.chance(.1):
            return self.leaf(scope, want)
        pick = rng.randrange(12)
        if pick < 4:
            return self.match(scope, depth, want)
        if pick < 6:
            return "if", self.test(scope), self.make(scope, depth - 1, want), self.make(scope, depth - 1, want)
        if pick < 8:
            name, field = rng.choice(("x", "v", "w")), rng.choice(("T", "U", INT, self.field()))
            return "let", name, self.make(scope, depth - 2, field), self.make(scope | {name: field}, depth - 1, want)
        if pick < 10:
            name = rng.choice([n for n in self.params if self.same(self.result[n], want)] or [*self.params])
            return "call", name, *(self.make(scope, depth - 2, field) for field in self.params[name].values())
        if type(want) is str:
            return self.build(scope, depth, want)
        if want in (INT, NATURAL):
            return rng.choice((("len", self.leaf(scope, "T")), ("add", self.leaf(scope, INT), lit(1)),
                               item(self.leaf(scope, "T"), rng.randrange(1, 4))))
        if want is ANY or want == TUPLE:
            return "tuple", *(self.leaf(scope, rng.choice((INT, "T", "U"))) for _ in range(rng.randrange(3)))
        return self.leaf(scope, want)

    def function(self, name):
        make = self.match if self.chance(.7) else self.make
        typed = [other for other in ("f", "g") if type(self.result[other]) is str]
        if name == "main" and typed and self.chance(.7):  # match on what a call returns
            other = self.rng.choice(typed)
            scope = dict(self.params[name])
            call = "call", other, *(self.leaf(scope, field) for field in self.params[other].values())
            return tuple(scope), ("let", "r", call, self.match({"r": self.result[other]}, self.depth, self.result[name]))
        return tuple(self.params[name]), make(dict(self.params[name]), self.depth, self.result[name])

    def program(self, module, shapes):
        def clause(field):
            return as_constraint(shapes, field)
        contracts = {name: module.Contract({p: clause(field) for p, field in params.items()}, clause(self.result[name]))
                     for name, params in self.params.items()}
        return module.Program(self.functions, contracts, {name: clause(t) for name, t in self.types.items()})

    def arguments(self, name, count, types=None):
        """Arguments that meet the types, some of them made from a mistake that happens to fit."""
        types, made = types or self.types, []
        for _ in range(count):
            args = []
            for field in self.params[name].values():
                value = self.value(field, 3, types)
                other = self.nearly(value) if self.chance(.3) else value
                args.append(other if fits(types, field, other) else value)
            made.append(tuple(args))
        return made

    # -- updates

    def updated(self):
        """A copy with a changed type and perhaps a changed function."""
        rng, new = self.rng, object.__new__(Typed)
        new.__dict__.update(self.__dict__)
        name, new.types = rng.choice("TTU"), dict(self.types)
        shapes = [*self.types[name]]
        change = rng.randrange(5)
        if change < 2:
            shapes.insert(0, self.shape(rng.choice(("e", *TAGS))))
        elif change == 2 and len(shapes) > 1:
            shapes.pop(0)
        elif change == 3:
            tag, fields, rest = shapes[0]
            shapes[0] = tag, [*fields, self.field()], rest
        new.types[name] = shapes
        new.functions = dict(self.functions)
        for changed in rng.sample(("f", "g"), rng.randrange(1, 3)):
            new.functions[changed] = new.function(changed)
        return new


class Switching(Machine):
    """Runs the old ``main``, whose calls meet the new program after the first ``count``."""

    def __init__(self, old, new, count):
        super().__init__(old)
        self.new, self.count = new, count

    def call(self, name, args, where=None):
        if where is None:
            return super().call(name, args, where)
        self.count -= 1
        other = Machine(self.program if self.count >= 0 else self.new, fuel=min(self.fuel, 1500))
        for parameter, constraint in other.program.contracts[name].requires.items():
            value = args[other.program.functions[name][0].index(parameter)]
            self.meets((*where, "requires", parameter), constraint, value)
        try:
            return other.call(name, args)
        except Failed:  # the callee's own failure says nothing about ``main``
            raise Exhausted from None


# -- small programs ------------------------------------------------------------

LIST = {"T": [("end", [], None), ("node", [INT, "T"], None)]}
TREE = {"T": [("leaf", [INT], None), ("node", ["T", "T"], None), ("many", [STR], ("T",))]}
BOTH = {"T": [("leaf", [INT], None), ("node", [("T", "U")], None)], "U": [("end", [], None), ("up", ["T"], None)]}
LOOSE = {"T": [("leaf", [INT], None), ("node", [("T", TUPLE)], None)]}
OPEN = {"T": [("one", [INT], None), ("one", [INT, STR], None), ("two", [("T", NONE)], None)]}
x, op = arg("x"), arg("op")


def wide(text):
    """A type of 60 shapes whose only field is an integer, except for one."""
    return {"T": [(f"t{at:02}", [STR if text == f"t{at:02}" else INT], None) for at in range(60)]}


def many(count, *fields):
    """Recursive types T and U of ``count`` shapes, whose fields take turns."""
    return {name: [("end", [], None)] + [(f"{name}{at:02}", [fields[at % len(fields)]], None) for at in range(count)]
            for name in "TU"}


def chain(node, *branches, last=None):
    body = unmatched(x) if last is None else last
    for tag, branch in reversed(branches):
        body = "if", is_tag(node, tag), branch, body
    return body


def tagged(*branches, **last):
    return "let", "op", item(x, 0), chain(op, *branches, **last)


SUM = ("add", item(x, 1), ("call", "main", item(x, 2)))
# Label, types, the field of x, body of main(x), its guarantee, role and node of the claim, verdict, part.
CASES = (
    ("read behind a name", LIST, "T", tagged(("node", item(x, 2)), ("end", lit(0))), ANY, "operation", (3, 2), SAT, 0),
    ("read behind a direct test", LIST, "T", chain(item(x, 0), ("node", item(x, 2)), ("end", lit(0))), ANY,
     "operation", (2,), SAT, 0),
    ("a part has its type", LIST, "T", tagged(("node", SUM), ("end", lit(0))), INT, "operation", (3, 2), SAT, 0),
    ("a part is a child", LIST, "T", tagged(("node", SUM), ("end", lit(0))), INT, "requires", (3, 2, 2), SAT, 0),
    ("one part too many", LIST, "T", tagged(("node", item(x, 3)), ("end", lit(0))), ANY, "operation", (3, 2), VIO, 0),
    ("a part of the other shape", LIST, "T", tagged(("end", item(x, 1)), ("node", lit(0))), ANY,
     "operation", (3, 2), VIO, 0),
    ("the last shape needs no test", LIST, "T", tagged(("end", lit(0)), last=item(x, 1)), ANY,
     "operation", (3, 3), SAT, 0),
    ("before any test", LIST, "T", item(x, 1), ANY, "operation", (), UNK, 0),
    ("all shapes", LIST, "T", tagged(("node", lit(1)), ("end", lit(0))), ANY, "covers", (3, 3, 3), SAT, None),
    ("a shape is missing", LIST, "T", tagged(("node", lit(1))), ANY, "covers", (3, 3), VIO, ("end",)),
    ("two are missing", TREE, "T", tagged(("leaf", lit(1))), ANY, "covers", (3, 3), VIO, ("many", "node")),
    ("a misspelled branch", LIST, "T", tagged(("node", lit(1)), ("edn", lit(0))), ANY,
     "covers", (3, 3, 3), VIO, ("end",)),
    ("two shapes by length", OPEN, "T", tagged(("one", ("if", ("eq", ("len", x), lit(2)), lit(0), item(x, 2))),
                                               ("two", lit(0))), ANY, "operation", (3, 2, 3), SAT, 0),
    ("two shapes, undecided", OPEN, "T", tagged(("one", item(x, 2)), ("two", lit(0))), ANY,
     "operation", (3, 2), UNK, 0),
    ("a part of a part", LIST, "T", tagged(("node", ("let", "x", item(x, 2), tagged(("node", item(x, 1)),
                                                                                    last=lit(0)))),
                                           ("end", lit(0))), ANY, "operation", (3, 2, 3, 3, 2), SAT, 0),
    ("built as its type", TREE, "T", ("tuple", lit("node"), x, ("tuple", lit("leaf"), lit(3))), "T",
     "guarantees", (), SAT, 0),
    ("joined as its type", TREE, "T", ("concat", ("tuple", lit("many"), lit("s")), ("tuple", x, x)), "T",
     "guarantees", (), SAT, 0),
    ("joined in order", LIST, "T", ("concat", ("tuple", lit("node")), ("tuple", lit(3), x)), "T",
     "guarantees", (), SAT, 0),
    ("joined out of order", LIST, "T", ("concat", ("tuple", lit("node")), ("tuple", x, lit(3))), "T",
     "guarantees", (), VIO, 0),
    ("a part after an open end", TREE, "T", tagged(("many", ("concat", x, ("tuple", lit(("leaf", 5))))), last=x), "T",
     "guarantees", (), SAT, 0),
    ("a wrong part after an open end", TREE, "T", tagged(("many", ("concat", x, ("tuple", lit(5)))), last=x), "T",
     "guarantees", (), UNK, 0),
    ("one of 60 shapes has a text, the first", wide("t00"), "T", ("add", item(x, 1), lit(1)), ANY,
     "operation", (), UNK, 0),
    ("one of 60 shapes has a text, the last", wide("t59"), "T", ("add", item(x, 1), lit(1)), ANY,
     "operation", (), UNK, 0),
    ("built with a wrong part", TREE, "T", ("tuple", lit("node"), x, lit(3)), "T", "guarantees", (), VIO, 0),
    ("built too short", TREE, "T", ("tuple", lit("node"), x), "T", "guarantees", (), VIO, 0),
    ("a literal of the type", TREE, "T", lit(("node", ("leaf", 1), ("many", "s", ("leaf", 2)))), "T",
     "guarantees", (), SAT, 0),
    ("one of two results", TREE, "T", ("if", ("eq", x, lit(0)), x, ("tuple", lit("leaf"), lit(1))), "T",
     "guarantees", (), SAT, 0),
    ("a union of types", BOTH, "T", tagged(("node", ("let", "y", item(x, 1), ("if", is_tag(item(arg("y"), 0), "up"),
                                            ("call", "main", item(arg("y"), 1)), lit(0)))), last=lit(0)), ANY,
     "requires", (3, 2, 3, 2), SAT, 0),
    ("too wide a union", BOTH, "T", tagged(("node", ("call", "main", item(x, 1))), last=lit(0)), ANY,
     "requires", (3, 2), UNK, 0),
    ("rebuilt with a union", BOTH, "T", tagged(("node", ("tuple", lit("node"), item(x, 1))), last=x), "T",
     "guarantees", (), SAT, 0),
    ("joined with a union", BOTH, "T", ("if", ("eq", ("len", x), lit(1)), lit(("leaf", 1)), x), "T",
     "guarantees", (), SAT, 0),
    ("itself or any tuple", LOOSE, "T", tagged(("node", item(x, 1)), last=lit(0)), ANY, "operation", (3, 2), SAT, 0),
    ("many shapes with other fields", many(60, "T", "U", ("T", "U"), TUPLE), "T", item(x, 0), ANY,
     "operation", (), SAT, 0),
    ("too many shapes together", many(30, "T", "U"), ("T", "U"), item(x, 0), ANY, "operation", (), SAT, 0),
    ("a part of too many shapes", many(30, "T", "U"), ("T", "U"), item(x, 1), ANY, "operation", (), UNK, 0),
    ("an optional child", OPEN, "T", tagged(("two", ("if", ("eq", item(x, 1), lit(None)), lit(0),
                                                    ("call", "main", item(x, 1)))), ("one", lit(0))), ANY,
     "requires", (3, 2, 3), SAT, 0),
    ("not an optional child", OPEN, "T", tagged(("two", ("call", "main", item(x, 1))), ("one", lit(0))), ANY,
     "requires", (3, 2), UNK, 0),
    ("a rest part", TREE, "T", tagged(("many", ("if", ("lt", lit(2), ("len", x)), ("call", "main", item(x, 2)),
                                                lit(0))), last=lit(0)), ANY, "requires", (3, 2, 2), SAT, 0))


def single(module, shapes, types, field, body, guarantee):
    made = {name: as_constraint(shapes, t) for name, t in types.items()}
    contract = module.Contract({"x": as_constraint(shapes, field)}, as_constraint(shapes, guarantee))
    return module.Program({"main": (("x",), body)}, {"main": contract}, made)


# -- the compiler --------------------------------------------------------------

def typed_compiler(module, shapes, functions=None):
    old = compiler(module)
    types = {name: as_constraint(shapes, t) for name, t in COMPILER_TYPES.items()}
    contracts = old.contracts | {
        "lower_op": module.Contract(old.contracts["lower_op"].requires | {"e": shapes.Named("Expr")}, SOME),
        "compile_node": module.Contract({"d": AllOf(SOME, shapes.Part(0, shapes.Named("Expr")))}, SOME)}
    return module.Program(old.functions | (functions or {}), contracts, types)


def branches_of(body):
    """The branches of ``lower_op`` by first part, and the path of the chain that tests them."""
    arithmetic, node, found = body[3][3][3], body[3][3][2], []
    while node[0] == "if" and node[1][:2] == ("eq", op):
        found.append((node[1][2][1], node[2]))
        node = node[3]
    return found + [(tag, arithmetic) for tag in ("add", "sub", "mul", "lt")]


def matched(body, without=None):
    """``lower_op`` as a chain over every shape that ends in "no such shape"."""
    last = unmatched(arg("e"))
    for tag, branch in reversed(branches_of(body)):
        if tag != without:
            last = "if", is_tag(op, tag), branch, last
    return "let", "op", body[2], ("let", "up", body[3][2], last)


# -- criteria ------------------------------------------------------------------

class Acceptance:
    def __init__(self, module, shapes, options):
        self.module, self.shapes, self.options, self.failed = module, shapes, options, []

    def step(self, label, action):
        begun = time.monotonic()
        try:
            note = action()
        except AssertionError as error:
            self.failed.append(label)
            print(f"FAIL {label}: {error}", flush=True)
        else:
            print(f"PASS {label} ({time.monotonic() - begun:.1f}s)" + (
                f": {note}" if self.options.report and note else ""), flush=True)

    def verdicts(self, program, **options):
        return {key(c): c for c in self.module.check(program, **options)}

    def constraints(self, rng):
        named, seen, decided = self.shapes.Named("T"), Counter(), 0
        assert named.evaluate(("leaf", 1)) is UNK, "an unbound name must be Unknown"
        for types in ({"T": self.shapes.Named("T")}, {"T": AnyOf(INT, self.shapes.Named("U")), "U": named},
                      {"T": self.shapes.Part(0, self.shapes.Named("V"))}):
            try:
                self.module.Program({}, {}, types)
            except ValueError:
                continue
            raise AssertionError(f"accepted {types}")
        for _ in range(12):
            made = Typed(rng)
            program = made.program(self.module, self.shapes)
            for name, params in made.params.items():
                for parameter, field in params.items():
                    clause = program.contracts[name].requires[parameter]
                    pool = []
                    for _ in range(12):
                        value = made.value(field)
                        pool += [value, made.nearly(value)]
                    truth = {}
                    for at, value in enumerate(pool):
                        want = SAT if fits(made.types, field, value) else VIO
                        assert clause.evaluate(value) is want, f"{field} on {value!r} in {made.types}"
                        truth[at] = want
                        seen[want] += 1
                    for at in rng.sample(range(len(pool)), 5):
                        got = self.module.checked(clause, self.module.facts(pool[at]))
                        assert got is truth[at], f"checker of {field} on {pool[at]!r}: {got} in {made.types}"
                    for _ in range(3):
                        some = rng.sample(range(len(pool)), rng.randrange(2, 5))
                        got = self.module.checked(clause, self.module.facts(*(pool[at] for at in some)))
                        assert got is UNK or {truth[at] for at in some} == {got}, (
                            f"checker of {field} on {[pool[at] for at in some]}: {got} in {made.types}")
                        decided += got is not UNK
        assert min(seen.values()) > 100 and decided > 10, (seen, decided)
        return f"{sum(seen.values())} values, {decided} decided on several values"

    def random_programs(self, rng):
        totals, runs, failures = Counter(), 0, 0
        for number in range(self.options.programs):
            made = Typed(rng)
            program = made.program(self.module, self.shapes)
            claims = self.module.check(program, search=False)
            wanted = {(name, path) for name, (_, body) in program.functions.items() for path, node in walk(body)
                      if node[0] == "raise"}
            assert {(c.function, c.node) for c in claims if c.role == "covers"} == wanted, "covers claims"
            totals.update((c.role, c.verdict.value) for c in claims)
            for name in program.functions:
                for args in made.arguments(name, 25):
                    wrong, failed = refuted(program, claims, name, args)
                    assert not wrong, (f"program {number}: {name}{args} refutes {wrong}\n  types {made.types}\n"
                                       f"  parameters {made.params}\n  results {made.result}\n"
                                       f"  functions {program.functions}")
                    runs, failures = runs + 1, failures + bool(failed)
        assert failures > runs / 50, f"{failures} failures in {runs} runs"
        for verdict in ConstraintResult:
            assert totals["operation", verdict.value], totals
            assert totals["requires", verdict.value] + totals["guarantees", verdict.value], totals
        assert totals["covers", "satisfied"] > 5 and totals["covers", "violated"] > 5, totals
        return f"{runs} runs, {failures} reached a failure, claims {dict(sorted(totals.items()))}"

    def useful(self):
        failed, part, rest = [], self.shapes.Part, self.shapes.Rest
        numbers = AllOf(TUPLE, rest(1, INT))  # one part or more may be absent
        optional = (("may lack the part", part(1, INT), UNK), ("has another part, if any", part(1, STR), VIO),
                    ("may have no wrong part", rest(1, STR), UNK), ("all parts", rest(1, INT), SAT),
                    ("all parts further on", rest(3, INT), SAT), ("wrong parts further on", rest(3, STR), UNK),
                    ("an unknown first part", part(0, INT), UNK))
        for label, types, field, body, guarantee, role, node, verdict, part in (
                *CASES, *((label, {}, numbers, x, clause, "guarantees", (), verdict, 0)
                          for label, clause, verdict in optional)):
            program = single(self.module, self.shapes, types, field, body, guarantee)
            found = [c for c in self.module.check(program) if (c.role, c.node) == (role, node)]
            assert len(found) == 1, f"{label}: {found}"
            if found[0].verdict is not verdict or role == "covers" and found[0].part != part:
                failed.append(f"{label}: {found[0].verdict.value} {found[0].part}, expected {verdict.value} {part}")
        assert not failed, "\n  ".join(failed)
        return f"{len(CASES) + len(optional)} programs"

    def descriptors(self):
        if not hasattr(self, "rows"):
            self.rows = [row[1] for row in native.seed_descriptors(native.compiler_source_state())]
        return self.rows

    def compiler(self, rng):
        plain, program = compiler(self.module), typed_compiler(self.module, self.shapes)
        assert program.functions == plain.functions, "the program must not change"
        before = [k for k, c in self.verdicts(plain).items() if c.verdict is UNK]
        operations = [k for k in before if k[0] == "lower_op" and k[2] == "operation"]
        clauses = [k for k in before if k[2] != "operation"]
        assert (len(operations), len(clauses)) == (67, 6), (len(operations), len(clauses))
        claims = self.verdicts(program)
        settled = [k for k in operations if claims[k].verdict is SAT]
        left = [k for k, c in claims.items() if c.verdict is not SAT]
        assert not [k for k, c in claims.items() if c.verdict is VIO], "a violated claim"
        assert not [k for k in clauses if claims[k].verdict is not SAT], "an undecided clause"
        assert len(settled) >= 64, f"{len(settled)} of {len(operations)}"
        expr, runs = program.contracts["lower_op"].requires["e"], 0
        for descriptor in self.descriptors():
            assert expr.evaluate(descriptor[0]) is SAT, f"{descriptor[0]} is not an Expr"
            wrong, failed = refuted(program, claims.values(), "compile_node", (descriptor,))
            assert not wrong and not failed, (descriptor, wrong, failed)
            runs += 1
        for _ in range(4000):
            tag = rng.choice([*EXPR, "catch", "nothing"])
            e, mode = native.expression(rng, tag), rng.randrange(2)
            try:
                canonical_serialize(canonicalize(e))
            except UnicodeEncodeError:
                continue
            want = fits(COMPILER_TYPES, "Expr", e)
            assert (expr.evaluate(e) is SAT) is want, e
            if want:
                wrong, _ = refuted(program, claims.values(), "lower_op", (e, mode))
                assert not wrong, f"lower_op{(e, mode)} refutes {wrong}"
                runs += 1
        return (f"{len(settled)} of 67 operations, 6 of 6 clauses, {runs} runs; left: "
                + ", ".join(f"{name}{path} {role}" for name, path, role, _ in left))

    def mistakes(self):
        body = compiler(self.module).functions["lower_op"][1]
        whole = self.verdicts(typed_compiler(self.module, self.shapes, {"lower_op": (("e", "mode"), matched(body))}))
        [covers] = [c for c in whole.values() if c.role == "covers"]
        assert covers.verdict is SAT, f"not covered: {covers.part}"
        undecided = [k for k, c in whole.items() if k[0] == "lower_op" and c.verdict is not SAT]
        assert not undecided, f"with a branch for every shape: {undecided}"
        tags = [tag for tag, _ in branches_of(body)]
        assert sorted(tags) == sorted([*EXPR, "catch"]), tags
        for tag in tags:
            changed = {"lower_op": (("e", "mode"), matched(body, tag))}
            found = self.module.check(typed_compiler(self.module, self.shapes, changed), only={"lower_op"})
            [covers] = [c for c in found if c.role == "covers"]
            assert (covers.verdict, covers.part) == (VIO, (tag,)), f"without {tag}: {covers.verdict} {covers.part}"
        found = 0
        for tag, shape in EXPR.items():
            if type(shape) is not list:  # any number of parts
                continue
            for extra, verdict in ((0, SAT), (1, VIO)):
                read = "let", "op", item(arg("e"), 0), (
                    "if", is_tag(op, tag), item(arg("e"), len(shape) + extra), lit(0))
                changed = {"lower_op": (("e", "mode"), read)}
                claims = self.verdicts(typed_compiler(self.module, self.shapes, changed), only={"lower_op"})
                got = claims["lower_op", (3, 2), "operation", None].verdict
                assert got is verdict, f"part {len(shape) + extra} of {tag}: {got}"
                found += verdict is VIO
        return f"{len(tags)} removed branches, {found} reads past the end"

    def updates(self, rng):
        module, shapes, fn = self.module, self.shapes, lambda *names: names
        grown = {"T": [*LIST["T"], ("skip", ["T"], None)]}
        total = tagged(("node", SUM[:2] + (("call", "size", item(x, 2)),)), ("end", lit(0)))
        full = tagged(("node", lit(1)), ("end", lit(0)), ("skip", lit(0)))
        both = tagged(("node", lit(1)), ("end", lit(0)))

        def made(types, size, extra=None, result="T"):
            t = {name: as_constraint(shapes, one) for name, one in types.items()}
            functions = {
                "make": (fn("n"), lit(("end",)) if extra is None else extra), "size": (fn("x"), size),
                "main": (fn("n"), ("let", "x", ("call", "make", arg("n")), total)),
                "pass": (fn("n"), ("call", "size", ("call", "make", arg("n"))))}
            typed = {"x": as_constraint(shapes, "T")}
            return module.Program(functions, {
                "make": module.Contract({}, as_constraint(shapes, result)), "size": module.Contract(typed, INT),
                "main": module.Contract({}, INT)}, t)

        def refused(old, new, live=()):
            return {(c.function, c.role) for c in module.review(old, new, live).refused}

        old, new = made(LIST, both), made(grown, full, lit(("skip", ("end",))))
        renewed = {"main": (fn("n"), lit(1))}
        replaced = module.Program(new.functions | renewed, new.contracts, {n: as_constraint(shapes, t)
                                                                           for n, t in grown.items()})
        assert ("size", "covers") in refused(old, made(grown, both)), "the new program misses a shape"
        assert ("main", "covers") in refused(old, new), "the unchanged main misses the new shape"
        assert not refused(old, replaced), f"nothing is running: {refused(old, replaced)}"
        assert ("main", "covers") in refused(old, replaced, {"main"}), "old main can meet the new shape"
        assert not refused(old, replaced, {"pass"}), f"passes it on: {refused(old, replaced, {'pass'})}"
        same = made(LIST, tagged(("end", lit(0)), ("node", lit(2))))
        assert not refused(old, same, {"main", "pass", "size"}), "the type did not change"
        assert not refused(old, old, {"main"}) and not module.review(old, old).checked
        # A type with a union of types in a field grows, and its values are passed on.
        def passing(types):
            t = {name: as_constraint(shapes, one) for name, one in types.items()}
            typed = as_constraint(shapes, "T")
            return module.Program({"make": (fn("n"), lit(("leaf", 1))), "keep": (fn("x"), lit(0)), "main": (
                fn("n"), ("call", "keep", ("call", "make", arg("n"))))}, {
                    "make": module.Contract({}, typed), "keep": module.Contract({"x": typed}, INT)}, t)
        wider, narrower = passing({**BOTH, "U": [*BOTH["U"], ("more", [], None)]}), passing(BOTH)
        assert not refused(narrower, wider, {"main"}), "a grown union is passed on"
        assert ("main", "requires") in refused(wider, narrower, {"main"}), "old values may not fit"
        # An unrelated type does not make a change.
        more = module.Program(old.functions, old.contracts, {})
        assert not module.review(old, more).checked, "bound names must keep their definitions"
        counts, runs = Counter(), 0
        for number in range(self.options.programs):
            first = Typed(rng)
            second = first.updated()
            before, after = first.program(module, shapes), second.program(module, shapes)
            lost = module.review(before, after, {"main"}).refused
            of_main = [c for c in lost if c.function == "main"]
            counts["refused" if of_main else "accepted"] += 1
            had = {k for k, c in self.verdicts(before, only={"main"}, search=False).items() if c.verdict is SAT}
            for args in first.arguments("main", 20):
                failed = outcome(Switching(before, after, rng.choice((0, 0, 1))), "main", args)
                runs += 1
                if failed in had and failed[0] == "main":
                    counts["breaking runs"] += 1
                    assert of_main, (f"update {number}: main{args} loses {failed}\n  types {first.types}\n"
                                     f"  then {second.types}\n  parameters {first.params}\n  results {first.result}\n"
                                     f"  functions {before.functions}\n  then {after.functions}")
        assert counts["accepted"] and counts["refused"] and counts["breaking runs"], counts
        return f"{runs} switched runs, {dict(counts)}"


def main():
    parser = argparse.ArgumentParser(description="GH-290 shapes acceptance")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--programs", type=int, default=100)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--only", help="run the steps whose label contains this text")
    options = parser.parse_args()
    seed = secrets.randbits(32) if options.seed is None else options.seed
    print(f"seed {seed}", flush=True)
    rng = random.Random(seed)
    test = Acceptance(import_module("experiments.contracts"), import_module("experiments.shapes"), options)
    for label, action in (("1 constraints", lambda: test.constraints(rng)), ("3 usefulness", test.useful),
                          ("2 random programs", lambda: test.random_programs(rng)),
                          ("4 compiler", lambda: test.compiler(rng)), ("5 planted mistakes", test.mistakes),
                          ("6 updates", lambda: test.updates(rng))):
        if options.only is None or options.only in label:
            test.step(label, action)
    if test.failed:
        raise SystemExit(f"GH-290 shapes: FAILED {test.failed}")
    print("GH-290 shapes: criteria 1 to 6 passed")


if __name__ == "__main__":
    sys.exit(main())
