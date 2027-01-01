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
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import floor, gcd
from typing import Any, Iterable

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


def _rows(forms: Iterable[Form]) -> dict[tuple, int] | None:
    """The greatest constant of each sum, or None if one is above 0 without atoms.

    A row is divided by the common divisor of its factors. The constant is then rounded up,
    because the rest of the sum is an integer.
    """

    held: dict[tuple, int] = {}

    for form in forms:
        if not form.terms:
            if form.constant > 0:
                return None

            continue

        divisor = gcd(*(factor for _, factor in form.terms))
        terms = tuple(sorted((atom, factor // divisor) for atom, factor in form.terms))
        constant = -(-form.constant // divisor)
        held[terms] = max(constant, held.get(terms, constant))

    return held


def _solved(forms: Iterable[Form], apart: list[Form], work: _Work) -> tuple[dict[tuple, int], list[Form]] | None:
    """Both without the equalities between ``forms``, or None if no integers satisfy one.

    Fractions can satisfy ``a + b = 2*c`` with ``a - b = 2*d + 1``, integers cannot. So an
    equality is solved in integers. The name with the smallest factor takes over what the
    factors of the others have in common with it, as in Euclid's algorithm. Once its factor
    is 1 the others say what it is, and it is replaced everywhere.
    """

    while True:
        held = _rows(forms)

        if held is None:
            return None

        work.spend(4 * sum(map(len, held)), 0)  # all are read and sorted

        for terms, constant in held.items():
            if held.get(tuple((name, -factor) for name, factor in terms)) == -constant:
                break
        else:
            return held, apart

        name, least = min(terms, key=lambda term: abs(term[1]))
        instead = number(-(constant // least))

        for one, factor in terms:
            if one != name:
                instead -= atom(one).times(factor // least)

        if abs(least) != 1:
            instead += atom(name)  # what is left of it

        def put(form: Form) -> Form:
            factor = dict(form.terms).get(name, 0)

            if not factor:
                return form

            work.spend(len(form.terms) + len(instead.terms), form.constant.bit_length() + instead.constant.bit_length())
            return (form - atom(name).times(factor)).plus(instead, factor)

        forms = [put(Form(frozenset(row), at_least)) for row, at_least in held.items()]
        apart = [put(form) for form in apart]


def _point(held: dict[tuple, int], work: _Work) -> dict[int, Fraction] | None:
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
            for at, (terms, constant) in enumerate(held.items())}

    while True:
        low = min((name for name, (_, constant, _) in rows.items() if constant < 0 and name >= first), default=None)

        if low is None:
            return {atom: Fraction(*rows[atom][1:]) if atom in rows else Fraction(0) for atom in atoms}

        factors, constant, divisor = rows.pop(low)
        raising = min((name for name, factor in factors.items() if name < first or factor > 0), default=None)

        if raising is None:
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


def _look(forms: list[Form], apart: list[Form], work: _Work) -> tuple[list[Form], list[Form], dict[int, Fraction]] | None:
    """Both without equalities and a point that makes ``forms`` at most 0, or None if there is none."""

    work.spend(LOOK, 0)
    solved = _solved(forms, apart, work)

    if solved is None:
        return None

    held, apart = solved
    point = _point(held, work)

    if point is None:
        return None

    # An atom that is in no row can have any value. So it can avoid the few that make a form 0.
    apart = [form for form in apart if point.keys() >= set(form.atoms())]
    return [Form(frozenset(terms), constant) for terms, constant in held.items()], apart, point


def _impossible(forms: list[Form], apart: list[Form], work: _Work) -> bool:
    """Whether no integers make each of ``forms`` at most 0 and none of ``apart`` 0."""

    todo = [_look(forms, apart, work)]

    while todo:
        found = todo.pop()

        if found is None:
            continue

        forms, apart, point = found
        splits = [(form, form + 1, NOTHING - form + 1) for form in apart
                  if form.constant + sum(factor * point[atom] for atom, factor in form.terms) == 0]
        splits += [(None, atom(name) - floor(value), number(floor(value) + 1) - atom(name))
                   for name, value in point.items() if value.denominator > 1]

        if not splits:
            return False

        # If one half is impossible the search does not grow. Most forms that must not be 0 have
        # nothing to do with the question, so both their halves are open. They go last from then on.
        tried = set()

        for form, *sides in splits:
            halves = [_look([*forms, side], apart, work) for side in sides]

            if None in halves:
                break

            tried.add(form)

        todo += [half and (half[0], sorted(half[1], key=tried.__contains__), half[2]) for half in halves]

    return True


def _numbered(relations: Iterable[Relation]) -> list[Relation]:
    """The relations in a fixed order, with numbers as atoms. Names have another hash in each
    process, and work that stops at a limit must stop at the same place each time."""

    relations = list(dict.fromkeys(relations))
    names = sorted({atom for _, form in relations for atom in form.atoms()}, key=repr)
    numbers = {name: at for at, name in enumerate(names)}
    found = sorted((kind, sorted((numbers[atom], factor) for atom, factor in form.terms), form.constant)
                   for kind, form in relations)
    return [(kind, Form(frozenset(terms), constant)) for kind, terms, constant in found]


def contradictory(relations: Iterable[Relation], work: int = WORK) -> bool | None:
    """Whether no integers satisfy all of these. None if that takes more than ``work``, or if
    they can be true without those that have very large numbers."""

    relations = _numbered(relations)
    small = [(kind, form) for kind, form in relations if max(
        number.bit_length() for number in (form.constant, *(factor for _, factor in form.terms))) <= BITS]

    try:
        return _impossible([form for kind, form in small if kind == "le"],
                           [form for kind, form in small if kind == "ne"], _Work(work)) or (
            False if len(small) == len(relations) else None)
    except _Spent:
        return None
