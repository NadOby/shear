"""Show the contracts of a program and how each claim is established (docs/checked_types.md).

    python3 -m shear.explain FILE.sr ... [FUNCTION ...]

``explain`` follows the same walk as ``shear/contracts.py`` and writes down what the walk
claims. It changes no answer: the checker does not know that it is observed. ``text`` is only
a view of the explanation.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, replace
from typing import Any, Iterable

from .. import conditions, contracts, facts
from ..conditions import CHECK, REFUSE
from ..constraints import Constraint
from ..contracts import Failure
from ..facts import SATISFIED, VIOLATED
from ..identity import EntityID
from ..lang import _collapse, _definition_of, load
from ..state import State

WRITTEN, DEFAULT = "written", "default"
PROVEN, CHECKED, REFUSED = "proven", "checked when it happens", "refused"
# Why a claim is proven.
BY_TYPE, BY_RELATIONS, NEVER = "by its type", "by what is known about integers", "since this place is never reached"
POLICIES = (  # of each contract, which nothing can change yet
    ("a violation", "a structured error"),
    ("an update that breaks running code", "refused, the old version stays"),
)


@dataclass(frozen=True)
class Claim:
    """One claim at one place: the type of an argument or result, or one part of a condition.

    A part may rely on those before it, as if they held, except one that contradicts the others.
    """

    clause: str  # "requires" or "guarantees"
    contract: EntityID  # the function whose contract makes the claim
    node: EntityID  # the argument, the call for its condition, or the code of the result
    place: EntityID  # the call, or the code whose value is the result
    code: str  # of ``place``
    parameter: str | None  # None for a result and for a condition
    constraint: Constraint | None  # None for a condition
    condition: Any
    gets: str  # what arrives, for a type
    answer: str  # PROVEN, CHECKED or REFUSED
    why: str = ""


@dataclass(frozen=True)
class Explained:
    """The contract of one function and every claim in its code."""

    entity: EntityID
    params: tuple[tuple[str, Constraint | None], ...]
    result: Constraint | None
    clauses: conditions.Clauses
    concerned: bool  # False: no claim is made in its code
    claims: tuple[Claim, ...] = ()
    uses: tuple[EntityID, ...] = ()  # the functions whose contracts its proofs may rely on
    cells: tuple[EntityID, ...] = ()  # the cells that it uses
    unseen: tuple[tuple[EntityID, str, bool], ...] = ()  # calls without claims, and whether of a trial
    failures: tuple[Failure, ...] = ()


@dataclass(frozen=True)
class Explanation:
    state: State
    functions: tuple[Explained, ...]
    failures: tuple[Failure, ...]  # of the whole program: its cells, and what ``check_state`` answers

    def count(self, answer: str) -> int:
        return sum(claim.answer == answer for each in self.functions for claim in each.claims)


class _Observed(contracts._Walk):
    """The walk of the checker, with a record of its claims."""

    def __init__(self, program: contracts.Program, entity: EntityID) -> None:
        super().__init__(program, program, entity)
        self.claims: dict[Claim, None] = {}
        self.targets: dict[EntityID, None] = {}
        self.unseen: dict[tuple[EntityID, str, bool], None] = {}
        self.calling: tuple[EntityID, Iterable[str]] | None = None  # the call whose claims are made

    def record(self, clause: str, contract: EntityID, node: EntityID, scope: Iterable[str], answer: str,
               why: str = "", parameter: str | None = None, constraint: Constraint | None = None,
               condition: Any = None, gets: str = "") -> None:
        # A call in a closure is always checked, whatever is known about it here.
        if self.closed and answer == PROVEN:
            answer, why = CHECKED, ""

        place, names = (node, scope) if self.calling is None else self.calling
        self.claims[Claim(
            clause, contract, node, place, _code_text(self.program.state, self.entity, place, names), parameter,
            constraint, condition, gets, answer, why)] = None

    def judge(self, clause, contract, node, parameter, constraint, fact, types, must_fix, scope, store):
        before = len(self.failures)
        checked = super().judge(
            clause, contract, node, parameter, constraint, fact, types, must_fix, scope, store)
        answer, why = PROVEN, ""

        if len(self.failures) > before:
            answer = REFUSED
        elif checked or self.closed:
            answer = CHECKED
        elif facts.judge(fact, constraint, types) is SATISFIED:
            why = BY_TYPE
        else:
            why = NEVER if self.impossible(store) else BY_RELATIONS

        self.record(clause, contract, node, scope, answer, why, parameter, constraint,
                    gets=_fact_text(fact))
        return checked

    def claim(self, clause, program, contract, node, condition, scope, store, must_fix):
        failure = super().claim(clause, program, contract, node, condition, scope, store, must_fix)
        later = self.closed or clause == "requires" and self.callee(contract).clauses.on_unknown == CHECK
        certain = failure is not None and failure.result is VIOLATED
        known = self.recalled(store)
        never = known is None or self.impossible(known)
        asked, self.asked = self.asked, {}

        try:
            for part in contracts._joined(self.code(condition)):
                answer, why = PROVEN, ""

                if never:
                    why = NEVER
                elif failure is not None and not self.holds(part, scope, known):
                    wrong = certain and self.fails(part, scope, known)
                    answer = CHECKED if later and not wrong else REFUSED

                self.record(clause, contract, node, scope, answer, why, condition=part.source)
                learned = self.learn(part, True, scope, known)

                if learned is not None and not self.impossible(learned):
                    known = learned
        finally:
            self.asked = asked

        return failure

    def operation(self, node, relation, scope, store):
        if relation.kind in ("apply", "applyv", "trial"):
            code = _code_text(self.program.state, self.entity, node, scope)
            self.unseen[node, code, relation.kind == "trial"] = None

        return super().operation(node, relation, scope, store)

    def call(self, node, target, args, scope, store):
        self.targets[target] = None
        self.calling = node, scope

        try:
            return super().call(node, target, args, scope, store)
        finally:
            self.calling = None


def _fact_text(fact: facts.Fact) -> str:
    """What is known about a value, also about the items and the length of a list."""

    found = []

    for one in fact:
        if not isinstance(one, facts.Tuple):
            found.append(contracts._fact_text((one,)))
            continue

        items, held = facts.every_part((one,)), facts.length(one)
        low, high = held.low, held.high
        size = f"{low} item{'s' * (low != 1)}" if low == high else f"{low} or more items" if high is None else f"{low} to {high} items"
        found.append("[]" if high == 0 else f"tuple of {contracts._fact_text(items)} ({size})")

    return "anything" if contracts._fact_text(fact) == "anything" else " | ".join(dict.fromkeys(found))


def _code_text(state: State, function: EntityID, node: EntityID, names: Iterable[str]) -> str:
    """The code of one node as program text."""

    from ..syntax.printer import _global_names, _Renderer  # text is only for people
    from ..syntax.types import Known, read

    links = {
        link: target.value for link, target in _definition_of(state.values[function]).links.items()
        if isinstance(target, EntityID)
    }
    renderer = _Renderer(
        links, _global_names(state) | frozenset(links.values()), Known(read(state).types, lambda name: None))
    return renderer.expr(_collapse(state, function, node), frozenset(names))[0]


def explain(state: State, names: Iterable[EntityID] | None = None) -> Explanation:
    """Explain the functions ``names`` of a loaded program, or all of them."""

    program = contracts.program_of(state)
    everything = sorted(entity for entity, value in state.values.items() if _definition_of(value) is not None)
    return Explanation(
        state,
        tuple(_explained(program, entity) for entity in (everything if names is None else names)),
        (*contracts.wrong_cells(state), *contracts.check_state(state)))


def _explained(program: contracts.Program, entity: EntityID) -> Explained:
    definition = _definition_of(program.state.values.get(entity)) if entity in program.state.values else None

    if definition is None:
        raise ValueError(f"{entity.value} is not a function of this program")

    types, result = program.signatures.get(entity, ({}, None))
    plain = Explained(
        entity, tuple((name, types.get(name)) for name in definition.params), result,
        program.clauses.get(entity, conditions.NO_CLAUSES), bool(program.signatures) and program.concerned(entity))

    walk = _Observed(program, entity)

    try:
        failures = walk.run()
    except RecursionError:  # the checker refuses it as well
        return replace(
            plain, failures=contracts._check(program, program, entity) if plain.concerned else ())

    return replace(plain, claims=tuple(walk.claims), uses=tuple(walk.targets),
                   cells=tuple(entity for kind, entity in walk.used if kind == "cell"),
                   unseen=tuple(walk.unseen), failures=failures)


# -- text -------------------------------------------------------------------------------

WIDE = 72  # characters of code in one line


def _short(text: str) -> str:
    return text if len(text) <= WIDE else text[:WIDE - 4] + " ..."


def _table(rows: list[tuple[str, ...]], pad: str) -> list[str]:
    """Columns of equal width."""

    widths = [max(map(len, column)) for column in zip(*rows)]
    return [(pad + "  ".join(cell.ljust(width) for cell, width in zip(row, widths))).rstrip() for row in rows]


def _conditions(state: State, entity: EntityID, condition: Any) -> list[str]:
    """One line for each part that ``and`` joins."""

    from ..syntax.printer import condition_text

    return [] if condition is None else [
        condition_text(state, entity, part) for part in conditions.parts_of(condition)]


def _returns(state: State, program: contracts.Program, entity: EntityID) -> str:
    """What the callers of a function may rely on."""

    callee = program.callee(entity)

    if callee.params is None:
        return "not a function"

    _, result = program.signatures.get(entity, ({}, None))
    promised = _conditions(state, entity, callee.clauses.guarantees)
    return "; ".join([f"returns {'anything' if result is None else contracts._type_text(result)}", *promised])


def _function_text(state: State, program: contracts.Program, one: Explained) -> list[str]:
    from ..syntax.printer import _name, condition_text

    def clause(title: str, rows: list[tuple[str, str]], nothing: str) -> list[str]:
        return [f"    {title}", *_table(rows or [(nothing, DEFAULT)], " " * 8)]

    needs = [(f"{_name(name)}: {contracts._type_text(need)}", WRITTEN) for name, need in one.params if need is not None]
    needs += [(text, WRITTEN) for text in _conditions(state, one.entity, one.clauses.requires)]
    gives = [] if one.result is None else [(f"result: {contracts._type_text(one.result)}", WRITTEN)]
    gives += [(text, WRITTEN) for text in _conditions(state, one.entity, one.clauses.guarantees)]
    policy = one.clauses.on_unknown
    lines = [
        f"fn {_name(one.entity.value)}({', '.join(_name(name) for name, _ in one.params)})",
        *clause("requires", needs, "nothing, any argument"),
        *clause("guarantees", gives, "nothing, any result"),
        "    policies",
        *_table([("an unknown claim about a call", CHECK if policy == CHECK else REFUSE,
                  DEFAULT if policy is None else WRITTEN),
                 *((what, answer, DEFAULT) for what, answer in POLICIES)], " " * 8),
    ]

    if not one.concerned:
        lines.append("    nothing to prove before it runs")

    relied = [(_name(entity.value), _returns(state, program, entity)) for entity in one.uses]
    relied += [(_name(entity.value), f"a cell that holds {_fact_text(program.cell(entity)[0])}") for entity in one.cells]

    if relied and one.concerned:
        lines += ["    relies on", *_table(relied, " " * 8)]

    places: dict[tuple, list[Claim]] = {}

    for claim in one.claims:
        places.setdefault((claim.place, claim.clause), []).append(claim)

    for (place, kind), claims in places.items():
        typed, others = [], []

        for claim in claims:
            answer = claim.answer + (f" {claim.why}" if claim.why else "")

            if claim.constraint is not None:
                name = "result" if claim.parameter is None else _name(claim.parameter)
                typed.append((f"{name}: {contracts._type_text(claim.constraint)}", f"gets {claim.gets}", answer))
            else:
                others.append((condition_text(state, claim.contract, claim.condition), answer))

        what = "call" if kind == "requires" else "result"
        lines.append(f"    {what} {_short(claims[0].code)}  (at {place.value})")
        lines += [line for rows in (typed, others) if rows for line in _table(rows, " " * 8)]

    for node, code, trial in one.unseen:
        what = "tries a call with other definitions" if trial else "calls a function that is a value"
        lines += [f"    call {_short(code)}  (at {node.value})",
                  f"        {what}: if what is called has a contract, its arguments are {CHECKED.replace('it', 'this')}"]

    return lines + [f"    REFUSED: {failure}" for failure in one.failures]


def _printable(line: str) -> str:
    """``line`` without characters that would start another line or hide text."""

    return "".join(one if one.isprintable() else one.encode("unicode_escape").decode() for one in line)


def text(explanation: Explanation) -> str:
    """The explanation for people."""

    state, program = explanation.state, contracts.program_of(explanation.state)
    counts = ", ".join(f"{explanation.count(answer)} {answer}" for answer in (PROVEN, CHECKED, REFUSED))
    shown = [failure for one in explanation.functions for failure in one.failures]
    refused = len(explanation.failures)
    parts = [
        f"{len(explanation.functions)} function(s) shown. Their claims: {counts}.\n"
        + (f"The program is REFUSED for {refused} reason(s).\n" if refused else "The program is accepted.\n")
        + "Arguments from outside are checked when a function is called.\n"
        + "".join(f"REFUSED: {_printable(str(failure))}\n" for failure in explanation.failures if failure not in shown)]
    parts += ["\n".join(map(_printable, _function_text(state, program, one))) + "\n" for one in explanation.functions]
    return "\n".join(parts)


def main(arguments: list[str]) -> int:
    """0 if the program is accepted, 1 if it is refused, 2 if there is nothing to explain."""

    from ..problems import of_error
    from ..syntax.files import read_files, split_files

    if not arguments or arguments[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2

    paths, names = split_files(arguments)

    try:
        state = load(read_files(paths).state)
        explanation = explain(state, [EntityID(name) for name in names] or None)
    except (OSError, RecursionError, ValueError) as error:
        said = "\n".join(map(str, of_error(paths, error)))
        print("\n".join(map(_printable, said.split("\n"))), file=sys.stderr)
        return 2

    print(text(explanation), end="")
    return 1 if explanation.failures else 0
