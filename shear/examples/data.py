"""Data-tagged canary programs (docs/corpus.md section 3, tier 2)."""

from __future__ import annotations

from .. import EntityID
from ..lang import LanguageError
from . import Example, Raises, Step
from ._support import from_file


def _insertion_sort() -> Example:
    insert = EntityID("insert")
    sort = EntityID("insertion_sort")

    return Example(
        name="insertion_sort",
        tags=frozenset({"data"}),
        program=from_file("insertion_sort"),
        scenarios=(
            (
                Step(insert, (3, (1, 2, 4, 5)), (1, 2, 3, 4, 5)),
                Step(sort, ((),), ()),
                Step(sort, ((7,),), (7,)),
                Step(sort, ((3, 1, 2),), (1, 2, 3)),
                Step(sort, ((5, 2, 4, 6, 1, 3),), (1, 2, 3, 4, 5, 6)),
                Step(sort, ((4, 3, 2, 1),), (1, 2, 3, 4)),
                Step(sort, ((2, 1, 2, 1, -3, 0),), (-3, 0, 1, 1, 2, 2)),
            ),
        ),
        description=(
            "Insertion sort of a tuple of ints of unknown length: insert "
            "puts one element into a sorted tuple, and the sort inserts the "
            "head into the sorted tail. Walks the data with len, item, "
            "slice and concat."
        ),
    )


def _let_bindings() -> Example:
    counter = EntityID("counter")
    roots = EntityID("real_roots")
    bump_twice = EntityID("bump_twice")
    shadow = EntityID("shadow")
    a, b, c, d = ("arg", "a"), ("arg", "b"), ("arg", "c"), ("arg", "d")

    return Example(
        name="let_bindings",
        tags=frozenset({"data", "side effects"}),
        program=from_file("let_bindings"),
        scenarios=(
            (
                Step(roots, (1, 0, 1), 0),
                Step(roots, (1, 2, 1), 1),
                Step(roots, (1, 3, 2), 2),
                Step(roots, (2, -3, 1), 2),
                Step(bump_twice, (), 2, cells={counter: 1}),
                Step(bump_twice, (), 4, cells={counter: 2}),
                Step(shadow, (5,), Raises(LanguageError)),
            ),
        ),
        description=(
            "let names an intermediate value: the discriminant of a "
            "quadratic is computed once and used three times, and a "
            "side-effecting bound expression runs exactly once. A let that "
            "reuses a parameter's name is rejected."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _insertion_sort(),
    _let_bindings(),
)
