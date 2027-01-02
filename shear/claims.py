"""The code of a function and the contracts of a program, in the form that ``claims.sr`` reads (GH-401).

``claims.sr`` lists every claim that contracts make about the code. This module only describes, and decides
nothing. It does not use ``contracts.py``, which the list is a second opinion about.
"""

from __future__ import annotations

from typing import Any

from .identity import EntityID
from .lang import _decode, _definition_of, _node_at
from .operations import CODE_ROLES, INVALID
from .relations import relation_of
from .state import State


def contracts_of(state: State) -> tuple[Any, ...]:
    """Each function with a contract, as ``Contract`` in ``claims.sr``. The program must be one that loads."""

    found = []

    for _, value in sorted(state.values.items()):
        relation = relation_of(value)

        if relation is not None and relation.kind == "signature":
            params, result, *stored = _decode(relation.payload)
            clauses = dict(*stored)
            found.append((
                relation.roles["function"], tuple(needed is not None for _, needed in params), "requires" in clauses,
                result is not None, "guarantees" in clauses))

    return tuple(found)


def described(state: State, entity: EntityID) -> Any:
    """The body of a function as ``Node`` in ``claims.sr``.

    What a name stands for plays no role, so only the parts of each node are kept.
    """

    made: dict[EntityID, Any] = {}
    opened: set[EntityID] = set()
    body = _definition_of(state.values[entity]).body
    todo = [body]

    while todo:  # not by recursion, because code can be nested deeply
        at = todo[-1]

        if at in made:  # code that is used twice
            todo.pop()
            continue

        node = _node_at(state, entity, at)
        parts: list[Any] = []

        for role in CODE_ROLES.get(node.kind, ()):
            held = node.roles[role]
            parts += held if isinstance(held, tuple) else (held,)

        if left := [part for part in parts if part not in made]:
            opened.add(at)

            if not opened.isdisjoint(left):
                raise ValueError(f"the code of {entity.value} contains itself")

            todo += left
            continue

        todo.pop()
        parts = [made[part] for part in parts]

        if node.kind in ("let", "seq", "if"):
            made[at] = node.kind, *parts
        elif node.kind == "call":
            made[at] = "call", at, node.roles["target"], *parts
        elif node.kind == "closure":
            made[at] = "closure", at, *parts
        elif node.kind in ("raise", INVALID):
            made[at] = "fails", *parts
        else:
            made[at] = "other", at, *parts

    return made[body]


def question(state: State, entity: EntityID) -> tuple[Any, ...]:
    """The arguments for ``claims`` in ``claims.sr`` about one function."""

    contracts = contracts_of(state)
    mine = next((one for one in contracts if one[0] == entity), (entity, (), False, False, False))
    return described(state, entity), mine, contracts


def in_order(found: Any) -> list[Any]:
    """The claims in the answer of ``claims``, the first one first."""

    claims = []

    while found is not None:
        claim, found = found
        claims.append(claim)

    return claims[::-1]
