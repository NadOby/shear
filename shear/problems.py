"""What is wrong with a program, each problem with its place in the text (docs/syntax.md section 9)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from .contracts import Failure, check_state, wrong_cells
from .facts import UNKNOWN, Types, kinds
from .identity import EntityID
from .lang import Function, _decode, function_at
from .relations import relation_of
from .runtime import CellContentRejected, ContractRejected, Runtime
from .state import State
from .syntax import hints
from .syntax.lexer import SourceError, Token
from .syntax.parser import Source
from .syntax.printer import _name as name_text


@dataclass(frozen=True)
class Problem:
    """One thing to correct. ``file`` is the name of all files if it is not known which one is meant."""

    message: str
    file: str | None = None
    line: int | None = None
    column: int | None = None
    hint: str | None = None  # what to write instead, or where to look

    def data(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in ("file", "line", "column", "message", "hint")}

    def __str__(self) -> str:
        place = "" if self.line is None else f"line {self.line}, column {self.column}: "
        hint = "" if self.hint is None else f"\n    hint: {self.hint}"
        return f"{'' if self.file is None else f'{self.file}: '}{place}{self.message}{hint}"


def _at(token: Token | None, paths: Sequence[str], message: str, hint: str | None) -> Problem:
    """A problem at a token, or about all files if its place is not known."""

    if token is None:
        return Problem(message, " + ".join(paths), hint=hint)

    return Problem(message, token.file, token.line, token.column, hint)


def of_error(paths: Sequence[str], error: Exception, source: Source | None = None,
             state: State | None = None) -> list[Problem]:
    """The problems of a program that cannot be used."""

    if isinstance(error, SourceError):
        return [Problem(one.message, one.file, one.line, one.column, one.hint) for one in (error, *error.others)]

    if isinstance(error, (CellContentRejected, ContractRejected)) and source is not None:
        known = state or source.state
        # The runtime stops at the first wrong cell, before it looks at the contracts.
        failures = error.failures if isinstance(error, ContractRejected) else (*wrong_cells(known), *check_state(known))
        found = [
            _at(source.token(*one.where), paths, one.text(), _advice(one, known))
            for one in failures if one.clause != "arity"  # which is among the certain failures
        ]
        return sorted(dict.fromkeys(found), key=_order)

    if isinstance(error, OSError):
        return [Problem(str(error.strerror), error.filename)]

    text = "the program is nested too deeply" if isinstance(error, RecursionError) else str(error)

    for path in paths:  # a limit of the host names the file in its text
        if text.startswith(f"{path}: "):
            return [Problem(text.removeprefix(f"{path}: "), path)]

    return [Problem(text, " + ".join(paths))]


def _order(one: Problem) -> list[Any]:
    return [part for part in (one.file, one.line, one.column) if part is not None]


def of_program(paths: Sequence[str], source: Source, state: State) -> list[Problem]:
    """Everything that is known to be wrong, in the order of the text. Nothing runs."""

    try:
        Runtime(state)
    except ValueError as error:
        return of_refusal(paths, error, source, state)

    return certain_failures(paths, source, state)


def of_refusal(paths: Sequence[str], error: ValueError, source: Source, state: State) -> list[Problem]:
    """The problems of a loaded program that ``Runtime`` refuses, with those that alone would not refuse it."""

    return sorted(certain_failures(paths, source, state) + of_error(paths, error, source, state), key=_order)


def _parameters(code: Function) -> str:
    return f"its parameters are {', '.join(code.params)}" if code.params else "it has no parameters"


def certain_failures(paths: Sequence[str], source: Source, state: State) -> list[Problem]:
    """What fails if it ever runs: a call with a wrong number of arguments, a list with ``+``, and a name that is taken.

    The program is not refused for them, as it may never get there, or change before that.
    """

    found = [Problem(one.message, one.file, one.line, one.column, one.hint) for one in source.again]
    codes: dict[EntityID, Function | None] = {}

    for caller in sorted(state.values):
        for node in state.owned_children(caller):
            relation = relation_of(state.values[node])

            if relation is not None and relation.kind == "add" and any(
                    _is_list(state, side) for side in relation.roles.values()):
                found.append(_at(source.token(caller, node), paths, f"'+' gets a list in {caller.value}", hints.JOIN))

            if relation is None or relation.kind != "call":
                continue

            target, given = relation.roles["target"], len(relation.roles["args"])

            if target not in codes:
                codes[target] = function_at(state, target)

            code = codes[target]

            if code is not None and len(code.params) != given:
                found.append(_at(
                    source.token(caller, node), paths,
                    f"{target.value} takes {len(code.params)} argument(s) and gets {given} in {caller.value}",
                    f"{_parameters(code)}. This fails if it runs, unless the program replaces {target.value} before"))

    return sorted(found, key=_order)


def _is_list(state: State, node: EntityID) -> bool:
    """Whether a node is a list as it is written. One with ``...`` is a ``concat``."""

    return relation_of(state.values[node]).kind in ("tuple", "concat")


def _truth(state: State, node: EntityID) -> bool:
    """Whether a node is ``true`` or ``false``, as in the ``if`` that ``and``, ``not`` and ``!=`` stand for."""

    relation = relation_of(state.values[node])
    return relation.kind == "lit" and isinstance(relation.payload, bool)


def _kind_first(failure: Failure, node: EntityID, state: State) -> str | None:
    """How to ask for the kind of a value that may be of several, if its type needs one of them."""

    constraint, given = failure.constraint, failure.got

    if failure.item is not None:
        constraint, given = failure.item.constraint, failure.item.got

        if None in failure.item.path:  # a test of one item says nothing about the others
            return None

    if constraint is None or given is None:  # a condition is about more than one value
        return None

    wanted = kinds(Types(state).fact(constraint))

    if len(wanted) != 1 or len(given) < 2 or wanted[0] not in given:
        return None

    relation = relation_of(state.values[node])

    for at in () if failure.item is None else failure.item.path:
        if relation is None or relation.kind != "tuple":
            relation = None  # the list was made elsewhere
        else:
            relation = relation_of(state.values[relation.roles["items"][at]])

    named = relation is not None and relation.kind == "arg"
    name = name_text(_decode(relation.payload)) if named else "NAME"
    others = [one for one in given if one != wanted[0]]
    which = " or ".join(others) if len(others) < 4 else "something else"
    test = (f"if {name} == none:', and use it after 'else:" if others == ["none"]
            else f"if inspect({name})[0] == \"{wanted[0]}\":")
    what = "this value" if failure.item is None else "the item"
    names = "" if named else (
        f". Give {'it a name' if relation is not None else 'the list and the item names'} with 'let' first")
    return f"{what} may also be {which}. Ask before this place: '{test}'{names}"


def _advice(failure: Failure, state: State) -> str | None:
    """Where to look for what is missing, for a claim that is not proven."""

    if failure.clause == "cell":  # its first value is known, so nothing can be missing
        return None

    held = state.values.get(failure.where[1])
    relation = None if held is None else relation_of(held)

    if failure.note == "anything" and relation is not None and relation.kind == "call":
        name = relation.roles["target"].value
        # The simplest way first: a small model took the other one and wrote the types at the call (GH-375).
        simple = "Leave out '-> TYPE' here too, or write it" if failure.clause == "guarantees" else "Write '-> TYPE'"
        return f"{name} does not say what it gives. {simple} where {name} is declared, with the types of its parameters"

    if failure.note == "anything":
        return ("nothing says what this value is. Give it a type where it comes from: a parameter on its function line, "
                "a result after '->', or the items of a list with 'record NAME(items: TYPE...)'")

    if failure.result is not UNKNOWN:
        return None

    if relation is not None and (first := _kind_first(failure, failure.where[1], state)) is not None:
        return first

    advice = ("this is not proven, but it may still be true. Say what is missing with an 'if' before this place, "
              "a 'requires' of this function or a 'guarantees' of one that it calls")

    if failure.clause == "requires" and relation is not None and relation.kind == "if" and not any(
            _truth(state, relation.roles[way]) for way in ("then", "else")):
        advice += ". The checker knows less about an 'if' inside an argument: it can help to put it around the whole call"

    return advice
