"""Reconcile edited source text with an existing graph-form program.

The graph is authoritative. ``reconcile`` parses a complete edited source
view, compares its declarations with the graph, and expresses supported
changes through :func:`shear.lang.define`. ``define`` performs continuity
inference across the complete edit.

Task 15 deliberately keeps this layer small. Version 0 has one program
namespace and supports function creation, removal, body edits and link-table
edits. Cell declaration edits are rejected until cell migration semantics
are specified (docs/name_resolution.md). Types and function lines may change:
activation proves that the whole program keeps them (docs/checked_types.md).
"""

from __future__ import annotations

from typing import Any

from .cells import cell_declaration
from .conditions import NO_CLAUSES
from .identity import EntityID
from .lang import (
    FUNCTION_ROLE,
    LINKS_KIND,
    Function,
    _definition_of,
    define,
    function_at,
    function_of,
    links,
)
from .relations import Endpoint, Relation, relation_of
from .state import State
from .syntax import parse, render
from .syntax.printer import UNSAID
from .syntax.types import (
    SIGNATURE_KIND, SIGNATURE_ROLE, TYPE_KIND, TYPE_ROLE, constraint_entities, read,
)
from .transforms import EntityMapping, TransformResult, transform_with_mapping


__all__ = ["ReconcileError", "reconcile"]


class ReconcileError(ValueError):
    """A valid source edit that the current reconciler cannot represent."""


def _graph_functions(state: State) -> dict[EntityID, Function]:
    """Functions currently present in graph form."""

    found: dict[EntityID, Function] = {}

    for entity in sorted(state.values):
        function = function_at(state, entity)

        if function is not None:
            found[entity] = function

    return found


def _input_functions(state: State) -> dict[EntityID, Function]:
    """Functions declared by a parsed input-format state."""

    found: dict[EntityID, Function] = {}

    for entity in sorted(state.values):
        function = function_of(state.values[entity])

        if function is not None:
            found[entity] = function

    return found


def _cells(state: State) -> dict[EntityID, Any]:
    """Cell declarations of either input or graph form."""

    found: dict[EntityID, Any] = {}

    for entity in sorted(state.values):
        declaration = cell_declaration(state.values[entity])

        if declaration is not None:
            found[entity] = declaration

    return found


def _input_links(state: State) -> dict[EntityID, Relation]:
    """The links relation parsed for each function that has one."""

    found: dict[EntityID, Relation] = {}

    for entity in sorted(state.values):
        relation = relation_of(state.values[entity])

        if relation is None or relation.kind != LINKS_KIND:
            continue

        function = relation.roles.get(FUNCTION_ROLE)

        if not isinstance(function, EntityID):
            raise ReconcileError(
                f"{entity.value}: malformed links relation has no function"
            )

        if function in found:
            raise ReconcileError(
                f"{function.value}: more than one links relation"
            )

        found[function] = relation

    return found


def _link_targets(relation: Relation | None) -> dict[str, Endpoint]:
    """Link-name to endpoint, excluding the links relation's owner role."""

    if relation is None:
        return {}

    return {
        name: endpoint
        for name, endpoint in relation.roles.items()
        if name != FUNCTION_ROLE
    }


def _graph_links(state: State, function: EntityID) -> dict[str, Endpoint]:
    """Current resolved link table of a graph-form function."""

    value = state.values.get(function)

    if value is None:
        return {}

    definition = _definition_of(value)

    if definition is None:
        return {}

    return dict(definition.links)


def _check_cells(current: State, edited: State) -> None:
    """Reject cell creation, removal or declaration changes."""

    before = _cells(current)
    after = _cells(edited)

    removed = sorted(set(before) - set(after))
    added = sorted(set(after) - set(before))
    changed = sorted(
        entity
        for entity in set(before) & set(after)
        if before[entity] != after[entity]
    )

    if not (removed or added or changed):
        return

    parts: list[str] = []

    if added:
        parts.append(
            "added " + ", ".join(entity.value for entity in added)
        )

    if removed:
        parts.append(
            "removed " + ", ".join(entity.value for entity in removed)
        )

    if changed:
        parts.append(
            "changed " + ", ".join(entity.value for entity in changed)
        )

    raise ReconcileError(
        "cell declaration edits are not supported yet: "
        + "; ".join(parts)
    )


def _described(state: State) -> dict[tuple[str, EntityID], EntityID]:
    """The relations that hold names of types and types of functions, by
    their kind and what they describe."""

    found: dict[tuple[str, EntityID], EntityID] = {}

    for entity in sorted(state.values):
        relation = relation_of(state.values[entity])

        for kind, role in (
            (TYPE_KIND, TYPE_ROLE),
            (SIGNATURE_KIND, SIGNATURE_ROLE),
        ):
            if relation is not None and relation.kind == kind:
                target = relation.roles.get(role)

                if isinstance(target, EntityID):
                    found.setdefault((kind, target), entity)

    return found


