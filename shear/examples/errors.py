"""Error-handling canary programs (docs/error_handling.md section 11).

``catch`` turns a failure into ``("ok", value)`` or ``("failed", error)``,
and ``raise`` fails with a program's own error. An error is
``(origin, kind, detail, where)``; these programs read only its origin, kind
and detail, since ``where`` names graph-form nodes.
"""

from __future__ import annotations

from .. import EntityID
from ..lang import LanguageError
from . import Example, Raises, Step
from ._support import from_file


def _safe_install() -> Example:
    # Unprefixed names, as in checked_compile: a name inside quoted code is
    # data, so its link name must be the entity's name to survive text.
    power = EntityID("power")
    installers = {
        # Each candidate replaces power(y); only square gives 9 for 3.
        name: EntityID(f"install_{name}") for name in ("crash", "runaway", "double", "square")
    }

    return Example(
        name="safe_install",
        tags=frozenset({"self-modification", "errors"}),
        program=from_file("safe_install"),
        scenarios=(
            (
                Step(installers["crash"], (2, 4), "out_of_range", may_activate=True),
                Step(power, (2,), 1),
                Step(installers["runaway"], (2, 4), "depth_limit", may_activate=True),
                Step(power, (2,), 1),
                Step(installers["double"], (3, 9), "wrong", may_activate=True),
                Step(power, (3,), 1),
                Step(installers["square"], (3, 9), "installed", may_activate=True),
                Step(power, (3,), 9),
            ),
        ),
        description=(
            "Each install_* trials a candidate for power under catch and "
            "installs it only if it returns the expected value. A candidate "
            "that indexes an empty tuple and one that recurses without end "
            "are reported by the kind of their failure and never installed; "
            "a wrong answer is reported as wrong."
        ),
    )


def _account_report() -> Example:
    balance = EntityID("account_report.balance")
    attempts = EntityID("account_report.attempts")
    withdraw_or_refuse = EntityID("account_report.withdraw_or_refuse")

    return Example(
        name="account_report",
        tags=frozenset({"side effects", "errors"}),
        program=from_file("account_report"),
        scenarios=(
            (
                Step(withdraw_or_refuse, (30,), 70, cells={balance: 70, attempts: 1}),
                Step(
                    withdraw_or_refuse,
                    (1000,),
                    ("refused", "violated"),
                    cells={balance: 70, attempts: 2},
                ),
                Step(
                    withdraw_or_refuse,
                    ("ten",),
                    Raises(LanguageError),
                    cells={balance: 70, attempts: 3},
                ),
                Step(withdraw_or_refuse, (70,), 0, cells={balance: 0, attempts: 4}),
            ),
        ),
        description=(
            "withdraw counts the attempt, then writes the balance, whose "
            "IntRange(0, None) constraint refuses an overdraft. "
            "withdraw_or_refuse catches only cell_rejected: an overdraft is "
            "reported as refused with its constraint result and the count it "
            "wrote first stays (no rollback), while withdrawing a string "
            "passes through as the language error it is."
        ),
    )


def _lookup() -> Example:
    find = EntityID("lookup.find")
    find_or = EntityID("lookup.find_or")
    why = EntityID("lookup.why")
    table = (("a", 1), ("b", 2))
    malformed_pair = (("a",),)

    return Example(
        name="lookup",
        tags=frozenset({"data", "errors"}),
        program=from_file("lookup"),
        scenarios=(
            (
                Step(find, ("b", table), 2),
                Step(find, ("z", table), Raises(LanguageError)),
                Step(find_or, ("z", table, 0), 0),
                Step(find_or, ("b", table, 0), 2),
                Step(
                    find_or,
                    ("a", malformed_pair, 0),
                    Raises(LanguageError),
                ),
                Step(
                    find_or,
                    ("a", (7,), 0),
                    Raises(LanguageError),
                ),
                Step(
                    why,
                    ("z", table),
                    ("program", "missing", (("key", "z"),)),
                ),
                Step(
                    why,
                    ("a", malformed_pair),
                    (
                        "language",
                        "out_of_range",
                        (
                            ("index", 1),
                            ("length", 1),
                            ("operation", "item"),
                        ),
                    ),
                ),
                Step(
                    why,
                    ("a", (7,)),
                    (
                        "language",
                        "wrong_kind",
                        (
                            ("expected", "indexable"),
                            ("got", "int"),
                            ("operation", "item"),
                        ),
                    ),
                ),
            ),
        ),
        description=(
            "find raises its own missing error with the key as detail. "
            "find_or catches only missing and falls back to a default. "
            "A pair missing its value produces out_of_range; a scalar "
            "used as a pair produces wrong_kind. Neither failure is "
            "silently converted into the default. why preserves the "
            "origin, kind, and structured detail of each failure."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _safe_install(),
    _account_report(),
    _lookup(),
)
