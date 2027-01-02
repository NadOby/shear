"""What is wrong with a program, each problem with its place in the text (docs/syntax.md section 9)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from .contracts import Failure
from .facts import UNKNOWN
from .identity import EntityID
from .lang import Function, function_at
from .relations import relation_of
from .runtime import ContractRejected, Runtime
from .state import State
from .syntax import hints
from .syntax.lexer import SourceError, Token
from .syntax.parser import Source
from .syntax.types import read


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

    if isinstance(error, ContractRejected) and source is not None:
        found = [
            _at(source.token(*one.where), paths, one.text(), _advice(one, state or source.state))
            for one in error.failures if one.clause != "arity"  # which is among the certain failures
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
    """Whether a node is a list as it is written. Some lists are written as a ``concat`` of others."""

    relation = relation_of(state.values[node])
    return relation.kind in ("tuple", "concat") or relation.kind == "lit" and isinstance(relation.payload, tuple)


def _truth(state: State, node: EntityID) -> bool:
    """Whether a node is ``true`` or ``false``, as in the ``if`` that ``and``, ``not`` and ``!=`` stand for."""

    relation = relation_of(state.values[node])
    return relation.kind == "lit" and isinstance(relation.payload, bool)


def _advice(failure: Failure, state: State) -> str | None:
    """Where to look for what is missing, for a claim that is not proven."""

    held = state.values.get(failure.where[1])
    relation = None if held is None else relation_of(held)

    if failure.note == "anything" and relation is not None and relation.kind == "call":
        target = relation.roles["target"]
        signature = read(state).signatures.get(target)

        if function_at(state, target) is not None and (signature is None or signature.result is None):
            return (f"{target.value} does not say what it gives. Write '-> TYPE' at the end of its function line, and the types of "
                    "its parameters. Or leave the types out here too")

    if failure.note == "anything":
        return ("nothing says what this value is. Give it a type where it comes from: a parameter on its function line, "
                "a result after '->', or the items of a list with 'record NAME(items: TYPE...)'")

    if failure.result is not UNKNOWN:
        return None

    advice = ("this is not proven, but it may still be true. Say what is missing with an 'if' before this place, "
              "a 'requires' of this function or a 'guarantees' of one that it calls")

    if failure.clause == "requires" and relation is not None and relation.kind == "if" and not any(
            _truth(state, relation.roles[way]) for way in ("then", "else")):
        advice += ". The checker knows less about an 'if' inside an argument: it can help to put it around the whole call"

    return advice
