"""Independent true-side nesting for the offline #188 comparison."""

from shear import EntityID
from shear.examples import Example, Step
from shear.examples._support import program
from shear.lang import Function


def _early_margin() -> Example:
    entry = EntityID("early_margin")
    arrival = ("arg", "arrival")
    fallback = ("arg", "fallback")
    deadline = ("arg", "deadline")
    body = (
        "if",
        ("lt", arrival, deadline),
        (
            "if",
            ("lt", fallback, arrival),
            ("sub", deadline, arrival),
            fallback,
        ),
        arrival,
    )
    return Example(
        name=entry.value,
        tags=frozenset({"control"}),
        program=program({entry: Function(("arrival", "fallback", "deadline"), body)}),
        scenarios=(
            (
                Step(entry, (-3, -8, 7), 10),
                Step(entry, (2, -8, 7), 5),
                Step(entry, (-8, -3, 7), -3),
                Step(entry, (7, -8, -3), 7),
                Step(entry, (7, -8, 7), 7),
                Step(entry, (2, 2, 7), 2),
            ),
        ),
        description="Return arrival if late or on time, otherwise margin or fallback.",
    )


VARIANT = _early_margin()
