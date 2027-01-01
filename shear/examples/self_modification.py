"""Self-modification-tagged canary programs (docs/corpus.md section 3)."""

from __future__ import annotations

from .. import EntityID
from . import Example, Step
from ._support import from_file


def _power_compiler() -> Example:
    power = EntityID("power")
    compile_ = EntityID("compile")

    return Example(
        name="power_compiler",
        tags=frozenset({"self-modification"}),
        program=from_file("power_compiler"),
        scenarios=(
            (
                Step(power, (3,), 1),
                Step(compile_, (3,), None, may_activate=True),
                Step(power, (3,), 27),
            ),
        ),
        description=(
            "compile(n) generates x^n by quote/unquote and installs it as "
            "power by activation; the later power(3) call shows the new "
            "code."
        ),
    )


def _checked_compile() -> Example:
    power = EntityID("power")
    checked_compile = EntityID("checked_compile")

    return Example(
        name="checked_compile",
        tags=frozenset({"self-modification"}),
        program=from_file("checked_compile"),
        scenarios=(
            (
                Step(checked_compile, (3, 2, 8), True, may_activate=True),
                Step(power, (3,), 27),
                Step(checked_compile, (2, 2, 5), False, may_activate=True),
                Step(power, (3,), 27),
            ),
        ),
        description=(
            "checked_compile trials a candidate against an expected value "
            "before installing it; a candidate that fails the trial (2^2 "
            "is not 5) is never activated, and power(3) still shows the "
            "earlier install."
        ),
    )


def _replace_self() -> Example:
    replace_self = EntityID("replace_self")

    return Example(
        name="replace_self",
        tags=frozenset({"self-modification"}),
        program=from_file("replace_self"),
        scenarios=(
            (
                Step(replace_self, (), "old", may_activate=True),
                Step(replace_self, (), "new"),
            ),
        ),
        description=(
            "A function that installs a new version of itself but "
            "finishes its own running call with the old body; the next "
            "call runs and returns from the new code."
        ),
    )


EXAMPLES: tuple[Example, ...] = (
    _power_compiler(),
    _checked_compile(),
    _replace_self(),
)
