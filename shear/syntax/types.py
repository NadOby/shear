"""Types in program text: what the parser and the printer share (docs/syntax.md).

A type is an entity that holds a constraint. The names of its shapes and
fields, and the types of a function's parameters and result, are relations
beside it. This module holds their description, reads them back from a state,
and says what is known about a local name. Parser and printer both use it, so
they cannot disagree.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Callable, Mapping

from ..conditions import NO_CLAUSES, Clauses, read_clauses
from ..constraints import AllOf, AnyOf, Constraint, IntRange, IsKind, Length, Named, OneOf, Part, Rest, kind_of
from ..identity import EntityID
from ..lang import _decode, _definition_of, function_of
from ..relations import Relation, relation_of
from ..state import State
from ..values import Value


TYPE_KIND, TYPE_ROLE = "type", "type"
SIGNATURE_KIND, SIGNATURE_ROLE = "signature", "function"

# Type words the syntax defines, and the ``IsKind`` kind each stands for.
BUILTIN = {"int": "int", "bool": "bool", "str": "str", "tuple": "tuple", "entity": "entity_id"}


@dataclass(frozen=True)
class Field:
    name: str
    constraint: Constraint | None = None
    mark: str = ""  # "", "?" (may be missing) or "..." (any number of parts)


@dataclass(frozen=True)
class Shape:
    name: str
    fields: tuple[Field, ...]
    tag: str | None = None  # the first part of a variant's shape; None in a record

    @property
    def offset(self) -> int:
        """The position of the first field."""

        return 0 if self.tag is None else 1

    def accepts(self, count: int) -> bool:
        required = sum(not one.mark for one in self.fields)

        if any(one.mark == "..." for one in self.fields):
            return count >= required

        return required <= count <= len(self.fields)

    def parts_text(self) -> str:
        required, total = sum(not one.mark for one in self.fields), len(self.fields)

        if any(one.mark == "..." for one in self.fields):
            return f"at least {required} part{'s' * (required > 1)}" if required else "any number of parts"

        count = str(total) if required == total else f"{required} to {total}"
        return f"{count if total else 'no'} part{'s' * (total != 1)}"


@dataclass(frozen=True)
class Type:
    form: str  # "union", "record" or "variant"
    shapes: tuple[Shape, ...]
    constraint: Constraint


@dataclass(frozen=True)
class Signature:
    params: tuple[tuple[str, Constraint | None], ...]
    result: Constraint | None
    clauses: Clauses = NO_CLAUSES  # of the ``with`` block

    def typed(self) -> bool:
        return (
            self.result is not None or self.clauses != NO_CLAUSES or any(one is not None for _, one in self.params)
        )


def tag_of(name: str) -> str:
    """The first part of a shape: its name in capitals, or with a small first letter."""

    in_capitals = name.isupper() and sum(char.isupper() for char in name) > 1
    return name if in_capitals else name[:1].lower() + name[1:]


def shape_of(name: str, fields: tuple[Field, ...], form: str) -> Shape:
    return Shape(name, fields, None if form == "record" else tag_of(name))


def shapes_by_tag(types: Mapping[str, Type]) -> dict[str, list[Shape]]:
    """The shapes of all variants, by their first part. One name may stand for several."""

    found: dict[str, list[Shape]] = {}

    for declared in types.values():
        if declared.form == "variant":
            for shape in declared.shapes:
                found.setdefault(shape.tag, []).append(shape)

    return {tag: sorted(shapes, key=lambda shape: shape.name) for tag, shapes in found.items()}


def field_error(before: tuple[Field, ...], new: Field) -> str | None:
    """Why ``new`` cannot follow the fields ``before``."""

    if any(one.name == new.name for one in before):
        return f"duplicate field {new.name!r}"

    last = before[-1].mark if before else ""

    if last == "..." or last == "?" and new.mark != "?":
        kind = "rest" if last == "..." else "optional"
        return f"{new.name!r} follows a {kind} field: {kind} fields must come last"

    return None


# -- constraints -----------------------------------------------------------------


def _shape_constraint(shape: Shape) -> Constraint:
    offset, fields = shape.offset, shape.fields
    required = offset + sum(not one.mark for one in fields)
    rest = bool(fields) and fields[-1].mark == "..."
    head = [IsKind("tuple")]

    if shape.tag is not None:
        head.append(Part(0, OneOf(shape.tag)))

    def exact(low: int, high: int | None, present: tuple[Field, ...]) -> Constraint:
        typed = [
            (Rest if one.mark == "..." else Part)(at, one.constraint)
            for at, one in enumerate(present, offset)
            if one.constraint is not None
        ]
        return AllOf(*head, Length(low, high), *typed)

    if rest:
        return exact(required, None, fields)

    # One alternative for each length, so that a part is required only where it exists.
    if any(one.mark and one.constraint is not None for one in fields):
        return AnyOf(*(exact(n, n, fields[:n - offset]) for n in range(required, offset + len(fields) + 1)))

    return exact(required, offset + len(fields), fields)


def named_type(form: str, shapes: tuple[Shape, ...]) -> Type:
    """A record or variant with the constraint that its names stand for."""

    if form == "record":
        return Type(form, shapes, _shape_constraint(shapes[0]))

    return Type(form, shapes, AnyOf(*(_shape_constraint(shape) for shape in shapes)))


def type_text(constraint: Constraint, names: Any, name: Callable[[str], str]) -> str | None:
    """``constraint`` as a type that parses to it again, or None.

    ``names`` holds the types that the text declares; ``name`` writes a name.
    """

    if isinstance(constraint, AnyOf):
        parts = constraint.parts

        if len(parts) < 2 or any(isinstance(part, AnyOf) for part in parts):
            return None

        # Names last, so that ``int | Tree`` reads as written by hand.
        texts = [type_text(part, names, name) for part in sorted(parts, key=lambda part: isinstance(part, Named))]
        return None if None in texts else " | ".join(texts)

    if isinstance(constraint, IsKind):
        return next((word for word, kind in BUILTIN.items() if kind == constraint.kind), None)

    if isinstance(constraint, IntRange):
        low, high = ("" if bound is None else str(bound) for bound in (constraint.min, constraint.max))
        return f"int in {low}..{high}"

    if isinstance(constraint, OneOf) and len(constraint.values) == 1:
        value = constraint.values[0]

        if value is None:
            return "none"

        if isinstance(value, bool):
            return "true" if value else "false"

        if isinstance(value, int):
            return str(value)

        return json.dumps(value, ensure_ascii=False) if isinstance(value, str) else None

    if isinstance(constraint, Named) and constraint.entity.value in names:
        return type_name(constraint.entity.value, name)

    return None


def type_name(target: str, name: Callable[[str], str]) -> str:
    """A declared type's name as text; bare ``int`` would be the built-in type."""

    return f"`{target}`" if target in BUILTIN else name(target)