def _type_edits(state: State, edited: State) -> tuple[dict[EntityID, Any], set[EntityID]]:
    """New content for types and function lines, and the entities to remove.

    A constraint without stored names is left alone when the text omits it,
    because the text cannot always show it.
    """

    before, after = _described(state), _described(edited)
    known = read(state)
    changes: dict[EntityID, Any] = {}
    removed: set[EntityID] = set()

    def change(entity: EntityID, value: Any) -> None:
        held = state.values.get(entity)

        if held is None or held.content != value.content:
            changes[entity] = value.content

    for name in constraint_entities(edited.values):
        change(EntityID(name), edited.values[EntityID(name)])

    for key, entity in after.items():
        change(before.get(key, entity), edited.values[entity])

    for (kind, target), entity in before.items():
        if (kind, target) in after:
            continue

        if kind == SIGNATURE_KIND:
            removed.add(entity)
        elif target.value in known.types:
            removed |= {entity, target}

            if target in edited.values:
                removed.discard(target)

    return changes, removed


def _with_types(
    state: State,
    edits: dict[EntityID, Any],
    changes: dict[EntityID, Any],
    removed: set[EntityID],
) -> TransformResult:
    """The function edits together with those of types, as one transformation.

    A relation cannot outlive what it describes, nor come before it. So what
    is removed from relations goes first and what is new comes last.
    """

    def without(source: State, gone: set[EntityID], new: dict[EntityID, Any]) -> State:
        return transform_with_mapping(
            source,
            new,
            {
                entity: () if entity in gone else entity
                for entity in source.values
            },
        ).destination

    relations = {
        entity for entity in removed
        if relation_of(state.values[entity]) is not None
    }
    result = define(without(state, relations, {}), edits)
    destination = without(result.destination, removed - relations, changes)
    kept = {
        mapping.source_entity: mapping.destination_entities
        for mapping in result.mappings
        if mapping.source_entity not in removed
    }

    return TransformResult(
        source=state,
        destination=destination,
        mappings=tuple(
            EntityMapping(state.id, entity, kept.get(entity, ()))
            for entity in sorted(state.values)
        ),
        relation_rewrites=result.relation_rewrites,
    )


def _function_edits(
    state: State,
    before: dict[EntityID, Function],
    after: dict[EntityID, Function],
    parsed_links: dict[EntityID, Relation],
) -> list[tuple[EntityID, Any]]:
    """Build the complete function edit without synthetic entity names.

    ``lang.define`` uses an arbitrary EntityID key for a links relation, so a
    plain mapping cannot represent both a whole-function edit and a links
    edit under the same function key. Return ordered pairs here; ``reconcile``
    assigns collision-free temporary keys after considering every real entity
    in both source and edited states.
    """

    edits: list[tuple[EntityID, Any]] = []

    for entity in sorted(set(before) - set(after)):
        edits.append((entity, None))

    for entity in sorted(after):
        desired_function = after[entity]
        current_function = before.get(entity)

        if current_function is None or current_function != desired_function:
            edits.append((entity, desired_function))

        desired_links = _link_targets(parsed_links.get(entity))
        current_links = (
            {}
            if current_function is None
            else _graph_links(state, entity)
        )

        if desired_links != current_links:
            edits.append((entity, links(entity, **desired_links)))

    return edits


def _define_edits(
    state: State,
    edited: State,
    edits: list[tuple[EntityID, Any]],
) -> dict[EntityID, Any]:
    """Give links-relation edits keys that cannot collide with user entities.

    The key of a links relation is only an input slot to ``lang.define``; the
    relation's ``function`` role identifies the function it edits. Temporary
    keys are therefore chosen outside both the current and edited entity
    namespaces and are never installed in the resulting state.
    """

    result: dict[EntityID, Any] = {}
    occupied = set(state.values) | set(edited.values)

    serial = 0

    for entity, value in edits:
        if not (isinstance(value, Relation) and value.kind == LINKS_KIND):
            result[entity] = value
            continue

        while True:
            key = EntityID(f".reconcile/{serial}")
            serial += 1

            if key not in occupied and key not in result:
                break

        result[key] = value

    return result


def reconcile(state: State, text: str) -> TransformResult:
    """Reconcile complete edited program ``text`` against graph ``state``.

    Parsing and name resolution use the complete edited text. Existing
    declarations retain their top-level identity. Function removals,
    creations, body edits and link-table edits are submitted to one
    ``lang.define`` call, so continuity inference sees the complete edit and
    no intermediate state can contain dangling references.

    A declaration with a new top-level name is a new function entity. Its
    body nodes may nevertheless retain identity when task 13's matcher finds
    unambiguous continuity across the complete edit.

    Edits of types and function lines become part of the same transformation.
    Cell declarations must currently be identical to the graph's.
    """

    edited = parse(text)
    _check_cells(state, edited)

    before = _graph_functions(state)
    after = _input_functions(edited)
    parsed_links = _input_links(edited)

    edits = _function_edits(
        state,
        before,
        after,
        parsed_links,
    )

    # The text shows such a block as a comment, so any edit would remove it unseen.
    for name, signature in read(state).signatures.items():
        if name in after and signature.clauses != NO_CLAUSES and UNSAID in render(state, name).split("\n"):
            raise ReconcileError(f"{name.value} has a with block that text cannot say; edit the program with define")

    types = {EntityID(name) for name in constraint_entities(state.values)}

    for name in sorted(types & set(after)):
        raise ReconcileError(
            f"{name.value} is a type and cannot become a function; remove the type first"
        )

    code = _define_edits(state, edited, edits)
    changes, removed = _type_edits(state, edited)

    if not changes and not removed:
        return define(state, code)

    return _with_types(state, code, changes, removed)
