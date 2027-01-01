"""Higher-order canary programs (docs/corpus.md section 3, tier 2).

A function is passed as a reference, ``("ref", link)``, an ``EntityID`` that
``("apply", f, ...)`` calls (language_data.md section 3). A step may pass one
as an argument.
"""

from __future__ import annotations

from .. import EntityID
from ..lang import LanguageError
from . import Example, Raises, Step
from ._support import from_file


def _map() -> Example:
    map_ = EntityID("map")
    double = EntityID("double")
    square = EntityID("square")
    size = EntityID("size")
    f, t = ("arg", "f"), ("arg", "t")

    return Example(
        name="map",
        tags=frozenset({"data", "higher order"}),
        program=from_file("map"),
        scenarios=(
            (
                Step(map_, (double, (1, 2, 3)), (2, 4, 6)),
                Step(map_, (square, (1, 2, 3, 4)), (1, 4, 9, 16)),
                Step(map_, (size, ((1, 2), (), (3,))), (2, 0, 1)),
                Step(map_, (double, ()), ()),
                Step(map_, (5, (1,)), Raises(LanguageError)),
            ),
        ),
        description=(
            "map(f, t) applies the function f refers to to every element "
            "of t; the step passes double, square and size as references. "
            "Applying something that is not a function reference raises."
        ),
    )


def _fold() -> Example:
    fold = EntityID("fold")
    plus = EntityID("plus")
    times = EntityID("times")
    minus = EntityID("minus")
    f, acc, t = ("arg", "f"), ("arg", "acc"), ("arg", "t")
    a, b = ("arg", "a"), ("arg", "b")

    return Example(
        name="fold",
        tags=frozenset({"data", "higher order"}),
        program=from_file("fold"),
        scenarios=(
            (
                Step(fold, (plus, 0, (1, 2, 3, 4)), 10),
                Step(fold, (times, 1, (1, 2, 3, 4, 5)), 120),
                Step(fold, (minus, 0, (1, 2, 3)), -6),
                Step(fold, (plus, 7, ()), 7),
                Step(fold, (plus, 0, tuple(range(1500))), 1124250),
            ),
        ),
        description=(
            "fold(f, acc, t) combines the elements of t into acc from the "
            "left. minus shows the order: ((0 - 1) - 2) - 3. The last step "
            "folds 1500 elements, deeper than the interpreter's stack "
            "allows without tail calls."
        ),
    )


def _sort_swap() -> Example:
    data = EntityID("data")
    sort_data = EntityID("sort_data")
    swap_order = EntityID("swap_order")
    before, x, s = ("arg", "before"), ("arg", "x"), ("arg", "s")
    t, rest = ("arg", "t"), ("arg", "rest")
    ascending = (1, 1, 2, 3, 4, 5, 6, 9)
    descending = (9, 6, 5, 4, 3, 2, 1, 1)

    return Example(
        name="sort_swap",
        tags=frozenset({"data", "higher order", "self-modification"}),
        program=from_file("sort_swap"),
        scenarios=(
            (
                Step(sort_data, (), ascending, cells={data: ascending}),
                Step(swap_order, (), None, may_activate=True, cells={data: ascending}),
                Step(sort_data, (), descending, cells={data: descending}),
            ),
        ),
        description=(
            "sort_data sorts the tuple in a cell with the function that "
            "order refers to. swap_order activates a different order "
            "between two runs; the data stays in its cell, and the next "
            "sort_data uses the new ordering."
        ),
    )


def _map_long_tuple() -> Example:
    map_ = EntityID("map")
    double = EntityID("double")
    square = EntityID("square")
    f, t = ("arg", "f"), ("arg", "t")
    long = tuple(range(1000))
    longer = tuple(range(2000))

    return Example(
        name="map_long_tuple",
        tags=frozenset({"data", "higher order", "recursion"}),
        program=from_file("map_long_tuple"),
        scenarios=(
            (
                Step(map_, (double, long), tuple(2 * x for x in long)),
                Step(map_, (square, longer), tuple(x * x for x in longer)),
            ),
        ),
        description=(
            "map over tuples of a thousand and two thousand elements: "
            "recursion that is not a tail call, as deep as the tuple is "
            "long. It once failed from about 200 elements, when a call "
            "used the host's stack (the wanted program of the same name)."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _map(),
    _fold(),
    _sort_swap(),
    _map_long_tuple(),
)