def _outside_fields(constraint: Constraint) -> set[str]:
    if isinstance(constraint, Named):
        return {constraint.entity.value}

    if isinstance(constraint, AnyOf):
        return set().union(*(_outside_fields(part) for part in constraint.parts))

    return set()


def cyclic(constraints: Mapping[str, Constraint]) -> set[str]:
    """The names of the types that contain themselves outside a field."""

    found = set()

    for start, constraint in constraints.items():
        todo, seen = list(_outside_fields(constraint)), set()

        while todo:
            name = todo.pop()

            if name == start:
                found.add(start)
                break

            if name not in seen and name in constraints:
                seen.add(name)
                todo += _outside_fields(constraints[name])

    return found


# -- storage ---------------------------------------------------------------------


def type_relation(entity: EntityID, declared: Type) -> Relation:
    def fields(shape: Shape) -> tuple:
        return tuple((one.name, one.constraint, one.mark) for one in shape.fields)

    if declared.form == "union":
        payload: tuple = ("union",)
    elif declared.form == "record":
        payload = "record", fields(declared.shapes[0])
    else:
        payload = "variant", tuple((shape.name, fields(shape)) for shape in declared.shapes)

    return Relation(TYPE_KIND, {TYPE_ROLE: entity}, payload)


def signature_relation(function: EntityID, signature: Signature) -> Relation:
    written = signature.clauses.written()
    payload = signature.params, signature.result, *((written,) if written else ())
    return Relation(SIGNATURE_KIND, {SIGNATURE_ROLE: function}, payload)


def _optional(node: Any) -> Constraint | None:
    return None if node is None else Constraint.from_content(node)


