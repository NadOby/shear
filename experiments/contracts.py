"""GH-282: contracts as constraints with roles, checked from facts.

See docs/experimental/GH-282-plan.md. A *fact* over-approximates the values an
expression can have: one part per possible kind, holding exact values when few
and otherwise an integer range (int) or a length range (sized kinds), plus
bounds relative to the length of a variable. Declarations are turned into
ordinary SHEAR functions over facts; the built-in operations are decided here.

Claims have the roles "requires", "guarantees" and "operation", and "call" for a
call that cannot bind: the callee takes another number of arguments, or an
update removed it. A "call" claim is only made when it is violated.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cache, lru_cache
from itertools import count, product

from shear import (AllOf, AnyOf, ConstraintResult, EntityID, IntRange, IsKind, Length, Not, OneOf, Runtime, State,
                   Value)
from shear.canonical import canonical_serialize, canonicalize
from shear.constraints import KINDS, Constraint, External, Role, kind_of
from shear.lang import Function, load, run
from shear.runtime import Frame

SAT, VIO, UNK = ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.UNKNOWN
LEVELS = "kinds", "branches", "ranges"
CHECKER_VERSION = "gh282-1"
FEW = 8  # exact values kept in one fact
OTHER = "other"  # any kind without a name in KINDS
SIZED = frozenset({"str", "bytes", "tuple", "list", "map"})  # what Length measures
INDEXABLE = SIZED | {"cell", "constraint", "relation"}  # what the machine's len and item accept


# -- facts ---------------------------------------------------------------------

def measure(value):
    """The integer or the length that ranges describe, or None."""
    kind = kind_of(value)
    if kind == "int":
        return value
    if kind == "str":
        return len(value)
    if kind == "bytes":
        return len(value[2]) // 2
    return len(value[2]) if kind in SIZED else None


def lowest(*bounds):
    return None if None in bounds else min(bounds)


def highest(*bounds):
    return None if None in bounds else max(bounds)


def tighter(pick, *bounds):
    """``pick`` of the bounds that are there."""
    present = [b for b in bounds if b is not None]
    return pick(present) if present else None


@dataclass(frozen=True)
class Part:
    """The values of one kind: ``values`` are (key, value) pairs if exact."""

    values: tuple | None = None
    lo: int | None = None
    hi: int | None = None


@lru_cache(maxsize=1 << 14, typed=True)  # typed: True is not 1
def plain_key(value):
    return canonical_serialize(value)


def key_of(value):
    return plain_key(value) if type(value) in (int, bool, str, type(None)) else canonical_serialize(value)


def exact_part(values):
    pairs = {key_of(v): v for v in values}
    sizes = [measure(v) for v in pairs.values()]
    sizes = sizes if sizes and None not in sizes else [None]
    return Part(tuple(sorted(pairs.items())), min(sizes), max(sizes))


@dataclass(frozen=True)
class Fact:
    """``parts`` is sorted (kind, Part). ``under`` holds (symbol, k) with
    value <= len(symbol) + k, ``over`` with value >= len(symbol) + k."""

    parts: tuple = ()
    under: frozenset = frozenset()
    over: frozenset = frozenset()

    @property
    def kinds(self):
        return frozenset(kind for kind, _ in self.parts)

    def part(self, kind):
        return dict(self.parts).get(kind)

    def single(self):
        """The (kind, key, value) of the only possible value, or None."""
        if len(self.parts) == 1 and (values := self.parts[0][1].values) and len(values) == 1:
            return self.parts[0][0], *values[0]
        return None

def kind_name(value):
    kind = kind_of(value)
    return kind if kind in KINDS else OTHER


def fact(parts, under=(), over=()):
    """A normal Fact from {kind: Part}: empty parts go, finite ones become exact."""
    made = {}
    for kind, part in parts.items():
        if part is None or part.values == ():
            continue
        lo, hi = part.lo, part.hi
        if part.values is None:
            if kind in SIZED:
                lo = max(lo or 0, 0)
            if lo is not None and hi is not None and lo > hi:
                continue
            if kind == "none":
                part = exact_part((None,))
            elif kind == "bool":
                part = exact_part((False, True))
            elif kind == "int" and lo is not None and hi is not None and hi - lo < FEW:
                part = exact_part(range(lo, hi + 1))
            elif kind in ("str", "tuple") and hi == 0:
                part = exact_part((canonicalize("" if kind == "str" else ()),))
            else:
                part = Part(None, lo, hi)
        made[kind] = part
    if sum(len(p.values or ()) for k, p in made.items() if k not in ("none", "bool")) > FEW:
        made = {k: p if k in ("none", "bool") else Part(None, p.lo, p.hi) for k, p in made.items()}
    if "int" not in made:
        under, over = (), ()
    return Fact(tuple(sorted(made.items())), frozenset(under), frozenset(over))


def exact(*values):
    groups = {}
    for value in map(canonicalize, values):
        groups.setdefault(kind_name(value), []).append(value)
    return fact({kind: exact_part(group) for kind, group in groups.items()})


@lru_cache(maxsize=1 << 14)
def of_kinds(*kinds, lo=None, hi=None):
    return fact({kind: Part(None, lo, hi) for kind in kinds})


EMPTY = Fact()
TOP = of_kinds(*KINDS, OTHER)
INT = of_kinds("int")
BOOL = of_kinds("bool")


def relations(mine, yours, pick):
    """One bound per symbol, chosen by ``pick``."""
    best = {}
    for symbol, k in (*mine, *yours):
        best[symbol] = pick(k, best.get(symbol, k))
    return set(best.items())


def join(a, b):
    parts = dict(a.parts)
    for kind, new in b.parts:
        old = parts.get(kind)
        if old is None:
            parts[kind] = new
        elif old.values is not None and new.values is not None:
            parts[kind] = exact_part([v for _, v in (*old.values, *new.values)])
        else:
            parts[kind] = Part(None, lowest(old.lo, new.lo), highest(old.hi, new.hi))
    ints = [f for f in (a, b) if "int" in f.kinds]
    if len(ints) < 2:
        return fact(parts, *((ints[0].under, ints[0].over) if ints else ()))
    shared = [{s for s, _ in x} & {s for s, _ in y} for x, y in ((a.under, b.under), (a.over, b.over))]
    under = {(s, k) for s, k in relations(a.under, b.under, max) if s in shared[0]}
    over = {(s, k) for s, k in relations(a.over, b.over, min) if s in shared[1]}
    return fact(parts, under, over)


def meet(a, b):
    parts = {}
    for kind, mine in a.parts:
        if (yours := b.part(kind)) is None:
            continue
        lo, hi = tighter(max, mine.lo, yours.lo), tighter(min, mine.hi, yours.hi)
        if mine.values is None and yours.values is None:
            parts[kind] = Part(None, lo, hi)
            continue
        base, other = (mine, yours) if mine.values is not None else (yours, mine)
        keys = None if other.values is None else {key for key, _ in other.values}
        parts[kind] = exact_part([
            v for key, v in base.values if (keys is None or key in keys) and (
                (size := measure(v)) is None or (lo is None or size >= lo) and (hi is None or size <= hi))])
    return fact(parts, relations(a.under, b.under, min), relations(a.over, b.over, max))


KEPT = {}


def kept(key, make, held=None):
    """``make()``, made once for ``key``. ``held`` keeps an object whose id is in the key alive."""
    if key not in KEPT:
        KEPT[key] = held, make()
    return KEPT[key][1]


def literal(node):
    """The fact of a ``lit`` node."""
    return kept(("literal", id(node)), lambda: exact(node[1]), node)


@lru_cache(maxsize=1 << 14)
def coarse(value):
    """What the levels below ``ranges`` keep: kinds and exact values."""
    return fact({kind: part if part.values is not None else Part() for kind, part in value.parts})


KNOWN = {}


def interned(constraint):
    """A number for a constraint; hashing one serializes it, so do that once per object."""
    return kept(("number", id(constraint)), lambda: KNOWN.setdefault(constraint, len(KNOWN)), constraint)


def allowed_by(constraint, negated=False):
    """An over-approximation of the values that satisfy (or violate) a constraint."""
    key = None if constraint is None else interned(constraint)
    return kept(("allowed", key, negated), lambda: abstraction(constraint, negated))


def abstraction(constraint, negated):
    if constraint is None:
        return TOP
    match constraint:
        case Not(part):
            return allowed_by(part, not negated)
        case AllOf() | AnyOf():
            conjunction = isinstance(constraint, AllOf) != negated
            result = TOP if conjunction else EMPTY
            for part in constraint.parts:
                result = (meet if conjunction else join)(result, allowed_by(part, negated))
            return result
        case IsKind(kind):
            return of_kinds(*(TOP.kinds - {kind})) if negated else of_kinds(kind)
        case IntRange(low, high):
            if not negated:
                return of_kinds("int", lo=low, hi=high)
            result = of_kinds(*(TOP.kinds - {"int"}))
            if low is not None:
                result = join(result, of_kinds("int", hi=low - 1))
            return join(result, of_kinds("int", lo=high + 1)) if high is not None else result
        case Length(low, high) if not negated:
            return of_kinds(*SIZED, lo=low, hi=high)
        case OneOf():
            if not negated:
                return exact(*constraint.values)
            keys = {canonical_serialize(v) for v in constraint.values}
            parts = {}
            for kind, part in TOP.parts:
                if part.values is not None:
                    part = exact_part([v for key, v in part.values if key not in keys])
                parts[kind] = part
            return fact(parts)
        case Role() if not negated:
            return of_kinds("map")
    return TOP


# -- checkers ------------------------------------------------------------------

def encode(value):
    """A Fact as SHEAR data: atoms (kind, key or none, low, high)."""
    atoms = []
    for kind, part in value.parts:
        if part.values is None:
            atoms.append((kind, None, part.lo, part.hi))
        else:
            atoms.extend((kind, key, measure(v), measure(v)) for key, v in part.values)
    return tuple(atoms)


def facts(*values):
    return encode(exact(*values))


def lit(value):
    return "lit", value


def var(name):
    return "arg", name


TRUE, FALSE, NONE = lit(True), lit(False), lit(None)
RESULTS = {name: lit(name) for name in ("satisfied", "violated", "unknown")}
YES, NO, MAYBE = RESULTS.values()


def every(*tests):
    body = TRUE
    for test in reversed(tests):
        body = "if", test, body, FALSE
    return body


def some(*tests):
    body = FALSE
    for test in reversed(tests):
        body = "if", test, TRUE, body
    return body


def absent(test):
    return "if", test, FALSE, TRUE


def present(expr):
    return absent(("eq", expr, NONE))


def decide_by(holds, fails):
    return "if", holds, YES, ("if", fails, NO, MAYBE)


def atom_check(constraint, atom, names):
    """An expression deciding ``constraint`` for the atom named ``atom``."""
    kind, key, low, high = (("item", var(atom), lit(at)) for at in range(4))

    def is_kind(*kinds):
        return some(*(("eq", kind, lit(k)) for k in kinds))

    def within(minimum, maximum):
        holds, fails = [], []
        if minimum is not None:
            holds += [present(low), absent(("lt", low, lit(minimum)))]
            fails.append(every(present(high), ("lt", high, lit(minimum))))
        if maximum is not None:
            holds += [present(high), absent(("lt", lit(maximum), high))]
            fails.append(every(present(low), ("lt", lit(maximum), low)))
        return decide_by(every(*holds), some(*fails))

    def bind(part):
        name = f"p{next(names)}"
        return name, atom_check(part, atom, names)

    match constraint:
        case IsKind(wanted):
            return "if", is_kind(wanted), YES, NO
        case IntRange(minimum, maximum):
            return "if", is_kind("int"), within(minimum, maximum), NO
        case Length(minimum, maximum):
            return "if", is_kind(*sorted(SIZED)), within(minimum, maximum), NO
        case OneOf():
            keys, shapes = [], []
            for value in constraint.values:
                keys.append(("eq", key, lit(canonical_serialize(value))))
                fits = [is_kind(kind_name(value))]
                if (size := measure(value)) is not None:
                    fits += [absent(every(present(low), ("lt", lit(size), low))),
                             absent(every(present(high), ("lt", high, lit(size))))]
                shapes.append(every(*fits))
            return "if", present(key), ("if", some(*keys), YES, NO), ("if", some(*shapes), MAYBE, NO)
        case Not():
            name, body = bind(constraint.part)
            return ("let", name, body, ("if", ("eq", var(name), YES), NO,
                                        ("if", ("eq", var(name), NO), YES, MAYBE)))
        case AllOf() | AnyOf():
            strong, weak = (NO, YES) if isinstance(constraint, AllOf) else (YES, NO)
            bound = [bind(part) for part in constraint.parts]
            body = ("if", some(*(("eq", var(n), strong) for n, _ in bound)), strong,
                    ("if", every(*(("eq", var(n), weak) for n, _ in bound)), weak, MAYBE))
            for name, part in reversed(bound):
                body = "let", name, part, body
            return body
        case Role():
            return "if", is_kind("map"), MAYBE, NO
        case External():
            return MAYBE
    raise TypeError(f"no checker for {type(constraint).__name__}")


@cache
def checker(constraint: Constraint) -> Function:
    """The declaration as a SHEAR function of one argument, the atoms of a fact.

    Each atom is decided alone, so atoms that agree decide the whole fact.
    """
    empty, seen, at, atoms = lit(""), var("seen"), var("at"), var("facts")
    check = "closure", ("a",), (), atom_check(constraint, "a", count())
    here = "applyv", var("check"), ("tuple", ("item", atoms, at))
    joined = "let", "c", here, ("if", ("eq", seen, empty), var("c"), ("if", ("eq", seen, var("c")), seen, MAYBE))
    step = "applyv", var("self"), ("tuple", var("self"), ("add", at, lit(1)), joined)
    loop = "closure", ("self", "at", "seen"), ("check", "facts"), ("if", ("lt", at, ("len", atoms)), step, seen)
    body = ("let", "check", check, ("let", "loop", loop, (
        "let", "all", ("applyv", var("loop"), ("tuple", var("loop"), lit(0), empty)),
        ("if", ("eq", var("all"), empty), YES, var("all")))))
    return Function(("facts",), body)


@cache
def loaded(constraint):
    entity = EntityID("checker")
    return Runtime(load(State.create({entity: Value.create(entity, checker(constraint))}))), entity


def checked(constraint, atoms):
    """What the generated checker says, run once for each constraint and facts."""
    return kept(("result", interned(constraint), atoms),
                lambda: ConstraintResult(run(*loaded(constraint), atoms)))


def size(constraint):
    inner = getattr(constraint, "parts", None) or filter(None, (getattr(constraint, "part", None),))
    return 1 + sum(map(size, inner))


class Solved:
    """Results by (constraint, facts, checker version)."""

    def __init__(self):
        self.hits = self.misses = self.stronger = 0
        self.stored = {}

    def lookup(self, constraint, atoms):
        key = constraint, atoms, CHECKER_VERSION
        if key in self.stored:
            self.hits += 1
            return self.stored[key]
        self.misses += 1
        self.stronger += any(
            other == constraint and version == CHECKER_VERSION and result is not UNK and covers(known, atoms)
            for (other, known, version), result in self.stored.items())
        return None


def covers(wide, narrow):
    def holds(a, b):
        kind, key, low, high = b
        return a[0] == kind and (a[1] == key if a[1] is not None else (
            (a[2] is None or low is not None and low >= a[2]) and (a[3] is None or high is not None and high <= a[3])))
    return all(any(holds(a, b) for a in wide) for b in narrow)


# -- programs and claims -------------------------------------------------------

@dataclass(frozen=True)
class Contract:
    requires: dict
    guarantees: Constraint | None = None


@dataclass(frozen=True)
class Program:
    functions: dict
    contracts: dict


DEFAULT = Contract({}, None)


@dataclass(frozen=True)
class Claim:
    function: str
    node: tuple
    role: str
    contract: str
    parameter: str | None
    constraint: Constraint | None
    verdict: ConstraintResult
    missing: tuple | None = None
    fixer: str = "function"
    part: object = None  # of a violated claim: the smallest part that fails


@dataclass(frozen=True)
class Found:
    """A claim, the expression to blame if it stays Unknown, and whether its node
    and operands can be reached."""

    claim: Claim
    culprit: tuple
    live: bool


@dataclass(frozen=True)
class Callee:
    params: tuple | None  # None: there is no function, and nothing to say about the arguments
    requires: dict
    result: Fact
    gone: bool = False


def contract_of(program, name):
    return program.contracts.get(name, DEFAULT) if name in program.functions else DEFAULT


def callee_of(program, name, gone=frozenset()):
    """What a call of ``name`` meets. ``gone`` names functions an update removed."""
    contract = contract_of(program, name)
    params = program.functions[name][0] if name in program.functions else None
    return Callee(params, contract.requires, allowed_by(contract.guarantees), name in gone)


# -- one function, one level ---------------------------------------------------

class Walk:
    """Facts flow through one body. ``store`` maps symbols to facts and is None
    where nothing can reach; ``scope`` maps names to symbols."""

    def __init__(self, name, level, callee, budget, solved):
        self.name, self.level, self.callee = name, LEVELS.index(level), callee
        self.budget, self.solved = budget, solved
        self.found, self.origin, self.tails = [], {}, []

    def shape(self, value):
        return value if self.level == 2 else coarse(value)

    # -- decisions

    def clause(self, constraint, known):
        """(result, budget ran out)."""
        atoms = encode(known)
        if self.solved is not None and (stored := self.solved.lookup(constraint, atoms)) is not None:
            return stored, False
        if self.budget is not None and size(constraint) * max(len(atoms), 1) > self.budget:
            return UNK, True
        result = checked(constraint, atoms)
        if self.solved is not None:
            self.solved.stored[constraint, atoms, CHECKER_VERSION] = result
        return result, False

    def failing(self, constraint, known):
        if isinstance(constraint, AllOf):
            for part in constraint.parts:
                if checked(part, encode(known)) is VIO:
                    return self.failing(part, known)
        return constraint

    def judge(self, path, role, contract, parameter, constraint, known, culprit, live):
        result, starved = self.clause(constraint, known)
        claim = Claim(self.name, path, role, contract, parameter, constraint, result,
                      ("budget",) if starved else None, "caller" if role == "requires" else "function",
                      self.failing(constraint, known) if result is VIO else None)
        self.found.append(Found(claim, culprit, live))

    def broken_call(self, path, name, why):
        """A call that cannot bind: the callee is gone or takes another number of arguments."""
        claim = Claim(self.name, path, "call", name, None, None, VIO, fixer="caller", part=why)
        self.found.append(Found(claim, path, True))

    def operation(self, path, op, result, culprit, operands, reached):
        starved = self.budget is not None and self.budget < 1
        result = UNK if starved else result if reached else SAT
        claim = Claim(self.name, path, "operation", self.name, None, None, result,
                      ("budget",) if starved else None, part=op if result is VIO else None)
        self.found.append(Found(claim, culprit, reached and all(v.parts for v in operands)))

    # -- reading facts

    def lengths(self, value):
        """Bounds of ``len`` over the values that have one."""
        parts = [(k, p) for k, p in value.parts if k in INDEXABLE]
        if not parts:
            return 0, None
        return min(p.lo or 0 for _, p in parts), highest(*(p.hi for _, p in parts))

    def lookup(self, symbol, store):
        value = store[symbol]
        part = value.part("int")
        if part is None or not (value.under or value.over):
            return value
        lo, hi = part.lo, part.hi
        for other, k in value.under:
            if other in store and (top := self.lengths(store[other])[1]) is not None:
                hi = tighter(min, hi, top + k)
        for other, k in value.over:
            if other in store:
                lo = tighter(max, lo, self.lengths(store[other])[0] + k)
        if (lo, hi) == (part.lo, part.hi):
            return value
        bound = fact({kind: Part(None, lo, hi) if kind == "int" else p for kind, p in value.parts})
        return meet(value, replace(bound, under=value.under, over=value.over))

    # -- expressions

    def value(self, node, path, scope, store, tail=False):
        """(fact, symbol or None) of an expression, noting the claims inside."""
        found, symbol = self.evaluate(node, path, scope, store, tail)
        if store is None:
            found = EMPTY
        if tail and node[0] not in ("if", "let"):
            self.tails.append((path, found, self.origin.get(symbol, path), store is not None))
        return self.shape(found), symbol

    def evaluate(self, node, path, scope, store, tail):
        op, reached = node[0], store is not None
        if op == "lit":
            return literal(node), None
        if op == "arg":
            symbol = scope.get(node[1])
            if symbol is None:
                return TOP, None
            return (self.lookup(symbol, store) if reached else EMPTY), symbol
        if op == "let":
            bound, symbol = self.value(node[2], (*path, 2), scope, store)
            if symbol is None or reached and symbol not in store:  # none, or bound further in
                symbol = "let", path
                self.origin[symbol] = (*path, 2)
                store = {**store, symbol: bound} if reached else None
            return self.value(node[3], (*path, 3), {**scope, node[1]: symbol}, store, tail)
        if op == "if":
            return self.branch(node, path, scope, store, tail), None
        if op == "call":
            args = [self.value(kid, (*path, at), scope, store)[0] for at, kid in enumerate(node[2:], 2)]
            callee, live = self.callee(node[1]), reached and all(v.parts for v in args)
            if reached and (callee.gone or callee.params is not None and len(args) != len(callee.params)):
                self.broken_call(path, node[1], "removed" if callee.gone else "arity")
            for parameter, constraint in callee.requires.items():
                at = callee.params.index(parameter)
                passed = args[at] if at < len(args) else TOP  # no argument, nothing known
                self.judge(path, "requires", node[1], parameter, constraint, passed, (*path, at + 2), live)
            return callee.result, None
        operands = [self.value(kid, (*path, at), scope, store) if type(kid) is tuple else (TOP, None)
                    for at, kid in enumerate(node[1:], 1)]
        values = [v for v, _ in operands]
        paths = [(*path, at) for at in range(1, len(node))]
        if op == "tuple":
            return of_kinds("tuple", lo=len(values), hi=len(values)), None
        if op == "eq":
            return self.equal(*values), None
        if op in ("lt", "add", "sub", "mul"):
            result, at = self.typed(values, "int")
            self.operation(path, op, result, paths[at], values, reached)
            return self.arithmetic(op, *(meet(v, replace(INT, under=v.under, over=v.over)) for v in values)), None
        if op == "concat":
            result, at = self.typed(values, "tuple")
            self.operation(path, op, result, paths[at], values, reached)
            a, b = (v.part("tuple") for v in values)
            if a is None or b is None:
                return EMPTY, None
            high = None if a.hi is None or b.hi is None else a.hi + b.hi
            return of_kinds("tuple", lo=a.lo + b.lo, hi=high), None
        if op == "len":
            [(value, symbol)] = operands
            kinds = value.kinds
            self.operation(path, op, SAT if kinds <= {"str", "tuple"} else
                           VIO if not kinds & INDEXABLE else UNK, paths[0], values, reached)
            if not kinds & INDEXABLE:
                return EMPTY, None
            lo, hi = self.lengths(value)
            same = {(symbol, 0)} if symbol is not None and self.level == 2 else set()
            return replace(of_kinds("int", lo=lo, hi=hi), under=frozenset(same), over=frozenset(same)), None
        if op == "item":
            (container, symbol), (index, _) = operands
            result = self.item(container, symbol, index)
            culprit = paths[0] if not container.kinds <= {"str", "tuple"} else paths[1]
            self.operation(path, op, result, culprit, values, reached)
            return TOP, None
        return TOP, None

    def typed(self, values, kind):
        """Whether an operation needing ``kind`` operands can raise, and the operand to blame."""
        unsure = [at for at, v in enumerate(values) if not v.kinds <= {kind}]
        if not unsure or any(not v.parts for v in values):
            return SAT, 0
        never = [at for at in unsure if kind not in values[at].kinds]
        return (VIO, never[0]) if never else (UNK, unsure[0])

    def item(self, container, symbol, index):
        if not container.parts or not index.parts:
            return SAT
        indexable = container.kinds & INDEXABLE
        number = index.part("int")
        longest = self.lengths(container)[1]
        inside = outside = False
        if number is not None:
            outside = (number.hi is not None and number.hi < 0
                       or longest is not None and number.lo is not None and number.lo >= longest
                       or any(s == symbol and k >= 0 for s, k in index.over))
            inside = number.lo is not None and number.lo >= 0 and (
                number.hi is not None and number.hi < self.lengths(container)[0]
                or any(s == symbol and k < 0 for s, k in index.under))
        if inside and index.kinds <= {"int"} and container.kinds <= {"str", "tuple"}:
            return SAT
        # A kind that is not sized is a record, which also takes a field name.
        possible = number is not None and not outside or "str" in index.kinds and indexable - SIZED
        return UNK if indexable and possible else VIO

    def equal(self, a, b):
        if not a.parts or not b.parts:
            return EMPTY
        if not meet(a, b).parts:
            return exact(False)
        if a.single() and b.single():
            return exact(a.single()[1] == b.single()[1])
        return BOOL

    def arithmetic(self, op, a, b):
        x, y = a.part("int"), b.part("int")
        if x is None or y is None:
            return EMPTY
        if op == "lt":
            if x.hi is not None and y.lo is not None and x.hi < y.lo:
                return exact(True)
            if x.lo is not None and y.hi is not None and x.lo >= y.hi:
                return exact(False)
            return BOOL
        if self.level < 2:
            return INT

        def plus(p, q):
            return None if p is None or q is None else p + q

        def minus(p, q):
            return None if p is None or q is None else p - q

        under, over = set(), set()
        if op == "add":
            lo, hi = plus(x.lo, y.lo), plus(x.hi, y.hi)
            for mine, other in ((a, y), (b, x)):
                under |= {(s, k + other.hi) for s, k in mine.under if other.hi is not None}
                over |= {(s, k + other.lo) for s, k in mine.over if other.lo is not None}
        elif op == "sub":
            lo, hi = minus(x.lo, y.hi), minus(x.hi, y.lo)
            under = {(s, k - y.lo) for s, k in a.under if y.lo is not None}
            over = {(s, k - y.hi) for s, k in a.over if y.hi is not None}
        else:
            bounds = x.lo, x.hi, y.lo, y.hi
            lo = hi = None
            if None not in bounds:
                corners = [p * q for p in (x.lo, x.hi) for q in (y.lo, y.hi)]
                lo, hi = min(corners), max(corners)
            elif x.lo is not None and y.lo is not None and x.lo >= 0 and y.lo >= 0:
                lo = x.lo * y.lo
        made = of_kinds("int", lo=lo, hi=hi)
        return replace(made, under=frozenset(relations(under, (), min)), over=frozenset(relations(over, (), max)))

    # -- conditions

    def branch(self, node, path, scope, store, tail):
        condition = self.value(node[1], (*path, 1), scope, store)[0]
        reached = store is not None
        self.operation(path, "if", self.typed([condition], "bool")[0], (*path, 1), [condition], reached)
        result = EMPTY
        for at, truth in ((2, True), (3, False)):
            taken = None
            if reached and meet(condition, exact(truth)).parts:
                taken = self.learn(node[1], truth, scope, store, (*path, 1)) if self.level else store
            result = join(result, self.value(node[at], (*path, at), scope, taken, tail)[0])
        return result

    def peek(self, node, path, scope, store):
        """The fact of an expression at ``path``, which names the symbols bound inside it."""
        quiet = Walk(self.name, LEVELS[self.level], self.callee, None, None)
        return quiet.value(node, path, scope, store)[0]

    @staticmethod
    def referent(node, scope):
        """What a condition can teach about: a variable, or the length of one."""
        if node[0] == "arg" and node[1] in scope:
            return "var", scope[node[1]]
        if node[0] == "len" and node[1][0] == "arg" and node[1][1] in scope:
            return "len", scope[node[1][1]]
        return None

    def learn(self, node, truth, scope, store, path):
        """The store where ``node`` has been ``truth``, or None if it cannot."""
        store = dict(store)
        if node[0] == "arg":
            lessons = [(node, lambda old: meet(old, exact(truth)))]
        elif node[0] in ("eq", "lt"):
            left, right = node[1], node[2]
            a, b = (self.peek(side, (*path, at), scope, store) for at, side in ((1, left), (2, right)))
            if node[0] == "lt":
                a, b = meet(a, replace(INT, under=a.under, over=a.over)), meet(b, replace(INT, under=b.under,
                                                                                         over=b.over))
                if not a.parts or not b.parts:
                    return None
                x, y = a.part("int"), b.part("int")

                def bound(lo=None, hi=None, under=(), over=()):
                    return replace(of_kinds("int", lo=lo, hi=hi), under=frozenset(under), over=frozenset(over))

                if truth:
                    first = bound(hi=None if y.hi is None else y.hi - 1, under=[(s, k - 1) for s, k in b.under])
                    second = bound(lo=None if x.lo is None else x.lo + 1, over=[(s, k + 1) for s, k in a.over])
                else:
                    first, second = bound(lo=y.lo, over=b.over), bound(hi=x.hi, under=a.under)
                lessons = [(left, lambda old: meet(old, first)), (right, lambda old: meet(old, second))]
            elif truth:
                lessons = [(left, lambda old: meet(old, b)), (right, lambda old: meet(old, a))]
            else:
                lessons = [(left, lambda old: self.differ(old, b)), (right, lambda old: self.differ(old, a))]
        else:
            return store
        for expr, lesson in lessons:
            if (target := self.referent(expr, scope)) and not self.narrow(store, *target, lesson):
                return None
        return store

    def narrow(self, store, form, symbol, lesson):
        """Apply ``lesson`` to a referent; False if nothing is left of it."""
        if form == "var":
            old = self.lookup(symbol, store)
            new = self.shape(lesson(old))
            store[symbol] = new
            if not new.parts:
                return not old.parts
            if new.kinds != {"int"}:
                return True
            part = new.part("int")
            done = True
            for other, k in new.under:  # len(other) >= value - k
                if part.lo is not None:
                    done &= self.measured(store, other, lambda old, low=part.lo - k: meet(old, of_kinds("int", lo=low)))
            for other, k in new.over:  # len(other) <= value - k
                if part.hi is not None:
                    done &= self.measured(store, other, lambda old, top=part.hi - k: meet(old, of_kinds("int", hi=top)))
            return done
        return self.measured(store, symbol, lesson)

    def measured(self, store, symbol, lesson):
        """Apply ``lesson`` to the length of a symbol."""
        if (base := store.get(symbol)) is None:
            return True
        lo, hi = self.lengths(base)
        length = self.shape(lesson(of_kinds("int", lo=lo, hi=hi))).part("int")
        parts = {}
        for kind, part in base.parts:
            if kind not in INDEXABLE or length is None:
                continue
            if kind in SIZED:
                allowed = of_kinds(kind, lo=length.lo or 0, hi=length.hi)
                part = meet(fact({kind: part}), allowed).part(kind)
            parts[kind] = part
        store[symbol] = fact(parts)
        return bool(store[symbol].parts) or not base.parts

    def differ(self, old, other):
        """What is left of ``old`` if it does not equal the ``other`` value."""
        parts, under, over = dict(old.parts), set(old.under), set(old.over)
        if single := other.single():
            kind, key, value = single
            if (part := parts.get(kind)) is not None:
                if part.values is not None:
                    parts[kind] = exact_part([v for k, v in part.values if k != key])
                elif kind == "int":
                    parts[kind] = Part(None, part.lo + 1 if part.lo == value else part.lo,
                                       part.hi - 1 if part.hi == value else part.hi)
                elif kind in ("str", "tuple") and measure(value) == 0 and part.lo == 0:
                    parts[kind] = Part(None, 1, part.hi)
        if other.kinds == {"int"}:
            for symbol, k in other.under & other.over:
                if (symbol, k) in under:
                    under = under - {(symbol, k)} | {(symbol, k - 1)}
                if (symbol, k) in over:
                    over = over - {(symbol, k)} | {(symbol, k + 1)}
        return fact(parts, under, over)

    # -- a whole function

    def function(self, params, body, requires, guarantee):
        scope = {name: ("param", name) for name in params}
        store = {symbol: self.shape(allowed_by(requires.get(name))) for name, symbol in scope.items()}
        if any(not value.parts for value in store.values()):
            store = None
        result = self.value(body, (), scope, store, tail=True)[0]
        if guarantee is not None:
            # Blame the first returned expression that does not meet the clause by itself.
            culprit = next((origin for _, value, origin, live in self.tails
                            if live and checked(guarantee, encode(self.shape(value))) is not SAT), ())
            self.judge((), "guarantees", self.name, None, guarantee, result, culprit,
                       store is not None and bool(result.parts))
        return self.found


def key(claim):
    return claim.function, claim.node, claim.role, claim.parameter


def leaves(body):
    """(op, datum) of every literal, variable and call in an expression."""
    if body[0] in ("lit", "arg"):
        yield body[0], body[1]
        return
    if body[0] == "call":
        yield "call", body[1]
    for kid in body[1:]:
        if type(kid) is tuple:
            yield from leaves(kid)


def data(body, op):
    return (datum for found, datum in leaves(body) if found == op)


def walked(name, params, body, requires, guarantee, level, callee, budget=None, solved=None):
    """One walk. Without a budget or a map it depends on the arguments alone, and is kept."""
    def walk():
        return Walk(name, level, callee, budget, solved).function(params, body, requires, guarantee)

    if budget is not None or solved is not None:
        return walk()

    def clauses(by_name):
        return tuple((p, interned(c)) for p, c in sorted(by_name.items()))

    called = kept(("calls", id(body)), lambda: tuple(sorted(set(data(body, "call")))), body)
    others = tuple((other, c.params, clauses(c.requires), c.result, c.gone)
                   for other in called for c in (callee(other),))
    number = None if guarantee is None else interned(guarantee)
    return kept(("walk", name, id(body), params, clauses(requires), number, level, others), walk, body)


def decide(name, params, body, requires, guarantee, level, callee, budget=None, solved=None):
    """The claims of one body. Lower levels run first, so none of their answers is lost."""
    best = {}
    for each in LEVELS[:LEVELS.index(level) + 1]:
        for item in walked(name, params, body, requires, guarantee, each, callee, budget, solved):
            old = best.get(key(item.claim))
            if old is not None:  # reached only if the finest level reaching it says so
                live = old.live and item.live
                item = replace(item if old.claim.verdict is UNK else old, live=live)
            best[key(item.claim)] = item
    return tuple(best.values())


# -- missing facts -------------------------------------------------------------

def candidates(goal, body):
    """Constraints on a parameter, roughly from weakest to strongest; made once."""
    number = None if goal is None else interned(goal)
    return kept(("candidates", number, id(body)), lambda: tuple(proposals(goal, body)), body)


def proposals(goal, body):
    numbers = sorted({v for v in data(body, "lit") if type(v) is int and -64 <= v <= 64} | {0, 1})
    yield from map(IsKind, ("int", "tuple", "str", "bool"))
    if goal is not None:
        yield goal
    yield from (IntRange(n) for n in numbers)
    yield from (IntRange(None, n) for n in reversed(numbers))
    lengths = sorted({n + 1 for n in numbers if 0 <= n < 16})
    for n in lengths:
        yield Length(n)
        yield AllOf(IsKind("tuple"), Length(n))
    yield from (IntRange(0, n) for n in numbers if n >= 0)


def witnessed(constraint):
    """Whether some simple value meets the constraint."""
    return kept(("witness", interned(constraint)), lambda: search_witness(constraint))


def search_witness(constraint):
    values = [None, True, False, *range(-70, 71), "", "a", "add", *getattr(constraint, "values", ())]
    values += [(0,) * n for n in range(20)]
    todo = [constraint]
    while todo:
        part = todo.pop()
        if isinstance(part, OneOf):
            values += part.values
        elif isinstance(part, IntRange):
            values += [v for v in (part.min, part.max) if v is not None]
        elif isinstance(part, Length):
            values += [(0,) * min(part.min, 256), "a" * min(part.min, 256)]
        todo += getattr(part, "parts", ())
    return any(constraint.evaluate(v) is SAT for v in values)


def violated_anew(after, before):
    return any(item.claim.verdict is VIO and (at not in before or before[at].claim.verdict is not VIO)
               for at, item in after.items())


def explain_unknowns(program, name, items, level):
    """Give every Unknown claim its missing fact, verified by checking again."""
    params, body = program.functions[name]
    contract = contract_of(program, name)
    callee, tried = cache(lambda other: callee_of(program, other)), {}
    used = [p for p in params if p in set(data(body, "arg"))]  # no other requirement can settle anything
    callers = [other for other, (_, code) in program.functions.items()
               if other != name and name in data(code, "call")]

    def decided(function, requires, own):
        """The claims of ``function`` while ``name`` requires ``requires``, as ``check`` decides them."""
        clause = contract_of(program, function)
        changed = Callee(params, requires, allowed_by(contract.guarantees))
        found = decide(function, *program.functions[function], own, clause.guarantees, level,
                       lambda other: changed if other == name else callee(other))
        return {key(item.claim): item for item in found}

    @cache
    def as_written(function):
        return decided(function, contract.requires, contract_of(program, function).requires)

    def retry(parameter, extra):
        """The claims if ``extra`` were also required, or nothing if asking for it
        makes some claim here or some call of ``name`` fail."""
        old = contract.requires.get(parameter)
        start = meet(allowed_by(old), allowed_by(extra))
        if start == allowed_by(old) or not start.parts:
            return {}
        if (parameter, start) not in tried:
            more = extra if old is None else AllOf(old, extra)
            if not witnessed(more):
                return {}
            requires = {**contract.requires, parameter: more}
            after = decided(name, requires, requires)  # binds recursive calls too
            harmful = violated_anew(after, as_written(name)) or any(
                violated_anew(decided(other, requires, contract_of(program, other).requires), as_written(other))
                for other in callers)
            tried[parameter, start] = {} if harmful else after
        return tried[parameter, start]

    def fact_for(item):
        claim = item.claim
        for extra in candidates(claim.constraint, body):
            for parameter in used:
                after = retry(parameter, extra).get(key(claim))
                if after and after.live and after.claim.verdict is SAT:
                    return "parameter", parameter, extra
        return "expression", item.culprit

    return [replace(item.claim, missing=fact_for(item))
            if item.claim.verdict is UNK and item.claim.missing is None else item.claim for item in items]


def check(program, level="ranges", only=None, solved=None, budget=None, gone=frozenset()):
    """``gone`` is for ``review``: names whose function an update removed."""
    callee = cache(lambda name: callee_of(program, name, gone))
    claims = []
    for name, (params, body) in program.functions.items():
        if only is None or name in only:
            contract = contract_of(program, name)
            items = decide(name, params, body, contract.requires, contract.guarantees, level, callee, budget, solved)
            claims += explain_unknowns(program, name, items, level)
    return tuple(claims)


def explain(claim):
    told = {"contract": claim.contract, "clause": claim.role, "parameter": claim.parameter,
            "constraint": claim.constraint, "result": claim.verdict.value, "must_fix": claim.fixer,
            "where": (claim.function, claim.node)}
    if claim.verdict is VIO:
        told["failed"] = claim.part
    if claim.verdict is UNK:
        told["missing"] = claim.missing
    return tuple(sorted(told.items()))


# -- failing inputs ------------------------------------------------------------

class Stop(Exception):
    """A run failed at a claim (its key), or cannot go on (no key)."""


def execute(program, name, args, fuel):
    """Run input expressions, stopping at the first clause or operation that fails."""
    def require(ok, *where):
        if not ok:
            raise Stop(*where)

    def call(name, args):
        params, body = program.functions[name]
        result = evaluate(name, body, (), dict(zip(params, args)))
        guarantee = program.contracts.get(name, DEFAULT).guarantees
        require(guarantee is None or guarantee.evaluate(result) is SAT, name, (), "guarantees", None)
        return result

    def evaluate(name, node, path, scope):
        fuel[0] -= 1
        require(fuel[0] >= 0 and len(path) < 200)
        op, here = node[0], (name, path, "operation", None)
        if op in ("lit", "arg"):
            return node[1] if op == "lit" else scope[node[1]]
        if op == "let":
            bound = evaluate(name, node[2], (*path, 2), scope)
            return evaluate(name, node[3], (*path, 3), {**scope, node[1]: bound})
        if op == "if":
            chosen = evaluate(name, node[1], (*path, 1), scope)
            require(type(chosen) is bool, *here)
            at = 2 if chosen else 3
            return evaluate(name, node[at], (*path, at), scope)
        first = 2 if op == "call" else 1
        values = [evaluate(name, kid, (*path, at), scope) for at, kid in enumerate(node[first:], first)]
        if op == "call":
            require(node[1] in program.functions)
            params = program.functions[node[1]][0]
            require(len(values) == len(params), name, path, "call", None)
            for parameter, constraint in program.contracts.get(node[1], DEFAULT).requires.items():
                require(constraint.evaluate(values[params.index(parameter)]) is SAT, name, path, "requires", parameter)
            return call(node[1], values)
        if op == "tuple":
            require(len(values) < 64)
            return tuple(values)
        a, b = (*values, None)[:2]
        if op == "eq":
            return canonical_serialize(canonicalize(a)) == canonical_serialize(canonicalize(b))
        if op == "len":
            require(type(a) in (str, tuple), *here)
            return len(a)
        if op == "item":
            require(type(a) in (str, tuple) and type(b) is int and 0 <= b < len(a), *here)
            return a[b]
        if op == "concat":
            require(type(a) is tuple and type(b) is tuple, *here)
            require(len(a) + len(b) < 256)
            return a + b
        require(op in ("lt", "add", "sub", "mul"))
        require(type(a) is int and type(b) is int, *here)
        require(a.bit_length() + b.bit_length() < 4000)
        return a < b if op == "lt" else a + b if op == "add" else a - b if op == "sub" else a * b

    return call(name, args)


def example(program, claim):
    """Arguments of ``claim.function`` whose run reaches this failure first, or None."""
    params, body = program.functions[claim.function]
    requires = program.contracts.get(claim.function, DEFAULT).requires
    values = [0, 1, -1, "", (), None, True, False, 2, "a", (1,), (1, 2), -1000, 1000, ("a", (1,), 2)]
    for _, other in program.functions.values():
        values += [v for v in data(other, "lit") if type(v) in (str, int)]
    pools = [[v for v in values if p not in requires or requires[p].evaluate(v) is SAT] for p in params]
    for tried, args in enumerate(product(*pools)):
        if tried == 4000:
            break
        try:
            execute(program, claim.function, args, [2000])
        except Stop as stop:
            if stop.args == key(claim):
                return args
        except RecursionError:
            pass
    return None


# -- updates -------------------------------------------------------------------

@dataclass(frozen=True)
class Review:
    refused: tuple
    checked: frozenset


class Refused(Exception):
    def __init__(self, claims):
        super().__init__(f"{len(claims)} claims refuse the update")
        self.claims = claims


def same(a, b):
    """Whether two bodies are the same; ``==`` would confuse True and 1."""
    return canonical_serialize(canonicalize(a)) == canonical_serialize(canonicalize(b))


def review(old, new, live=()):
    """What refuses replacing ``old`` by ``new`` while ``live`` functions run."""
    gone = frozenset(old.functions) - frozenset(new.functions)

    def interface(program, name):
        """What a caller relies on: whether there is a function, its parameters in order, its contract."""
        params = program.functions[name][0] if name in program.functions else None
        return params, contract_of(program, name)

    def clause(program, claim):
        """The constraint and, for a requirement, the position of the argument it judges."""
        contract, parameter = contract_of(program, claim.contract), claim.parameter
        if claim.role == "guarantees":
            return contract.guarantees, None
        params = program.functions[claim.contract][0] if claim.contract in program.functions else ()
        return contract.requires.get(parameter), params.index(parameter) if parameter in params else None

    def rewritten(name):
        return name not in old.functions or not same(old.functions[name], new.functions[name])

    moved = {name for name in {*old.functions, *new.functions} if interface(old, name) != interface(new, name)}
    changed = frozenset(name for name, (_, body) in new.functions.items()
                        if rewritten(name) or name in moved or moved & set(data(body, "call")))
    before = {key(c): c for c in check(old, only=changed)}
    refused = [c for c in check(new, only=changed, gone=gone) if c.role != "operation" and c.verdict is not SAT and (
        rewritten(c.function) or clause(old, c) != clause(new, c)
        or (key(c) not in before if c.role == "call" else key(c) in before and before[key(c)].verdict is SAT))]

    # A running old function calls the new code, and may still hold old results.
    def during(name):
        if name in gone:
            return Callee(None, {}, TOP, True)
        was = callee_of(old, name)
        if name not in new.functions:
            return was
        now = callee_of(new, name)
        return Callee(now.params, now.requires, join(was.result, now.result))

    for name in sorted(set(live) & set(old.functions)):
        params, body = old.functions[name]
        own = contract_of(old, name)
        had = {key(c): c for c in check(old, only={name})}
        for item in decide(name, params, body, own.requires, own.guarantees, "ranges", during):
            claim, past = item.claim, had.get(key(item.claim))
            if claim.role == "call":
                lost = past is None
            else:
                altered = claim.role == "requires" and (past is None or clause(old, claim) != clause(new, claim))
                lost = claim.verdict is not SAT and (altered or past is not None and past.verdict is SAT)
            if lost:
                missing = ("expression", item.culprit) if claim.verdict is UNK else None
                refused.append(replace(claim, missing=missing))
    return Review(tuple(refused), changed)


def update(runtime, old, new, result):
    """Activate ``result`` unless the review of ``old`` to ``new`` refuses it."""
    live = {hold.entity.value for version in runtime.versions for hold in version.holds if isinstance(hold, Frame)}
    refused = review(old, new, live).refused
    if refused:
        raise Refused(refused)
    return runtime.activate(result)
