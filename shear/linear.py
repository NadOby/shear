"""Sums of unknown integers, and whether what is known about them can be true.

A ``Form`` is a sum such as ``2*a - b + 3``. Its atoms are hashable names of integers
that do not change. A relation is ``("le", form)``, the form is at most 0, or
``("ne", form)``, it is not 0. ``contradictory`` answers True only if no integers satisfy
all relations. A claim is proven by adding its opposite: if that is contradictory, the
claim holds. False means that they can be true, None that the search was given up.

The method looks for numbers that satisfy everything: the simplex method, in exact integers.
If there are none, the relations are contradictory. Equalities are solved first, in integers.
Then it looks for fractions. If it finds some where an integer is needed, or a form that is 0
and must not be, it splits the question in two. A split with an impossible half goes first,
since the search does not grow with it. No relation is forgotten, so one more relation never
hides a contradiction, unless the work reaches its limit.

The search also keeps the reason for each row. From these ``contradiction`` makes a proof, and ``proof.py``
confirms it, so a mistake in the search cannot make a false claim pass (docs/experimental/GH-391.md).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from math import floor, gcd
from typing import Any, Iterable

from .proof import confirmed

WORK = 200_000  # factors made for one answer; a large one counts as several
LOOK = 500  # of these for each time the simplex method starts
BITS = 512  # of a number in a row


@dataclass(frozen=True)
class Form:
    terms: frozenset  # of (atom, factor), without factors of 0
    constant: int = 0

    def __add__(self, other: Form | int) -> Form:
        return self.plus(other, 1)

    def __sub__(self, other: Form | int) -> Form:
        return self.plus(other, -1)

    def plus(self, other: Form | int, times: int) -> Form:
        if isinstance(other, int):
            return Form(self.terms, self.constant + times * other)

        factors = dict(self.terms)

        for atom, factor in other.terms:
            factors[atom] = factors.get(atom, 0) + times * factor

        return Form(
            frozenset((atom, factor) for atom, factor in factors.items() if factor),
            self.constant + times * other.constant,
        )

    def times(self, factor: int) -> Form:
        return NOTHING.plus(self, factor)

    def atoms(self) -> list[Any]:
        return [atom for atom, _ in self.terms]


NOTHING = Form(frozenset())
Relation = tuple[str, Form]


def number(value: int) -> Form:
    return Form(frozenset(), value)


def atom(name: Any) -> Form:
    return Form(frozenset({(name, 1)}))


def less(a: Form, b: Form) -> tuple[Relation, ...]:
    return (("le", a - b + 1),)


def at_most(a: Form, b: Form) -> tuple[Relation, ...]:
    return (("le", a - b),)


def equal(a: Form, b: Form) -> tuple[Relation, ...]:
    return ("le", a - b), ("le", b - a)


def different(a: Form, b: Form) -> tuple[Relation, ...]:
    return (("ne", a - b),)


class _Spent(Exception):
    """Too much work for one answer."""


class _Work:
    def __init__(self, left: int) -> None:
        self.left = left

    def spend(self, factors: int, size: int) -> None:
        """``size`` is the number of bits in a factor."""

        self.left -= factors * (1 + size // 64)

        if self.left < 0:
            raise _Spent


class _Why:
    """Where a row comes from: a sum of other rows, divided by ``by`` and rounded up.

    A row without parts is one that is known: a given one, or one half of a split.
    """

    __slots__ = ("parts", "by")

    def __init__(self, parts: tuple[tuple["_Why", int], ...] = (), by: int = 1) -> None:
        self.parts = parts
        self.by = by


@dataclass
class _Case:
    """One case of the search, for the proof."""

    given: tuple[_Why, ...]  # the rows that are new in this case
    end: tuple[tuple[_Why, int], ...] | None = None  # the rows whose sum cannot be at most 0
    split: tuple[str, Any] | None = None
    cases: tuple["_Case", ...] = ()


Row = tuple[Form, _Why]
Rows = tuple[tuple[int, ...], ...]
Proof = tuple[Any, ...]


@dataclass(frozen=True)
class _Apart:
    """A form that must not be 0. It is the given one with the number ``at``, plus each of ``zeros``
    as often as its number says. A zero is a form that two rows hold at 0 from both sides."""

    form: Form
    at: int
    zeros: tuple[tuple[int, _Why, _Why], ...] = ()

    def half(self, side: int) -> tuple[Form, _Why, _Why]:
        """The row for "at most -1" (``side`` 1) or "at least 1" (-1), with its reason and the new known row."""

        known = _Why()
        parts = tuple((low if times * side > 0 else high, abs(times)) for times, low, high in self.zeros)
        return NOTHING.plus(self.form, side) + 1, _Why(((known, 1), *parts)) if parts else known, known


def _rows(rows: Iterable[Row], case: _Case) -> dict[tuple, tuple[int, _Why]] | None:
    """The greatest constant of each sum, or None if one is above 0 without atoms.

    A row is divided by the common divisor of its factors. The constant is then rounded up,
    because the rest of the sum is an integer.
    """

    held: dict[tuple, tuple[int, _Why]] = {}

    for form, why in rows:
        if not form.terms:
            if form.constant > 0:
                case.end = ((why, 1),)
                return None

            continue

        divisor = gcd(*(factor for _, factor in form.terms))
        terms = tuple(sorted((atom, factor // divisor) for atom, factor in form.terms))
        constant = -(-form.constant // divisor)

        if terms not in held or constant > held[terms][0]:
            held[terms] = constant, why if divisor == 1 else _Why(((why, 1),), divisor)

    return held


def _solved(rows: Iterable[Row], apart: list[_Apart], names: dict[int, Form], case: _Case, work: _Work,
            ) -> tuple[dict[tuple, tuple[int, _Why]], list[_Apart], dict[int, Form]] | None:
    """All without the equalities between ``rows``, or None if no integers satisfy one.

    Fractions can satisfy ``a + b = 2*c`` with ``a - b = 2*d + 1``, integers cannot. So an
    equality is solved in integers. The name with the smallest factor takes over what the
    factors of the others have in common with it, as in Euclid's algorithm. Once its factor
    is 1 the others say what it is, and it is replaced everywhere.

    ``names`` says what a name that took over something stands for, in the names of the question.
    """

    while True:
        held = _rows(rows, case)

        if held is None:
            return None

        work.spend(4 * sum(map(len, held)), 0)  # all are read and sorted

        for terms, (constant, low) in held.items():
            other, high = held.get(tuple((name, -factor) for name, factor in terms), (None, low))

            if other == -constant:
                break
        else:
            return held, apart, names

        name, least = min(terms, key=lambda term: abs(term[1]))
        instead = number(-(constant // least))

        for one, factor in terms:
            if one != name:
                instead -= atom(one).times(factor // least)

        if abs(least) != 1:
            # Only the name changes its meaning, and every row stays the same row.
            meaning = names.get(name, atom(name)) - instead.constant

            for one, factor in instead.terms:
                meaning = meaning.plus(names.get(one, atom(one)), -factor)

            names = {**names, name: meaning}
            instead += atom(name)  # what is left of it

        def put(form: Form) -> tuple[Form, int]:
            """Without the name, and how often the equality was added for it."""

            factor = dict(form.terms).get(name, 0)

            if not factor:
                return form, 0

            work.spend(len(form.terms) + len(instead.terms), form.constant.bit_length() + instead.constant.bit_length())
            return ((form - atom(name).times(factor)).plus(instead, factor),
                    -factor * least if abs(least) == 1 else 0)

        changed = []

        for row, (at_least, why) in held.items():
            form, times = put(Form(frozenset(row), at_least))
            changed.append((form, _Why(((why, 1), (low if times > 0 else high, abs(times)))) if times else why))

        rows, moved = changed, []

        for one in apart:
            form, times = put(one.form)
            moved.append(_Apart(form, one.at, (*one.zeros, (times, low, high)) if times else one.zeros))

        apart = moved


def _point(held: dict[tuple, tuple[int, _Why]], case: _Case, work: _Work) -> dict[int, Fraction] | None:
    """Numbers, maybe fractions, that make each row at most 0. None if there are none.

    Each row gets a name for its distance from 0, which may not be negative. A row says what
    one name is, as ``(factors, constant, divisor)``: the sum of the others, divided. All names
    that are not explained by a row count as 0. While a distance is negative, it changes its
    place with a name in its row that can raise it. If there is none, nothing satisfies the
    row. Taking the first of several always ends.
    """

    atoms = {atom for terms in held for atom, _ in terms}
    first = max(atoms, default=-1) + 1  # the names from here on are distances
    rows = {first + at: ({atom: -factor for atom, factor in terms}, -constant, 1)
            for at, (terms, (constant, _)) in enumerate(held.items())}

    while True:
        low = min((name for name, (_, constant, _) in rows.items() if constant < 0 and name >= first), default=None)

        if low is None:
            return {atom: Fraction(*rows[atom][1:]) if atom in rows else Fraction(0) for atom in atoms}

        factors, constant, divisor = rows.pop(low)
        raising = min((name for name, factor in factors.items() if name < first or factor > 0), default=None)

        if raising is None:
            # divisor * low, minus the others times their factors, which are negative, is the constant.
            whys = [why for _, why in held.values()]
            case.end = ((whys[low - first], divisor), *((whys[name - first], -factor) for name, factor in factors.items()))
            return None

        # divisor * low = factor * raising + others + constant, solved for ``raising``.
        factor = factors[raising]
        sign = 1 if factor > 0 else -1
        made = {name: -sign * other for name, other in factors.items() if name != raising}
        made[low] = sign * divisor
        constant, divisor = -sign * constant, sign * factor
        rows[raising] = made, constant, divisor

        for name, (others, other, by) in rows.items():
            if name == raising or raising not in others:
                continue

            work.spend(len(others) + len(made), by.bit_length() + divisor.bit_length())
            times = others[raising]
            found = {one: value * divisor for one, value in others.items() if one != raising}

            for one, value in made.items():
                found[one] = found.get(one, 0) + times * value

            other, by = other * divisor + times * constant, by * divisor
            common = gcd(other, by, *found.values())
            rows[name] = {one: value // common for one, value in found.items() if value}, other // common, by // common


@dataclass(frozen=True)
class _Found:
    """A case that is still open: its rows without equalities and a point that makes them at most 0."""

    rows: list[Row]
    apart: list[_Apart]
    names: dict[int, Form]
    point: dict[int, Fraction]
    case: _Case


def _look(rows: list[Row], apart: list[_Apart], names: dict[int, Form], case: _Case, work: _Work) -> _Found | None:
    """What is left of a case, or None if it is impossible. Then ``case`` says why."""

    work.spend(LOOK, 0)
    solved = _solved(rows, apart, names, case, work)

    if solved is None:
        return None

    held, apart, names = solved
    point = _point(held, case, work)

    if point is None:
        return None

    # An atom that is in no row can have any value. So it can avoid the few that make a form 0.
    apart = [one for one in apart if point.keys() >= set(one.form.atoms())]
    return _Found([(Form(frozenset(terms), constant), why) for terms, (constant, why) in held.items()],
                  apart, names, point, case)


def _impossible(forms: list[Form], apart: list[Form], work: _Work) -> _Case | None:
    """Why no integers make each of ``forms`` at most 0 and none of ``apart`` 0. None if some do."""

    rows = [(form, _Why()) for form in forms]
    whole = _Case(tuple(why for _, why in rows))
    todo = [_look(rows, [_Apart(form, at) for at, form in enumerate(apart)], {}, whole, work)]

    while todo:
        found = todo.pop()

        if found is None:
            continue

        # What is split, and for each half its row, the reason and the new known row.
        splits: list[tuple[Any, tuple[str, Any], list[tuple[Form, _Why, _Why]]]] = [
            (one, ("apart", one.at), [one.half(1), one.half(-1)]) for one in found.apart
            if one.form.constant + sum(factor * found.point[atom] for atom, factor in one.form.terms) == 0]

        for name, value in found.point.items():
            if value.denominator > 1:
                low, high = _Why(), _Why()
                splits.append((None, ("split", found.names.get(name, atom(name)) - floor(value)), [
                    (atom(name) - floor(value), low, low), (number(floor(value) + 1) - atom(name), high, high)]))

        if not splits:
            return None

        # If one half is impossible the search does not grow. Most forms that must not be 0 have
        # nothing to do with the question, so both their halves are open. They go last from then on.
        tried = set()

        for one, split, sides in splits:
            cases = tuple(_Case((known,)) for _, _, known in sides)
            halves = [_look([*found.rows, (form, why)], found.apart, found.names, case, work)
                      for (form, why, _), case in zip(sides, cases)]

            if None in halves:
                break

            tried.add(None if one is None else one.form)

        found.case.split, found.case.cases = split, cases
        todo += [half and replace(half, apart=sorted(half.apart, key=lambda one: one.form in tried)) for half in halves]

    return whole


def _numbered(relations: Iterable[Relation]) -> list[Relation]:
    """The relations in a fixed order, with numbers as atoms. Names have another hash in each
    process, and work that stops at a limit must stop at the same place each time."""

    relations = list(dict.fromkeys(relations))
    names = sorted({atom for _, form in relations for atom in form.atoms()}, key=repr)
    numbers = {name: at for at, name in enumerate(names)}
    found = sorted((kind, sorted((numbers[atom], factor) for atom, factor in form.terms), form.constant)
                   for kind, form in relations)
    return [(kind, Form(frozenset(terms), constant)) for kind, terms, constant in found]


def _flat(why: _Why, flat: dict[_Why, dict[_Why, int]]) -> dict[_Why, int]:
    """The sum behind a row, from known rows and from rows that were divided. ``flat`` keeps what was found."""

    todo = [why]

    while todo:
        one = todo[-1]
        missing = [part for part, _ in one.parts if part not in flat]

        if one not in flat and not missing:
            total: dict[_Why, int] = {}

            for part, times in one.parts:
                for row, more in ({part: 1} if part.by != 1 or not part.parts else flat[part]).items():
                    total[row] = total.get(row, 0) + times * more

            flat[one] = {row: times for row, times in total.items() if times}

        if missing:
            todo += missing
        else:
            todo.pop()

    return flat[why]


def _used(whole: _Case, flat: dict[_Why, dict[_Why, int]]) -> tuple[set[_Why], list[tuple[str, Any]]]:
    """The reasons that some sum of the proof needs, and its splits."""

    used: set[_Why] = set()
    splits = []
    todo = [whole]

    while todo:
        case = todo.pop()
        todo += case.cases

        if case.split is not None:
            splits.append(case.split)

        needed = [] if case.end is None else [_Why(case.end)]

        while needed:
            new = _flat(needed.pop(), flat).keys() - used
            used |= new
            needed += new

    return used, splits


def _proof(whole: _Case, forms: list[Form], apart: list[Form]) -> tuple[Rows, Rows, Proof]:
    """The forms that the proof needs, and its cases as data, in the form that ``proof.sr`` declares and explains.

    What it does not need is left out. A program can know many things that have nothing to do with a claim.
    """

    flat: dict[_Why, dict[_Why, int]] = {}
    used, splits = _used(whole, flat)
    needed = {why: form for why, form in zip(whole.given, forms) if why in used}
    numbers = {at: number for number, at in enumerate(sorted({at for kind, at in splits if kind == "apart"}))}
    written = [*needed.values(), *(apart[at] for at in numbers), *(what for kind, what in splits if kind == "split")]
    names = sorted({name for form in written for name in form.atoms()})

    def row(form: Form) -> tuple[int, ...]:
        factors = dict(form.terms)
        return (form.constant, *(factors.get(name, 0) for name in names))

    given = {why: (at, row(form)) for at, (why, form) in enumerate(needed.items())}
    todo = [(whole, dict(given))]
    order = []  # each case with its cuts and its sum, before the cases in it

    while todo:
        case, known = todo.pop()
        cuts: list[tuple] = []
        total: tuple[tuple[int, int], ...] = ()

        def parts(why: _Why) -> tuple[tuple[int, int], ...]:
            return tuple(sorted((known[one][0], times) for one, times in _flat(why, flat).items()))

        if case.end is not None:
            end = _Why(case.end)
            needed = [end]

            while needed:
                why = needed[-1]
                missing = [one for one in _flat(why, flat) if one not in known]

                if missing:
                    needed += missing
                    continue

                needed.pop()

                if why is end:
                    total = parts(why)
                elif why not in known:
                    rows = [(known[one][1], times) for one, times in _flat(why, flat).items()]
                    constant, *factors = (sum(one[at] * times for one, times in rows) for at in range(len(names) + 1))
                    new = (-(-constant // why.by), *(factor // why.by for factor in factors))
                    cuts.append((parts(why), why.by, new))
                    known[why] = len(known), new

        order.append((case, tuple(cuts), total))

        if case.split is not None:
            kind, what = case.split
            form = apart[what] + 1 if kind == "apart" else what
            high = number(1) - (apart[what] if kind == "apart" else what)

            for one, new in zip(case.cases, (form, high)):
                todo.append((one, {**known, one.given[0]: (len(known), row(new))}))

    made: dict[int, Proof] = {}

    for case, cuts, total in reversed(order):
        if case.split is None:
            end = ("sum", total)
        else:
            kind, what = case.split
            end = (kind, numbers[what] if kind == "apart" else row(what),
                   *(made.pop(id(one)) for one in case.cases))

        made[id(case)] = cuts, end

    return tuple(new for _, new in given.values()), tuple(row(apart[at]) for at in numbers), made[id(whole)]


def contradiction(relations: Iterable[Relation], work: int = WORK) -> tuple[Rows, Rows, Proof] | bool | None:
    """Why no integers satisfy all of these: the forms of those that are needed, at most 0 and not 0, and the proof.

    False if some integers satisfy them. None if that takes more than ``work``, or if they can be true without
    those that have very large numbers."""

    relations = _numbered(relations)
    small = [(kind, form) for kind, form in relations if max(
        number.bit_length() for number in (form.constant, *(factor for _, factor in form.terms))) <= BITS]
    forms, apart = ([form for kind, form in small if kind == wanted] for wanted in ("le", "ne"))

    try:
        found = _impossible(forms, apart, _Work(work))
    except _Spent:
        return None

    if found is None:
        return False if len(small) == len(relations) else None

    return _proof(found, forms, apart)


def contradictory(relations: Iterable[Relation], work: int = WORK) -> bool | None:
    """Whether no integers satisfy all of these, with a proof that was checked. None if the search gave up."""

    found = contradiction(relations, work)

    if not isinstance(found, tuple):
        return found

    if not confirmed(*found):
        raise AssertionError("the search gave a proof that is wrong")

    return True
