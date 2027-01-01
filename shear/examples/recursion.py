"""Recursion-tagged canary programs (docs/corpus.md section 3).

The language has no modulo or division operator (only ``add``, ``sub`` and
``mul``), so ``gcd`` uses subtraction-based Euclid, and the Collatz example
builds its own even/odd test and halving out of recursive subtraction by 2.
"""

from __future__ import annotations

from .. import EntityID
from . import Example, Step
from ._support import from_file


def _factorial() -> Example:
    entry = EntityID("factorial")

    return Example(
        name="factorial",
        tags=frozenset({"recursion"}),
        program=from_file("factorial"),
        scenarios=(
            (
                Step(entry, (0,), 1),
                Step(entry, (1,), 1),
                Step(entry, (5,), 120),
                Step(entry, (7,), 5040),
            ),
        ),
        description="n! by straightforward recursion on n.",
    )


def _fibonacci() -> Example:
    entry = EntityID("fibonacci")

    return Example(
        name="fibonacci",
        tags=frozenset({"recursion"}),
        program=from_file("fibonacci"),
        scenarios=(
            (
                Step(entry, (0,), 0),
                Step(entry, (1,), 1),
                Step(entry, (10,), 55),
            ),
        ),
        description="Naive doubly-recursive Fibonacci.",
    )


def _sum_to_n() -> Example:
    entry = EntityID("sum_to_n")

    return Example(
        name="sum_to_n",
        tags=frozenset({"recursion"}),
        program=from_file("sum_to_n"),
        scenarios=(
            (
                Step(entry, (0,), 0),
                Step(entry, (10,), 55),
                Step(entry, (100,), 5050),
            ),
        ),
        description="1 + 2 + ... + n by recursion.",
    )


def _gcd() -> Example:
    entry = EntityID("gcd")

    return Example(
        name="gcd",
        tags=frozenset({"recursion"}),
        program=from_file("gcd"),
        scenarios=(
            (
                Step(entry, (48, 18), 6),
                Step(entry, (0, 5), 5),
                Step(entry, (7, 0), 7),
            ),
        ),
        description=(
            "Euclid's algorithm by repeated subtraction, since the "
            "language has no modulo operator."
        ),
    )


def _collatz_step_count() -> Example:
    entry = EntityID("collatz_step_count")

    return Example(
        name="collatz_step_count",
        tags=frozenset({"recursion"}),
        program=from_file("collatz_step_count"),
        scenarios=(
            (
                Step(entry, (1,), 0),
                Step(entry, (6,), 8),
                Step(entry, (12,), 9),
            ),
        ),
        description=(
            "Steps to reach 1 under the Collatz map. Even/odd and halving "
            "are themselves recursive since there is no modulo or division "
            "operator."
        ),
    )


def _deep_loop() -> Example:
    sum_loop = EntityID("sum_loop")
    sum_via_apply = EntityID("sum_via_apply")
    is_even = EntityID("is_even")
    n, acc = ("arg", "n"), ("arg", "acc")

    return Example(
        name="deep_loop",
        tags=frozenset({"recursion", "higher order"}),
        program=from_file("deep_loop"),
        scenarios=(
            (
                Step(sum_loop, (0, 0), 0),
                Step(sum_loop, (10, 0), 55),
                Step(sum_loop, (5000, 0), 12502500),
                Step(sum_loop, (20000, 0), 200010000),
                Step(sum_via_apply, (5000,), 12502500),
                Step(is_even, (3000,), True),
                Step(is_even, (3001,), False),
            ),
        ),
        description=(
            "Tail-recursive loops far deeper than the interpreter's stack: "
            "a call, an apply of a reference to itself, and two functions "
            "calling each other, each thousands of calls deep."
        ),
    )


def _deep_recursion() -> Example:
    entry = EntityID("deep_sum")

    return Example(
        name="deep_recursion",
        tags=frozenset({"recursion"}),
        program=from_file("deep_recursion"),
        scenarios=(
            (
                Step(entry, (0,), 0),
                Step(entry, (10,), 55),
                Step(entry, (1000,), 500500),
                Step(entry, (10000,), 50005000),
            ),
        ),
        description=(
            "1 + 2 + ... + n by recursion that is not a tail call, "
            "thousands of calls deep: the pending additions of every call "
            "wait on the stack, which is not the host's stack."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _factorial(),
    _fibonacci(),
    _sum_to_n(),
    _gcd(),
    _collatz_step_count(),
    _deep_loop(),
    _deep_recursion(),
)
