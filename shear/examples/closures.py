"""Lexical-closure canary programs (docs/closures.md, roadmap task 17)."""

from __future__ import annotations

from .. import EntityID
from . import Example, Step
from ._support import from_file


def _make_adder() -> Example:
    apply_adder = EntityID("apply_adder")


    return Example(
        name="make_adder",
        tags=frozenset({
            "data",
            "higher order",
        }),
        program=from_file("make_adder"),
        scenarios=(
            (
                Step(
                    apply_adder,
                    (4, 3),
                    7,
                ),
                Step(
                    apply_adder,
                    (-5, 12),
                    7,
                ),
            ),
        ),
        description=(
            "make_adder(n) returns an anonymous function that captures n "
            "by value and adds it to its argument after the creating call "
            "has returned."
        ),
    )


def _compose() -> Example:
    run_compose = EntityID("run_compose")
    run_two_closures = EntityID("run_two_closures")


    return Example(
        name="compose",
        tags=frozenset({
            "data",
            "higher order",
        }),
        program=from_file("compose"),
        scenarios=(
            (
                Step(
                    run_compose,
                    (2, 3),
                    8,
                ),
                Step(
                    run_two_closures,
                    (2, 3, 1),
                    6,
                ),
            ),
        ),
        description=(
            "compose(f, g) returns a closure capturing both callable "
            "values. One scenario captures a function reference and a "
            "closure; the other captures two closures."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _make_adder(),
    _compose(),
  )
