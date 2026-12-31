"""The conditions and policies of a ``with`` block (docs/checked_types.md section 7).

A condition is an expression that answers true or false about the parameters of a
function, and about ``result`` in a guarantee. It is stored as data, in the input form of
code (docs/first_program.md section 2), beside the types of the function. It can use what
always ends and has no effect: no calls and no cells.

The check that runs with a program is an ordinary SHEAR function made from a condition.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Iterable, Iterator, Mapping

from .canonical import canonical_serialize, canonicalize

RESULT = "result"  # the name of the result in a guarantee
REFUSE, CHECK = "refuse", "check"

# The operations a condition may use, with their operands.
OPERANDS: Mapping[str, tuple[str, ...]] = {
    **dict.fromkeys(("add", "sub", "mul", "lt", "eq", "concat"), ("left", "right")),
    "len": ("tuple",), "item": ("tuple", "index"), "slice": ("tuple", "start", "stop"),
    "inspect": ("value",), "if": ("cond", "then", "else"),
}
_REFUSED = {
    "call": "call a function", "apply": "call a function", "applyv": "call a function",
    "read": "read a cell", "write": "write a cell",
}


@dataclass(frozen=True)
class Clauses:
    """What a ``with`` block says. None stands for a clause that is not written."""

    requires: Any = None
    guarantees: Any = None
    on_unknown: str | None = None

    def written(self) -> tuple[tuple[str, Any], ...]:
        """The clauses as they are stored."""

        return tuple((name, held) for name in NAMES if (held := getattr(self, name)) is not None)


NAMES = tuple(Clauses.__dataclass_fields__)
NO_CLAUSES = Clauses()


def problem(node: Any, names: Iterable[str]) -> str | None:
    """Why input-form code is not a condition over ``names``, or None if it is one."""

    names, todo = frozenset(names), [node]

    while todo:
        one = todo.pop()

        if not isinstance(one, tuple) or not one or not isinstance(one[0], str):
            return "a condition is an expression"

        kind, *parts = one

        if kind == "tuple":
            todo += parts
        elif kind in OPERANDS:
            if len(parts) != len(OPERANDS[kind]):
                return f"{kind} takes {len(OPERANDS[kind])} operand(s)"

            todo += parts
        elif kind == "lit" and len(parts) == 1:
            pass
        elif kind == "arg" and len(parts) == 1:
            if not isinstance(parts[0], str) or parts[0] not in names:
                return f"a condition cannot use the name {parts[0]!r}"
        else:
            return f"a condition cannot {_REFUSED.get(kind, f'use {kind}')}"

    return None


def read_clauses(stored: Any, params: tuple[str, ...]) -> Clauses:
    """The clauses of a stored signature. Raises ValueError if they mean nothing."""

    if not isinstance(stored, tuple) or not all(isinstance(one, tuple) and len(one) == 2 for one in stored):
        raise ValueError("clauses are pairs")

    found = dict(stored)

    if len(found) != len(stored) or not set(found) <= set(NAMES):
        raise ValueError("unknown or repeated clause")

    if found.get("on_unknown") not in (None, REFUSE, CHECK):
        raise ValueError("unknown policy")

    for name, names in (("requires", params), ("guarantees", (*params, RESULT))):
        if name in found and problem(found[name], names) is not None:
            raise ValueError("not a condition")

    if "guarantees" in found and RESULT in params:
        raise ValueError("a parameter takes the name of the result")

    return Clauses(**found)


# -- code that a condition stands for ---------------------------------------------------


@dataclass(frozen=True, eq=False)
class Code:
    """A condition in the shape of graph nodes, which the checker follows. Each part is
    its own identity."""

    kind: str
    roles: Mapping[str, Any]
    payload: Any
    source: Any  # the same in the input form


def code_of(node: Any) -> Code:
    kind, *parts = node

    if kind in ("lit", "arg"):
        return Code(kind, {}, canonicalize(parts[0]), node)

    made = tuple(map(code_of, parts))
    return Code(kind, {"items": made} if kind == "tuple" else dict(zip(OPERANDS[kind], made)), None, node)


def parts_of(node: Any) -> Iterator[Any]:
    """The conditions that ``and`` joins, in order. Each may rely on those before it."""

    while node[0] == "if" and node[3][0] == "lit" and node[3][1] is False:
        yield from parts_of(node[1])
        node = node[2]

    yield node


# -- the check while a program runs -----------------------------------------------------

_CHECKS: OrderedDict[bytes, Any] = OrderedDict()
_KEPT = 256


def check_of(params: tuple[str, ...], condition: Any) -> Any:
    """A program with the function ``check``, which answers whether ``condition`` holds."""

    from .identity import EntityID
    from .lang import Function, load
    from .runtime import Runtime
    from .state import State
    from .values import Value

    key = canonical_serialize((params, condition))

    if key not in _CHECKS:
        entity = EntityID("check")
        _CHECKS[key] = Runtime(load(State.create({entity: Value.create(entity, Function(params, condition))})))

    _CHECKS.move_to_end(key)

    while len(_CHECKS) > _KEPT:
        _CHECKS.popitem(last=False)

    return _CHECKS[key]


def holds(params: tuple[str, ...], condition: Any, args: Iterable[Any]) -> bool | None:
    """Whether a condition holds for these arguments, or None if it cannot be answered."""

    from .identity import EntityID
    from .lang import LanguageError, run

    try:
        answer = run(check_of(params, condition), EntityID("check"), *args)
    except (LanguageError, RecursionError):
        return None

    return answer if isinstance(answer, bool) else None
