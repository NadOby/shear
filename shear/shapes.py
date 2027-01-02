"""The code, types and contracts of a function in the form that ``shapes.sr`` reads (GH-406).

``shapes.sr`` checks what ``evidence.py`` found about the values in a function. It believes what stands here:
which code there is, what a type means, and what an operation gives that it does not work out itself. So this
module only describes. It uses nothing from ``contracts.py`` and ``facts.py``, which the check is about.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from .canonical import canonicalize
from .cells import cell_declaration
from .constraints import (
    AllOf, AnyOf, Constraint, IntRange, IsKind, Length, Named, OneOf, Part, Rest, constraint_of, kind_of,
)
from .identity import EntityID
from .lang import _decode, _definition_of, _node_at
from .operations import CODE_ROLES, INVALID
from .relations import relation_of
from .state import State

Shape = tuple[Any, ...]
Union = tuple[Shape, ...]

ANY: Shape = ("any",)
NONE: Shape = ("exact", None, "none")
TRUE: Shape = ("exact", True, "bool")
FALSE: Shape = ("exact", False, "bool")
INT: Shape = ("range", None, None)
TUPLE: Shape = ("list", (None, (ANY,), ()))
# The kinds whose values have no finer shape.
PLAIN = ("bytes", "cell", "closure", "constraint", "entity_id", "function", "list", "map", "relation", "state_id", "str", "version_id")
EVERYTHING: Union = (*(("kind", kind) for kind in PLAIN), NONE, FALSE, TRUE, INT, TUPLE)


class Inexact(ValueError):
    """A type that no shape says exactly. ``shapes.sr`` can say nothing about a function that uses it."""


def exact(content: Any) -> Shape:
    """The shape of one value."""

    content = canonicalize(content)
    kind = kind_of(content)

    if kind == "int":
        return "range", content, content

    if kind == "str":
        return "text", content

    if kind == "tuple":
        return "list", (len(content[2]), (), tuple((exact(part),) for part in content[2]))

    return "exact", content, kind


def of_kind(kind: str) -> Union:
    found = {"none": (NONE,), "bool": (FALSE, TRUE), "int": (INT,), "tuple": (TUPLE,)}
    return found[kind] if kind in found else (("kind", kind),)


def some(*items: Union, rest: Union = (), top: int | None = None) -> Shape:
    """The lists that start with these items. Without a rest there are no others."""

    return "list", (len(items) if not rest else top, rest, items)


_STR, _ENTITY = of_kind("str"), of_kind("entity_id")
# What an operation gives that shapes.sr does not work out. Each other one can give anything.
GIVES: dict[str, Union] = {
    "ref": _ENTITY,
    "code": (some((TUPLE,), (TUPLE,)),),
    "linksof": (some(rest=(some(_STR, _ENTITY),)),),
    "function": of_kind("function"),
    "closure": of_kind("closure"),
    "record": (*of_kind("cell"), *of_kind("constraint"), *of_kind("relation")),
    "activate": (NONE,),
}
# What ``catch`` gives for an error: its kind, its message, its detail and where it was.
FAILED: Union = (some((("text", "failed"),), (some(_STR, _STR, (ANY,), (some(_ENTITY, _ENTITY),)),)),)
WORKED_OUT = frozenset({"add", "sub", "mul", "lt", "eq", "tuple", "len", "item", "slice", "concat", "inspect"})


class Types:
    """The types of a program with a number for each name."""

    def __init__(self, state: State) -> None:
        self.state = state
        self.numbers: dict[EntityID, int] = {}
        self.table: list[Union] = [EVERYTHING]

    def definition(self, entity: EntityID) -> Constraint | None:
        held = self.state.values.get(entity)
        return None if held is None else constraint_of(held)

    def number(self, entity: EntityID) -> int:
        if entity not in self.numbers:
            self.numbers[entity] = number = len(self.table)
            self.table.append(())
            self.table[number] = self.union(self.definition(entity))

        return self.numbers[entity]

    def union(self, constraint: Constraint | None) -> Union:
        """The shapes that have exactly the values of a type."""

        match constraint:
            case None:
                return (ANY,)
            case Named():
                if self.definition(constraint.entity) is None:
                    raise Inexact(constraint)

                return (("name", self.number(constraint.entity)),)
            case IsKind():
                return of_kind(constraint.kind)
            case IntRange(low, high):
                return (("range", low, high),)
            case OneOf():
                return tuple(map(exact, constraint.values))
            case AnyOf():
                return tuple(shape for part in constraint.parts for shape in self.union(part))
            case AllOf():
                return self.list(constraint)

        raise Inexact(constraint)

    def list(self, constraint: AllOf) -> Union:
        """A record or a shape with fields: a tuple, its length, some parts and a rest."""

        parts: dict[int, Union] = {}
        least, top, start, rest = 0, None, None, (ANY,)  # the items from ``start`` on are like ``rest``
        seen: list[type] = []

        for one in constraint.parts:
            match one:
                case IsKind("tuple"):
                    pass
                case Length(low, high):
                    least, top = low or 0, high
                case Part(at, part) if at not in parts:
                    parts[at] = self.union(part)
                case Rest(start, part):
                    rest = self.union(part)
                case _:
                    raise Inexact(constraint)

            seen += [type(one)] if not isinstance(one, Part) else []

        least = max([least, *(at + 1 for at in parts)])  # a list without one of the parts does not fit
        count = max(least, start or 0)

        # One item cannot be said to have two types.
        if IsKind not in seen or len(set(seen)) != len(seen) or start is not None and any(at >= start for at in parts):
            raise Inexact(constraint)

        items = [parts.get(at, rest if start is not None and at >= start else (ANY,)) for at in range(count)]
        found = []

        for size in range(least, count + 1):
            if top is None or size <= top:
                whole = size == count
                held = tuple(items[:size])
                found += [] if () in held else [("list", (
                    top if whole else size, rest if whole and (top is None or top > size) else (), held))]

        return tuple(found)


def _name(content: Any) -> str | None:
    name = _decode(content)
    return name if isinstance(name, str) else None


def described(types: Types, entity: EntityID) -> Any:
    """The body of a function as ``Code`` in ``shapes.sr``."""

    state, definition = types.state, _definition_of(types.state.values[entity])
    below: dict[EntityID, tuple[EntityID, ...]] = {}
    todo, named = [definition.body], Counter(definition.params)

    while todo:
        if (at := todo.pop()) not in below:
            node = _node_at(state, entity, at)
            below[at] = _parts_of(node)
            todo += below[at]
            named[_name(node.payload) if node.kind == "let" else None] += 1

    # The machine refuses a `let` whose name is in scope, so it stops before its parts. Only names that are there twice matter.
    first = definition.body, frozenset(name for name in definition.params if named[name] > 1)
    made: dict[Any, Any] = {}
    opened: set[Any] = set()
    open_ = [first]

    while open_:  # not by recursion, because code can be nested deeply
        here = at, scope = open_[-1]

        if here in made:
            open_.pop()
            continue

        node = _node_at(state, entity, at)
        name = _name(node.payload) if node.kind == "let" else None
        inner = scope | {name} if name is not None and named[name] > 1 else scope
        parts = [(part, inner if number else scope) for number, part in enumerate(below[at])]  # the value of a `let` is first

        if left := [part for part in parts if part not in made]:
            opened.add(here)

            if not opened.isdisjoint(left):
                raise ValueError(f"the code of {entity.value} contains itself")

            open_ += left
            continue

        open_.pop()
        codes = tuple(made[part] for part in parts)
        made[here] = ("fails", ()) if name in scope else _node(types, node, codes)

    return made[first]


def _parts_of(node: Any) -> tuple[EntityID, ...]:
    parts: list[EntityID] = []

    # The code in a closure runs later, with values that are not known here.
    for role in CODE_ROLES.get(node.kind, ()) if node.kind != "closure" else ():
        held = node.roles[role]
        parts += held if isinstance(held, tuple) else (held,)

    return tuple(parts)


def _node(types: Types, node: Any, parts: tuple[Any, ...]) -> Any:
    kind = node.kind

    if kind == "lit":
        return "gives", (exact(node.payload),), ()

    if kind in ("arg", "let"):
        name = _name(node.payload)
        return ("fails", parts) if name is None else (kind, name, *parts)

    if kind == "if":
        return kind, *parts

    if kind == "seq":
        return kind, parts

    if kind == "call":
        return kind, node.roles["target"], parts

    if kind in ("raise", INVALID):
        return "fails", parts

    if kind in ("read", "write"):
        declaration = cell_declaration(types.state.values[node.roles["cell"]])
        held = types.union(declaration.constraint)
        return ("gives", held, ()) if kind == "read" else ("kept", held, *parts)

    if kind == "catch":  # the value in a list, or the error
        worked = "op", "tuple", (("gives", (("text", "ok"),), ()), *parts)
        return "if", ("gives", (FALSE, TRUE), ()), worked, ("gives", FAILED, ())

    if kind in WORKED_OUT:
        return "op", kind, parts

    return "gives", GIVES.get(kind, (ANY,)), parts


def condition(stored: Any) -> Any:
    """A condition of a contract as ``Code``."""

    kind, *parts = stored

    if kind == "lit":
        return "gives", (exact(parts[0]),), ()

    if kind == "arg":
        return kind, parts[0]

    made = tuple(map(condition, parts))
    return (kind, *made) if kind == "if" else ("op", kind, made)


def contract_of(types: Types, entity: EntityID, payload: Any) -> Any:
    """A stored signature as ``Contract``."""

    params, result, *stored = _decode(payload)
    clauses = dict(*stored)
    return (
        entity, tuple(name for name, _ in params), tuple(types.union(_type(needed)) for _, needed in params),
        types.union(_type(result)),
        *(condition(clauses[name]) if name in clauses else None for name in ("requires", "guarantees")))


def _type(stored: Any) -> Constraint | None:
    return None if stored is None else Constraint.from_content(stored)


def question(state: State, entity: EntityID) -> tuple[Any, Any]:
    """The arguments ``ground`` and ``node`` for ``holds`` in ``shapes.sr``. The program must be one that loads."""

    return Described(state).question(entity)


class Described:
    """The types and contracts of a program."""

    def __init__(self, state: State) -> None:
        self.state, self.types = state, Types(state)
        self.contracts: dict[EntityID, Any] = {}

        for _, value in sorted(state.values.items()):
            relation = relation_of(value)

            if relation is not None and relation.kind == "signature":
                target = relation.roles["function"]
                self.contracts[target] = contract_of(self.types, target, relation.payload)

    def contract(self, entity: EntityID) -> Any:
        """The contract of a function. One without types needs and promises nothing."""

        if entity in self.contracts:
            return self.contracts[entity]

        params = _definition_of(self.state.values[entity]).params
        return entity, tuple(params), ((ANY,),) * len(params), (ANY,), None, None

    def question(self, entity: EntityID) -> tuple[Any, Any]:
        node = described(self.types, entity)  # may meet more types
        return (tuple(self.types.table), tuple(self.contracts.values()), self.contract(entity)), node
