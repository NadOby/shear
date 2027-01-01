"""Sums of unknown integers, and whether what is known about them can be true.

A ``Form`` is a sum such as ``2*a - b + 3``. Its atoms are hashable names of integers
that do not change. A relation is ``("le", form)``, the form is at most 0, or
``("ne", form)``, it is not 0. ``contradictory`` answers True only if no integers satisfy
all relations. A claim is proven by adding its opposite: if that is contradictory, the
claim holds. False means that nothing was found.

The method is Fourier-Motzkin elimination: two rows with opposite signs of an atom give a
row without it. Rows are divided by the common divisor of their factors and rounded, which
uses that the atoms are integers.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import gcd
from typing import Any, Iterable, Iterator

ROWS = 200  # kept at a time; the others are forgotten
STEPS = 10_000  # rows made for one answer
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


class _Rows:
    """Rows ``terms + constant <= 0``, with the greatest constant for the same terms."""

    def __init__(self, steps: Iterator[int]) -> None:
        self.held: dict[frozenset, int] = {}
        self.false = False
        self.steps = steps

    def add(self, form: Form) -> None:
        if next(self.steps, None) is None:
            raise _Spent

        terms, constant = form.terms, form.constant

        if not terms:
            self.false = self.false or constant > 0
            return

        divisor = gcd(*(factor for _, factor in terms))

        if divisor > 1:
            terms = frozenset((atom, factor // divisor) for atom, factor in terms)
            constant = -(-constant // divisor)

        if constant.bit_length() > BITS or any(factor.bit_length() > BITS for _, factor in terms):
            return

        if terms in self.held:
            self.held[terms] = max(constant, self.held[terms])
        elif len(self.held) < ROWS:
            self.held[terms] = constant


def _no_solution(forms: Iterable[Form], steps: Iterator[int]) -> bool:
    rows = _Rows(steps)

    for form in forms:
        rows.add(form)

    while rows.held and not rows.false:
        above: dict[Any, int] = {}
        below: dict[Any, int] = {}

        for terms in rows.held:
            for name, factor in terms:
                side = above if factor > 0 else below
                side[name] = side.get(name, 0) + 1

        # The atom that makes the fewest new rows goes first.
        chosen = min(dict.fromkeys((*above, *below)), key=lambda name: above.get(name, 0) * below.get(name, 0))
        up: list[tuple[int, Form]] = []
        down: list[tuple[int, Form]] = []
        old, rows.held = rows.held, {}

        for terms, constant in old.items():
            factor = next((factor for name, factor in terms if name == chosen), 0)

            if factor:
                (up if factor > 0 else down).append((abs(factor), Form(terms, constant)))
            else:
                rows.held[terms] = constant

        for a, high in up:
            for b, low in down:
                rows.add(high.times(b).plus(low, a))

    return rows.false


def _numbered(relations: Iterable[Relation]) -> list[Relation]:
    """The relations in a fixed order, with numbers as atoms. Names have another hash in each
    process, and work that stops at a limit must stop at the same place each time."""

    relations = list(dict.fromkeys(relations))
    names = sorted({atom for _, form in relations for atom in form.atoms()}, key=repr)
    numbers = {name: at for at, name in enumerate(names)}
    found = sorted((kind, sorted((numbers[atom], factor) for atom, factor in form.terms), form.constant)
                   for kind, form in relations)
    return [(kind, Form(frozenset(terms), constant)) for kind, terms, constant in found]


def contradictory(relations: Iterable[Relation], work: int = STEPS) -> bool:
    """Whether no integers satisfy all of these. ``work`` limits the rows that are made."""

    relations = _numbered(relations)
    forms = [form for kind, form in relations if kind == "le"]
    apart = [form for kind, form in relations if kind == "ne"]
    steps = iter(range(work))

    try:
        if _no_solution(forms, steps):
            return True

        # What is not 0 and cannot be above 0 is below it, and the other way round.
        while True:
            left = []

            for form in apart:
                if _no_solution((*forms, NOTHING - form + 1), steps):
                    forms.append(form + 1)
                elif _no_solution((*forms, form + 1), steps):
                    forms.append(NOTHING - form + 1)
                else:
                    left.append(form)

            if len(left) == len(apart):
                return False

            if _no_solution(forms, steps):
                return True

            apart = left
    except _Spent:
        return False