def _name(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("not a name")

    return value


def _fields(items: Any) -> tuple[Field, ...]:
    fields: tuple[Field, ...] = ()

    for name, constraint, mark in items:
        new = Field(_name(name), _optional(constraint), mark)

        if mark not in ("", "?", "...") or field_error(fields, new):
            raise ValueError("fields out of order")

        fields += (new,)

    return fields


def _read_type(constraint: Constraint, payload: Any) -> Type | None:
    """The type that stored names describe, or None if they do not fit."""

    try:
        form, *rest = _decode(payload)

        if form == "union" and not rest:
            return Type(form, (), constraint)

        if form == "record":
            shapes = (Shape("", _fields(rest[0])),)
        elif form == "variant":
            shapes = tuple(shape_of(_name(name), _fields(items), form) for name, items in rest[0])
        else:
            return None

        if not shapes or len({shape.tag for shape in shapes}) != len(shapes):
            return None

        declared = named_type(form, shapes)
    except (TypeError, ValueError, IndexError):
        return None

    return declared if declared.constraint == constraint else None


@dataclass(frozen=True)
class Described:
    """The types and signatures of a state that program text can say."""

    types: Mapping[str, Type]
    signatures: Mapping[EntityID, Signature]
    stored: frozenset[str]  # the types that have their names stored


def constraint_entities(values: Mapping[EntityID, Value]) -> dict[str, Constraint]:
    """The entities that hold a constraint. Malformed content is not one."""

    found = {}

    for entity, value in values.items():
        if kind_of(value.content) == "constraint":
            try:
                found[entity.value] = Constraint.from_content(value.content)
            except (TypeError, ValueError, IndexError):
                pass

    return found


def _params(value: Value) -> tuple[str, ...] | None:
    function = function_of(value) or _definition_of(value)
    return None if function is None else function.params


def read(state: State) -> Described:
    """Read types and signatures, ignoring any that do not fit."""

    relations: dict[tuple[str, EntityID], list[Relation]] = {}

    for value in state.values.values():
        relation = relation_of(value)

        if relation is None:
            continue

        for kind, role in ((TYPE_KIND, TYPE_ROLE), (SIGNATURE_KIND, SIGNATURE_ROLE)):
            target = relation.roles.get(role)

            if relation.kind == kind and isinstance(target, EntityID):
                relations.setdefault((kind, target), []).append(relation)

    types: dict[str, Type] = {}
    stored = set()

    for name, constraint in constraint_entities(state.values).items():
        names = relations.get((TYPE_KIND, EntityID(name)), [])

        if names:
            stored.add(name)

        if len(names) <= 1:
            declared = _read_type(constraint, names[0].payload) if names else Type("union", (), constraint)

            if declared is not None:
                types[name] = declared

    def writable(declared: Type) -> bool:
        if declared.form == "union":
            return type_text(declared.constraint, types, str) is not None

        return all(
            one.constraint is None or type_text(one.constraint, types, str) is not None
            for shape in declared.shapes
            for one in shape.fields
        )

    for name in cyclic({name: one.constraint for name, one in types.items()}):
        del types[name]

    # A type that refers to one that cannot be written cannot be written either.
    while bad := [name for name, one in types.items() if not writable(one)]:
        for name in bad:
            del types[name]

    def keep(constraint: Any) -> Constraint | None:
        constraint = _optional(constraint)
        return None if constraint is None or type_text(constraint, types, str) is None else constraint

    signatures = {}

    for (kind, function), found in relations.items():
        if kind != SIGNATURE_KIND or len(found) != 1:
            continue

        try:
            params, result, *stored = _decode(found[0].payload)
            names = tuple(name for name, _ in params)

            if names != _params(state.values[function]) or len(stored) > 1:
                continue

            clauses = read_clauses(stored[0], names) if stored else NO_CLAUSES
            signature = Signature(tuple((name, keep(one)) for name, one in params), keep(result), clauses)
        except (TypeError, ValueError):
            continue

        if signature.typed():
            signatures[function] = signature

    return Described(types, signatures, frozenset(stored))


# -- what is known about names ---------------------------------------------------


def _literal(node: Any, kind: type) -> Any:
    """The value of a literal node of exactly that type (``True`` is not 1), or None."""

    if isinstance(node, tuple) and len(node) == 2 and node[0] == "lit" and type(node[1]) is kind:
        return node[1]

    return None


def _local(node: Any) -> str | None:
    if isinstance(node, tuple) and len(node) == 2 and node[0] == "arg" and isinstance(node[1], str):
        return node[1]

    return None


def _first_part_of(node: Any) -> str | None:
    """``e`` for the input form of ``e[0]``."""

    if isinstance(node, tuple) and len(node) == 3 and node[0] == "item" and _literal(node[2], int) == 0:
        return _local(node[1])

    return None


def tag_test(condition: Any) -> tuple[str, str] | None:
    """``(e, tag)`` for the input form of ``e[0] == "tag"``."""

    if isinstance(condition, tuple) and len(condition) == 3 and condition[0] == "eq":
        subject, tag = _first_part_of(condition[1]), _literal(condition[2], str)

        if subject is not None and tag is not None:
            return subject, tag

    return None


# (type name, shape or None while it may be any of them)
Info = tuple[str, Shape | None]


@dataclass(frozen=True)
class Known:
    """What is known about local names; every change gives a new value."""

    types: Mapping[str, Type]
    result: Callable[[str], Constraint | None]  # of the function that a call names, or of a cell
    names: Mapping[str, Info] = field(default_factory=lambda: MappingProxyType({}))
    aliases: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))  # op in ``op = e[0]``

    def of_constraint(self, constraint: Constraint | None) -> Info | None:
        if not isinstance(constraint, Named):
            return None

        name = constraint.entity.value
        declared = self.types.get(name)

        if declared is None or declared.form == "union":
            return None

        return name, declared.shapes[0] if declared.form == "record" else None

    def variant(self, name: str) -> Type | None:
        """The variant type of a local name."""

        info = self.names.get(name)
        declared = None if info is None else self.types[info[0]]
        return declared if declared is not None and declared.form == "variant" else None

    def type_of(self, node: Any) -> Info | None:
        """What is known about the value of an input-form node."""

        if (name := _local(node)) is not None:
            return self.names.get(name)

        if isinstance(node, tuple) and len(node) > 1 and node[0] in ("call", "read") and isinstance(node[1], str):
            return self.of_constraint(self.result(node[1]))

        # A slice reads many parts, so it has no type of its own.
        found = self._read(node) if isinstance(node, tuple) and node[:1] == ("item",) else None
        return None if found is None else self.of_constraint(found.constraint)

    def field(self, node: Any) -> Field | None:
        """The field that an input-form node reads as a whole, if it reads one."""

        found = self._read(node)
        return found if found is not None and (found.mark == "...") == (node[0] == "slice") else None

    def _read(self, node: Any) -> Field | None:
        """The field that an input-form node reads, or reads one item of."""

        if not isinstance(node, tuple) or len(node) < 3:
            return None

        if node[0] == "slice" and len(node) == 4:
            if _local(node[1]) is None or node[3] != ("len", node[1]):
                return None
        elif node[0] != "item" or len(node) != 3:
            return None
        elif isinstance(node[1], tuple) and node[1][:1] == ("slice",):
            return self.field(node[1])  # ``e.args[i]``: every item of a rest field has its type

        info = self.type_of(node[1])

        if info is None or info[1] is None:
            return None

        fields, at = info[1].fields, _literal(node[2], int)
        rest = len(fields) - 1 if fields and fields[-1].mark == "..." else None

        if node[0] == "item" and rest == info[1].offset == 0:
            return fields[0]  # a list of items of one type: any index reads one

        if at is None:
            return None

        at -= info[1].offset

        if node[0] == "slice":
            return fields[rest] if at == rest else None

        if rest is not None and at > rest:
            at = rest

        return fields[at] if 0 <= at < len(fields) else None

    def _with(self, name: str, info: Info | None, alias: str | None = None) -> "Known":
        """A new binding of ``name``: all that was known about the old one is gone."""

        names = {key: value for key, value in self.names.items() if key != name}
        aliases = {key: value for key, value in self.aliases.items() if name not in (key, value)}

        if info is not None:
            names[name] = info

        if alias is not None:
            aliases[name] = alias

        return replace(self, names=MappingProxyType(names), aliases=MappingProxyType(aliases))

    def declare(self, name: str, constraint: Constraint | None) -> "Known":
        return self._with(name, self.of_constraint(constraint))

    def bind(self, name: str, value: Any) -> "Known":
        """After ``let name = value``."""

        return self._with(name, self.type_of(value), _first_part_of(value))

    def restrict(self, captures: tuple[str, ...]) -> "Known":
        """Inside a closure."""

        return replace(
            self,
            names=MappingProxyType({key: value for key, value in self.names.items() if key in captures}),
            # An alias of a name that is not captured says nothing: nothing is known about that name.
            aliases=MappingProxyType({key: value for key, value in self.aliases.items() if key in captures}),
        )

    def narrowed(self, name: str, shape: Shape) -> "Known":
        names = MappingProxyType({**self.names, name: (self.names[name][0], shape)})
        return replace(self, names=names)

    def narrow(self, condition: Any) -> "Known":
        """Inside the block of ``if condition:``, and right of ``condition and``."""

        if isinstance(condition, tuple) and len(condition) == 4 and condition[0] == "if":
            _, left, right, other = condition  # "left and right" if other is false
            return self.narrow(left).narrow(right) if _literal(other, bool) is False else self

        if not isinstance(condition, tuple) or len(condition) != 3 or condition[0] != "eq":
            return self

        subject = _first_part_of(condition[1]) or self.aliases.get(_local(condition[1]))
        declared = None if subject is None else self.variant(subject)

        if declared is not None:
            for shape in declared.shapes:
                if shape.tag == _literal(condition[2], str):
                    return self.narrowed(subject, shape)

        return self
