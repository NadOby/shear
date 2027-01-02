"""What is known about a value without running the program (docs/checked_types.md).

A *fact* is a tuple of alternatives that together cover every value an expression can
have. It may cover more, never less. No alternatives means that no value arrives there.
An alternative is one of:

- ``Kind``: any value of a kind. ``none``, ``bool`` and ``int`` have finer forms.
- ``Exact``: one value that is not an integer.
- ``Range``: integers within bounds.
- ``Tuple``: a fact for each of the first parts, which exist, and one for all others.
- ``Name``: any value of a named type, kept closed until its parts matter. A type that
  contains itself can only be described this way.

``Types`` gives the names of one state their meaning. ``judge`` decides whether every
value of a fact satisfies a constraint, or none does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any, Callable, Iterable, Iterator

from .canonical import CanonicalNode, canonical_digest, canonical_serialize, canonicalize
from .constraints import (
    KINDS, AllOf, AnyOf, Constraint, ConstraintResult, EvaluationContext, IntRange, IsKind,
    Length, Named, Not, OneOf, Part, Rest, Role, constraint_of, kind_of,
)
from .identity import EntityID
from .state import State

SATISFIED, VIOLATED, UNKNOWN = (
    ConstraintResult.SATISFIED, ConstraintResult.VIOLATED, ConstraintResult.UNKNOWN,
)

# Every kind a value can have. ``function`` is code as data and has no constraint.
ALL_KINDS = tuple(sorted(KINDS | {"function"}))
SIZED = frozenset({"str", "bytes", "tuple", "list", "map"})  # what Length measures
INDEXABLE = SIZED | {"cell", "constraint", "relation"}  # what len, item and slice take

ALTERNATIVES = 512  # kept in one fact before it is widened
POINTS = 64  # integers of a range that are looked at one by one
OPENED = 6  # how far meet opens names; names on both sides count as three
RANGES = 8  # separate ranges of integers kept in one fact
PARTS = 32  # parts of a tuple described one by one
SIZE = 2000  # alternatives inside one tuple, at any depth
STEPS = 60_000  # of one judgement before it answers Unknown


@dataclass(frozen=True)
class Kind:
    kind: str


@dataclass(frozen=True)
class Exact:
    value: Any = field(compare=False)
    key: bytes
    kind: str


@dataclass(frozen=True)
class Range:
    low: int | None = None
    high: int | None = None
    kind = "int"


@dataclass(frozen=True, eq=False)
class Tuple:
    """Made by :func:`tuple_of`. ``top`` is the greatest number of parts, if any."""

    items: tuple
    rest: tuple
    top: int | None
    size: int
    hashed: int
    kind = "tuple"

    def __hash__(self) -> int:
        return self.hashed

    def __eq__(self, other: object) -> bool:
        return self is other or (
            isinstance(other, Tuple)
            and self.hashed == other.hashed
            and (self.items, self.rest, self.top) == (other.items, other.rest, other.top)
        )

    def part(self, at: int) -> tuple:
        """What the part at ``at`` can be; nothing if there cannot be one."""

        if at < len(self.items):
            return self.items[at]

        return () if self.top is not None and at >= self.top else self.rest


@dataclass(frozen=True)
class Name:
    entity: EntityID
    key: str  # of the definition and all that it uses
    types: "Types" = field(compare=False, repr=False)


Fact = tuple  # of alternatives


def _exact(value: Any) -> Any:
    """The alternative of one canonical value."""

    if type(value) is int:
        return Range(value, value)

    # The bytes of a list name a shared part once for each use, its digest only once.
    key = canonical_digest(value) if isinstance(value, tuple) else canonical_serialize(value)
    return Exact(value, key, kind_of(value))


def value(content: Any) -> Fact:
    return (_exact(canonicalize(content)),)


def of_kind(kind: str) -> Fact:
    if kind == "none":
        return value(None)

    if kind == "bool":
        return value(False) + value(True)

    return (Range() if kind == "int" else Kind(kind),)


ANY: Fact = tuple(one for kind in ALL_KINDS for one in of_kind(kind))
BOOL = of_kind("bool")
INT = of_kind("int")


def _hull(ranges: list[Range]) -> Range:
    lows, highs = [one.low for one in ranges], [one.high for one in ranges]
    return Range(None if None in lows else min(lows), None if None in highs else max(highs))


def _ranges(ranges: list[Range]) -> list[Range]:
    """The same integers in few ranges."""

    if len(ranges) < 2:
        return ranges

    merged: list[Range] = []

    for one in sorted(ranges, key=lambda one: (one.low is not None, one.low or 0)):
        last = merged[-1] if merged else None

        if last is not None and (last.high is None or one.low is None or one.low <= last.high + 1):
            merged[-1] = _hull([last, one])
        else:
            merged.append(one)

    return merged if len(merged) <= RANGES else [_hull(merged)]


def union(*facts: Fact) -> Fact:
    if ANY in facts:
        return ANY

    found = dict.fromkeys(one for fact in facts for one in fact)
    whole = {one.kind for one in found if isinstance(one, Kind)}
    kept = [
        one for one in found
        if not isinstance(one, Range)
        and (isinstance(one, (Kind, Name)) or one.kind not in whole)
    ]

    if len(kept) > ALTERNATIVES:
        plain = opened(tuple(found))
        whole = dict.fromkeys(one.kind for one in plain if one.kind != "int")
        kept = [one for kind in whole for one in of_kind(kind)]
        found = dict.fromkeys(one for one in plain if isinstance(one, Range))

    return (*kept, *_ranges([one for one in found if isinstance(one, Range)]))


def _measure(fact: Fact) -> int:
    return sum(one.size if isinstance(one, Tuple) else 1 for one in fact)


def _shallow(fact: Fact) -> Fact:
    return union(tuple(Kind("tuple") if one.__class__ is Tuple else one for one in fact))


def tuple_of(items: Iterable[Fact], rest: Fact = (), top: int | None = None) -> Fact:
    """Tuples whose first parts are ``items``; the others, if any, are like ``rest``."""

    items = tuple(items)

    if not rest or top is not None and top <= len(items):
        rest, top = (), len(items)

    if () in items:
        return ()

    if len(items) > PARTS:
        rest = union(rest, *items[PARTS:])
        items = items[:PARTS]

    if not items and rest == ANY and top is None:
        return of_kind("tuple")

    size = 1 + sum(map(_measure, items)) + _measure(rest)

    if size > SIZE:
        items, rest = tuple(map(_shallow, items)), _shallow(rest)
        size = 1 + sum(map(_measure, items)) + _measure(rest)

    return (Tuple(items, rest, top, size, hash((items, rest, top))),)


def as_tuple(one: Any) -> Tuple | None:
    """An open alternative of the kind tuple as a ``Tuple``."""

    if one.kind != "tuple":
        return None

    if isinstance(one, Tuple):
        return one

    return Tuple((), ANY, None, 1 + len(ANY), 0)


def opened(fact: Fact) -> Fact:
    """``fact`` without names and without exact tuples."""

    if not any(isinstance(one, Name) or one.kind == "tuple" and isinstance(one, Exact) for one in fact):
        return fact

    found: list[Any] = []

    for one in fact:
        if isinstance(one, Name):
            found += one.types.opened(one.entity)
        elif isinstance(one, Exact) and one.kind == "tuple":
            found += tuple_of((_exact(part),) for part in one.value[2])
        else:
            found.append(one)

    return tuple(dict.fromkeys(found))


def kinds(fact: Fact) -> tuple[str, ...]:
    return tuple(sorted({one.kind for one in opened(fact)}))


def only(fact: Fact) -> Any | None:
    """The alternative that stands for the only possible value, or None."""

    if len(fact) == 1:
        one = fact[0]

        if isinstance(one, Exact) or isinstance(one, Range) and one.low is not None and one.low == one.high:
            return one

    return None


def bounds(fact: Fact) -> Range | None:
    """The smallest range that holds all integers of a fact, or None without any."""

    ranges = [one for one in opened(fact) if isinstance(one, Range)]
    return _hull(ranges) if ranges else None


def length(one: Any) -> Range | None:
    """The possible lengths of an open alternative, or None if it has none."""

    if one.kind not in INDEXABLE:
        return None

    if isinstance(one, Tuple):
        return Range(len(one.items), one.top)

    if isinstance(one, Exact) and one.kind == "str":
        return Range(len(one.value), len(one.value))

    return Range(0, None)


# -- meeting ---------------------------------------------------------------------


def _overlap(a: Range, b: Range) -> Range | None:
    lows = [one.low for one in (a, b) if one.low is not None]
    highs = [one.high for one in (a, b) if one.high is not None]
    low, high = max(lows, default=None), min(highs, default=None)
    return None if low is not None and high is not None and low > high else Range(low, high)


def _meet_tuples(a: Tuple, b: Tuple, deeper: int) -> Fact:
    top = min((one.top for one in (a, b) if one.top is not None), default=None)
    count = max(len(a.items), len(b.items))

    if top is not None and top < count:
        return ()

    items = []

    for at in range(count):
        items.append(meet(a.part(at), b.part(at), deeper))

        if not items[-1]:
            return ()

    return tuple_of(items, meet(a.rest, b.rest, deeper), top)


def meet(a: Fact, b: Fact, deeper: int = OPENED) -> Fact:
    """Every value that both facts allow, and perhaps more.

    Types that contain themselves could be opened forever. ``deeper`` limits how often
    names are opened; below that ``a`` stands for what both share.
    """

    if a == b or b == ANY:
        return a

    if a == ANY:
        return b

    if any(isinstance(one, Name) for one in (*a, *b)):
        # A name that both sides hold stays closed.
        if not (set(a) - set(b)):
            return a

        if not (set(b) - set(a)):
            return b

        deeper -= 3 if all(any(isinstance(one, Name) for one in fact) for fact in (a, b)) else 1

        if deeper < 0:
            return a

    a, b = opened(a), opened(b)
    found: list[Fact] = []

    for one in a:
        for two in b:
            if one.kind != two.kind:
                continue

            if one == two or isinstance(two, Kind):
                found.append((one,))
            elif isinstance(one, Kind):
                found.append((two,))
            elif isinstance(one, Range):
                shared = _overlap(one, two)
                found.append(() if shared is None else (shared,))
            elif isinstance(one, Tuple):
                found.append(_meet_tuples(one, two, deeper))

    return union(*found)


def without(fact: Fact, single: Any) -> Fact:
    """``fact`` after it was found not to equal the one value of ``single``."""

    found: list[Any] = []

    for one in opened(fact) if single.kind != "tuple" else fact:
        if one == single:
            continue

        if isinstance(one, Range) and isinstance(single, Range):
            for half in (Range(None, single.low - 1), Range(single.low + 1, None)):
                shared = _overlap(one, half)
                found += () if shared is None else (shared,)
        else:
            found.append(one)

    return tuple(found) if tuple(found) != opened(fact) else fact


def with_length(one: Any, wanted: Range) -> Fact:
    """An open alternative restricted to these lengths."""

    shared = _overlap(length(one), wanted)

    if shared is None:
        return ()

    whole = as_tuple(one)

    if whole is None or shared.low > PARTS:
        return (one,)

    missing = shared.low - len(whole.items)
    return tuple_of((*whole.items, *(whole.rest,) * missing), whole.rest, shared.high)


# -- parts and what tests teach about them ------------------------------------------

# A path leads from a value to something that a condition can test: a part by its
# position, or the "kind" or the "len" of the value.
Lesson = Callable[[Fact], Fact]


def part_at(fact: Fact, at: int) -> Fact:
    """What ``value[at]`` can be."""

    found: list[Fact] = []

    for one in opened(fact):
        if (whole := as_tuple(one)) is not None:
            found.append(whole.part(at))
        elif one.kind == "str":
            found.append(of_kind("str"))
        elif one.kind in INDEXABLE:
            found.append(ANY)

    return union(*found)


def certain(fact: Fact) -> int:
    """How many parts every value of a fact has at least, as far as they are described one by one."""

    return min((len(one.items) if isinstance(one, Tuple) else 0 for one in opened(fact)), default=0)


def every_part(fact: Fact) -> Fact:
    """What any ``value[i]`` can be."""

    found: list[Fact] = []

    for one in opened(fact):
        whole = as_tuple(one)
        found += [part_at((one,), 0)] if whole is None else [*whole.items, whole.rest]

    return union(*found)


def follow(fact: Fact, path: tuple) -> Fact:
    """What stands at the end of a path."""

    for step in path:
        if step == "kind":
            fact = union(*(value(kind) for kind in kinds(fact)))
        elif step == "len":
            fact = union(*((size,) for one in opened(fact) if (size := length(one)) is not None))
        else:
            fact = part_at(fact, step)

    return fact


def teach(fact: Fact, path: tuple, lesson: Lesson) -> Fact:
    """``fact`` where the value at the end of ``path`` exists and has learned ``lesson``."""

    if not path:
        return lesson(fact)

    step, below = path[0], path[1:]
    before = opened(fact)
    found: list[Fact] = []
    learned: dict[Fact, Fact] = {}  # many alternatives have the same part

    def taught(part: Fact) -> Fact:
        if part not in learned:
            learned[part] = teach(part, below, lesson)

        return learned[part]

    for one in before:
        if step == "kind":
            found.append((one,) if teach(value(one.kind), below, lesson) else ())
        elif step == "len":
            size = length(one)
            left = bounds(teach((size,), below, lesson)) if size is not None else None
            found.append(() if left is None else with_length(one, left))
        elif (whole := as_tuple(one)) is not None:
            old = whole.part(step)
            new = taught(old)

            if not new:
                continue

            if step >= PARTS or new == old and step < len(whole.items):
                found.append((one,))
                continue

            items = [*whole.items, *(whole.rest,) * (step + 1 - len(whole.items))]
            items[step] = new
            found.append(tuple_of(items, whole.rest, whole.top))
        else:
            found.append((one,) if taught(part_at((one,), step)) else ())

    after = tuple(dict.fromkeys(one for part in found for one in part))
    return fact if after == before else union(after)


# -- names -------------------------------------------------------------------------


def inside(constraint: Constraint) -> Iterator[Constraint]:
    """The constraints directly inside one."""

    if isinstance(constraint, (AllOf, AnyOf)):
        yield from constraint.parts
    elif isinstance(constraint, (Not, Part, Rest, Role)):
        yield constraint.part


def _names(constraint: Constraint) -> set[EntityID]:
    found, todo = set(), [constraint]

    while todo:
        one = todo.pop()

        if isinstance(one, Named):
            found.add(one.entity)

        todo += inside(one)

    return found


class Types:
    """The named constraints of one state."""

    def __init__(self, state: State) -> None:
        self.state = state
        self._definitions: dict[EntityID, Constraint | None] = {}
        self._marks: dict[EntityID, str] = {}
        self._opened: dict[EntityID, Fact] = {}
        self._opening: set[EntityID] = set()

    def definition(self, entity: EntityID) -> Constraint | None:
        if entity not in self._definitions:
            held = self.state.values.get(entity)
            self._definitions[entity] = None if held is None else constraint_of(held)

        return self._definitions[entity]

    def mark(self, constraint: Constraint | None) -> str:
        """Equal marks mean the same constraint, with the same meaning of its names."""

        if constraint is None:
            return ""

        if isinstance(constraint, Named) and constraint.entity in self._marks:
            return self._marks[constraint.entity]

        found: dict[EntityID, bytes] = {}
        todo = [*_names(constraint)]

        while todo:
            entity = todo.pop()

            if entity not in found:
                definition = self.definition(entity)
                found[entity] = b"" if definition is None else canonical_serialize(definition)
                todo += () if definition is None else _names(definition)

        table = [(entity, found[entity]) for entity in sorted(found)]
        mark = sha256(canonical_serialize((constraint, table))).hexdigest()

        if isinstance(constraint, Named):
            self._marks[constraint.entity] = mark

        return mark

    def opened(self, entity: EntityID) -> Fact:
        """The alternatives of a named type, without names among them."""

        if entity in self._opened:
            return self._opened[entity]

        definition = self.definition(entity)

        if definition is None or entity in self._opening:
            return ANY  # nothing is promised, or the type is defined by itself alone

        self._opening.add(entity)

        try:
            fact = union(opened(self.fact(definition)))
        finally:
            self._opening.discard(entity)

        if not self._opening:  # otherwise a type around it may have been cut short
            self._opened[entity] = fact

        return fact

    def fact(self, constraint: Constraint | None) -> Fact:
        """Every value that satisfies ``constraint``, and perhaps more."""

        match constraint:
            case Named():
                if self.definition(constraint.entity) is None:
                    return ANY

                return (Name(constraint.entity, self.mark(constraint), self),)
            case IsKind():
                return of_kind(constraint.kind)
            case IntRange():
                return (Range(constraint.min, constraint.max),)
            case OneOf():
                return union(*map(value, constraint.values))
            case AnyOf():
                return union(*map(self.fact, constraint.parts))
            case AllOf():
                found = ANY

                for part in constraint.parts:
                    found = meet(found, self.fact(part))

                return found
            case Length():
                wanted = Range(constraint.min, constraint.max)
                return union(*(with_length(one, wanted) for kind in sorted(SIZED) for one in of_kind(kind)))
            case Part() if constraint.at < PARTS:
                return tuple_of([ANY] * constraint.at + [self.fact(constraint.part)], ANY)
            case Rest() if constraint.start < PARTS:
                short = (tuple_of([ANY] * count) for count in range(constraint.start))
                return union(*short, tuple_of([ANY] * constraint.start, self.fact(constraint.part)))
            case Part() | Rest():
                return of_kind("tuple")
            case Role():
                return of_kind("map")

        return ANY


# -- judging -----------------------------------------------------------------------


class _Budget(Exception):
    pass


class _Prover:
    """Decides whether all or no values of an alternative satisfy a constraint.

    A claim about a type that contains itself comes up again inside itself. It may then
    be assumed, but only for a part of the value: values are finite, so the claim holds
    by induction. ``depth`` counts the parts entered. ``active`` holds the claims being
    proven and ``proven`` those that followed, each with the depth where it began. A
    proof may rest on a claim that fails later, so a failure drops all proofs since.
    """

    def __init__(self, types: Types) -> None:
        self.types = types
        self.steps = STEPS
        self.depth = 0
        self.active: dict[Any, int] = {}
        self.proven: dict[Any, int] = {}
        self.trail: list[tuple[Any, int | None]] = []  # each proven claim and its depth before
        self.refuted: set[Any] = set()

    def step(self) -> None:
        self.steps -= 1

        if self.steps < 0:
            raise _Budget

    def all_fit(self, fact: Fact, constraint: Constraint) -> bool:
        return all(self.fits(one, constraint) for one in fact)

    def none_fits(self, fact: Fact, constraint: Constraint) -> bool:
        return all(self.excludes(one, constraint) for one in fact)

    def below(self, test: Callable[[Fact, Constraint], bool], fact: Fact, constraint: Constraint) -> bool:
        self.depth += 1

        try:
            return test(fact, constraint)
        finally:
            self.depth -= 1

    def fits(self, one: Any, constraint: Constraint) -> bool:
        self.step()

        if isinstance(one, Exact):
            return self.evaluate(one, constraint) is SATISFIED

        match constraint:
            case Named():
                return self.named(one, constraint)
            case AllOf():
                return all(self.fits(one, part) for part in constraint.parts)
            case AnyOf():
                return any(self.fits(one, part) for part in constraint.parts) or self.split(one, constraint)
            case Not():
                return self.excludes(one, constraint.part)

        if isinstance(one, Name):
            return self.all_fit(opened((one,)), constraint)

        match constraint:
            case IsKind():
                return one.kind == constraint.kind
            case IntRange():
                return isinstance(one, Range) and _overlap(one, Range(constraint.min, constraint.max)) == one
            case OneOf():
                points = _points(one)
                return points is not None and all(
                    any(point == found for found in map(_exact, constraint.values)) for point in points
                )
            case Length():
                size = length(one) if one.kind in SIZED else None
                return size is not None and _overlap(size, Range(constraint.min, constraint.max)) == size
            case Part():
                whole = as_tuple(one)
                return whole is not None and constraint.at < len(whole.items) and self.below(
                    self.all_fit, whole.items[constraint.at], constraint.part)
            case Rest():
                whole = as_tuple(one)
                return whole is not None and all(
                    self.below(self.all_fit, fact, constraint.part)
                    for fact in (*whole.items[constraint.start:],
                                 () if whole.top is not None and whole.top <= constraint.start else whole.rest)
                )

        return False

    def evaluate(self, one: Exact, constraint: Constraint) -> ConstraintResult:
        try:
            return constraint.evaluate(one.value, EvaluationContext(budget=self.steps), self.types.state)
        except RecursionError:
            return UNKNOWN

    def named(self, one: Any, constraint: Named) -> bool:
        definition = self.types.definition(constraint.entity)

        if definition is None:
            return False

        if isinstance(one, Name) and one.key == self.types.mark(constraint):
            return True

        claim = one, constraint.entity

        if claim in self.active:
            return self.depth > self.active[claim]

        if claim in self.refuted:
            return False

        if self.depth >= self.proven.get(claim, self.depth + 1):
            return True

        proofs = len(self.trail)
        self.active[claim] = self.depth

        try:
            holds = self.fits(one, definition)
        finally:
            del self.active[claim]

        if holds:
            self.trail.append((claim, self.proven.get(claim)))
            self.proven[claim] = self.depth
        else:
            while len(self.trail) > proofs:
                late, before = self.trail.pop()
                self.proven.pop(late)

                if before is not None:
                    self.proven[late] = before

            if not self.active:
                self.refuted.add(claim)

        return holds

    def split(self, one: Any, constraint: AnyOf) -> bool:
        """Try smaller alternatives, each of which may satisfy another part."""

        if isinstance(one, Name):
            smaller = opened((one,))
        elif isinstance(one, Range):
            smaller = _points(one) or ()
        elif isinstance(one, Tuple) and one.items:
            first = opened(one.items[0])
            points = [point for each in first for point in (_points(each) or (each,))]
            smaller = tuple(
                made for point in points for made in tuple_of(((point,), *one.items[1:]), one.rest, one.top)
            )
        else:
            return False

        return smaller not in ((), (one,)) and self.all_fit(smaller, constraint)

    def excludes(self, one: Any, constraint: Constraint) -> bool:
        self.step()

        if isinstance(one, Exact):
            return self.evaluate(one, constraint) is VIOLATED

        match constraint:
            case Named():
                claim = "excludes", one, constraint.entity
                definition = self.types.definition(constraint.entity)

                if definition is None or claim in self.active:
                    return False

                self.active[claim] = self.depth

                try:
                    return self.excludes(one, definition)
                finally:
                    del self.active[claim]
            case AllOf():
                return any(self.excludes(one, part) for part in constraint.parts)
            case AnyOf():
                return all(self.excludes(one, part) for part in constraint.parts)
            case Not():
                return self.fits(one, constraint.part)

        if isinstance(one, Name):
            return self.none_fits(opened((one,)), constraint)

        match constraint:
            case IsKind():
                return one.kind != constraint.kind
            case IntRange():
                return not isinstance(one, Range) or _overlap(one, Range(constraint.min, constraint.max)) is None
            case OneOf():
                return not any(meet((one,), (_exact(found),)) for found in constraint.values)
            case Length():
                return one.kind not in SIZED or _overlap(
                    length(one), Range(constraint.min, constraint.max)) is None
            case Part():
                whole = as_tuple(one)
                return whole is None or self.below(self.none_fits, whole.part(constraint.at), constraint.part)
            case Rest():
                whole = as_tuple(one)
                return whole is None or any(
                    self.below(self.none_fits, fact, constraint.part) for fact in whole.items[constraint.start:]
                )
            case Role():
                return one.kind != "map"

        return False


def _points(one: Any) -> tuple | None:
    """The values of a small range, each as a range of its own."""

    if not isinstance(one, Range) or one.low is None or one.high is None or one.high - one.low > POINTS:
        return None

    return tuple(Range(at, at) for at in range(one.low, one.high + 1))


def judge(fact: Fact, constraint: Constraint, types: Types) -> ConstraintResult:
    """Satisfied if every value of ``fact`` satisfies ``constraint``, Violated if none does."""

    prover = _Prover(types)

    try:
        if prover.all_fit(fact, constraint):
            return SATISFIED

        return VIOLATED if prover.none_fits(fact, constraint) else UNKNOWN
    except (_Budget, RecursionError):
        return UNKNOWN


def failing(fact: Fact, constraint: Constraint, types: Types) -> Constraint:
    """The smallest part of a constraint on the value itself that is not satisfied."""

    seen = set()

    while constraint not in seen:
        seen.add(constraint)

        if isinstance(constraint, Named) and isinstance(types.definition(constraint.entity), AllOf):
            constraint = types.definition(constraint.entity)

        if isinstance(constraint, AllOf):
            results = [(judge(fact, part, types), part) for part in constraint.parts]
            wrong = [part for result, part in results if result is VIOLATED]
            unsure = [part for result, part in results if result is UNKNOWN]
            constraint = next(iter((*wrong, *unsure)), constraint)

    return constraint
