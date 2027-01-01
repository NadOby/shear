"""Side-effect-tagged canary programs (docs/corpus.md section 3)."""

from __future__ import annotations

from .. import CellContentRejected, EntityID
from . import Example, Raises, Step
from ._support import from_file


def _counter() -> Example:
    cell = EntityID("counter.cell")
    increment = EntityID("counter.increment")

    return Example(
        name="counter",
        tags=frozenset({"side effects"}),
        program=from_file("counter"),
        scenarios=(
            (
                Step(increment, (), 1, cells={cell: 1}),
                Step(increment, (), 2, cells={cell: 2}),
                Step(increment, (), 3, cells={cell: 3}),
            ),
        ),
        description="A cell that accumulates across calls.",
    )


def _account() -> Example:
    balance = EntityID("account.balance")
    deposit = EntityID("account.deposit")
    withdraw = EntityID("account.withdraw")
    balance_of = EntityID("account.balance_of")

    return Example(
        name="account",
        tags=frozenset({"side effects"}),
        program=from_file("account"),
        scenarios=(
            (
                Step(deposit, (100,), 100, cells={balance: 100}),
                Step(withdraw, (30,), 70, cells={balance: 70}),
                Step(withdraw, (1000,), Raises(CellContentRejected)),
                Step(balance_of, (), 70, cells={balance: 70}),
            ),
        ),
        description=(
            "A balance cell whose IntRange(0, None) constraint rejects an "
            "overdraft; the rejected withdrawal leaves the balance "
            "unchanged."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _counter(),
    _account(),
)
