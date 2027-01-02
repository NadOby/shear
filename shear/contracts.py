"""Prove the contracts of functions before a program is activated (docs/checked_types.md).

A function's contract is a ``signature`` relation beside it: a constraint, or None, for
each parameter and one for the result, and the clauses of its ``with`` block.
``check_state`` proves that every call and every result keeps them, and ``check_running``
that code which is still running can go on with a new version. Both follow each function
once. They keep facts about its names (``shear/facts.py``) and relations between its
integers (``shear/linear.py``). Only Satisfied is accepted.

Calls that cannot be seen in advance are checked when they happen, by
``refused_argument``: from the host, through ``apply`` or ``trial``, and in closures.

The machine and the runtime import this module only when they need it, because it reads
graph form.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, replace
from hashlib import sha256
from itertools import count, groupby, product
from threading import Lock
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping

from . import conditions, facts, linear
from .canonical import CanonicalNode, canonicalize, canonical_serialize
from .cells import cell_declaration, cells_of
from .conditions import CHECK, NO_CLAUSES, RESULT, Clauses, Code, code_of
from .constraints import AllOf, AnyOf, Constraint, ConstraintResult, IntRange, IsKind, Length, Named, OneOf, Part, Rest, kind_of
from .facts import ANY, BOOL, INT, SATISFIED, UNKNOWN, VIOLATED, Exact, Fact, Kind, Range, Types
from .identity import EntityID
from .linear import Form
from .lang import _decode, _definition_of, _node_at, function_of
from .operations import CODE_ROLES
from .relations import relation_of
from .state import State

SIGNATURE_KIND, SIGNATURE_ROLE = "signature", "function"

Where = tuple[EntityID, EntityID]


@dataclass(frozen=True)
class WrongItem:
    """The item of a list that breaks the type of the list, for people."""

    text: str
    path: tuple[int | None, ...] = ()  # where it stands, also in lists inside the list, or None if it may be one of many
    constraint: Constraint | None = None  # what it should be, if there is such an item
    got: tuple[str, ...] = ()  # its possible kinds


@dataclass(frozen=True)
class Failure:
    """One claim that is not established, for ``ContractRejected``."""

    clause: str  # "requires", "guarantees", "arity", "removed", "signature" or "cell"
    contract: EntityID  # the function or cell whose types make the claim
    where: Where  # the function and the node to blame, or the cell twice
    result: ConstraintResult
    must_fix: str  # "caller", "function" or "cell"
    parameter: str | None = None
    constraint: Constraint | None = None
    failed: Any = None  # the part of the constraint or condition that fails
    got: tuple[str, ...] | None = None  # the possible kinds
    running: bool = False
    note: str = field(default="", compare=False)  # what arrives, for people
    condition: Any = None  # of a ``with`` block, instead of the constraint
    gave_up: bool = False  # unknown because the search about integers took too much work
    item: WrongItem | None = field(default=None, compare=False)

    def facts(self) -> tuple[tuple[str, Any], ...]:
        """What a program can know about the failure. A fact that does not apply is left out."""

        found = {
            "clause": self.clause,
            "contract": self.contract,
            "result": self.result.value,
            "must_fix": self.must_fix,
            "parameter": self.parameter,
            "constraint": self.constraint,
            "condition": self.condition,
            "failed": self.failed,
            "got": self.got,
            "running": True if self.running else None,
            "gave_up": True if self.gave_up else None,
        }
        return tuple(sorted((name, known) for name, known in found.items() if known is not None))

    def __str__(self) -> str:
        return f"{self.text()} (at {self.where[1].value})"

    def text(self) -> str:
        """What is wrong, without the place, which a reader of text knows by line and column."""

        function = self.where[0]
        name = self.contract.value

        wanted, given = _type_text(self.constraint), self.note

        if self.running and wanted == given:  # an update gave the name another meaning
            wanted, given = (
                (f"the new {wanted}", f"the old {given}") if self.clause == "requires"
                else (f"the old {wanted}", f"the new {given}")
            )

        if self.condition is not None:
            text = f"{name} {'needs' if self.clause == 'requires' else 'promises'} {self.note}"
        elif self.clause == "requires":
            text = f"{self.parameter} of {name} needs {wanted} and gets {given}"
        elif self.clause == "guarantees":
            text = f"{name} promises {wanted} and returns {given}"
        elif self.clause == "removed":
            text = f"{name} is gone"
        elif self.clause == "cell":
            text = f"cell {name} needs {wanted} and its first value is {given}"
        else:
            text = f"{name} {self.note}"

        still = f"{function.value} is still running: " if self.running else ""
        gave_up = ", but the check gave up after too much work" if self.gave_up else ""
        return f"{still}{text}{gave_up}"


def _type_text(constraint: Constraint | None) -> str:
    from .syntax.types import type_text  # text is only for people

    class Every:
        def __contains__(self, name: object) -> bool:
            return True

    try:
        text = type_text(constraint, Every(), str)
        return repr(constraint) if text is None else text
    except ValueError:  # Python does not print very large integers
        return "its type"


def _int_text(number: int | None) -> str:
    if number is None:
        return ""

    if number.bit_length() <= 100:
        return str(number)

    return f"{'-' if number < 0 else ''}2**{number.bit_length() - 1}"


def _fact_text(fact: Fact) -> str:
    def text(one: Any) -> str:
        if isinstance(one, facts.Name):
            return one.entity.value

        if isinstance(one, Range):
            if one == Range():
                return "int"

            low, high = map(_int_text, (one.low, one.high))
            return low if low and low == high else f"int in {low}..{high}"

        if isinstance(one, Exact) and one.kind in ("none", "bool"):
            return str(one.value).lower()

        if isinstance(one, Exact) and one.kind == "str" and len(one.value) < 30:
            return f'"{one.value}"'

        if isinstance(one, facts.Tuple) and one.items and isinstance(facts.only(one.items[0]), Exact):
            return f"({text(one.items[0][0])}, ...)" if one.top != 1 else f"({text(one.items[0][0])},)"

        return one.kind

    texts = tuple(dict.fromkeys(map(text, fact)))
    return "anything" if set(fact) == set(ANY) else " | ".join(texts[:6]) + (" | ..." if len(texts) > 6 else "")


def _shapes(constraint: Constraint, types: Types) -> list[Constraint]:
    """The types of lists that a type allows, each shape of its own."""

    todo, seen, lists = [constraint], set(), []

    while todo:
        one = todo.pop()

        if one in seen:
            continue

        seen.add(one)

        if isinstance(one, Named) and (definition := types.definition(one.entity)) is not None:
            todo.append(definition)
        elif isinstance(one, AnyOf):
            todo += one.parts
        elif "tuple" in facts.kinds(types.fact(one)):
            lists.append(one)

    return lists


def _meant(whole: facts.Tuple, lists: list[Constraint], types: Types) -> Constraint | None:
    """The one of these shapes that a list certainly has in mind, or None if that is not certain."""

    if len(lists) == 1:
        return lists[0]

    def first(one: Constraint, wanted: type[Constraint]) -> list[ConstraintResult]:
        return [facts.judge(whole.part(0), part, types) for part in _first(one, wanted)]

    possible = [one for one in lists if VIOLATED not in first(one, Constraint)]
    named = [one for one in possible if SATISFIED in first(one, OneOf)]

    if lists and not possible and whole.items and all(_first(one, OneOf) for one in lists):  # no shape has this name
        names = (value for one in lists for part in _first(one, OneOf) for value in part.values)
        return Part(0, AnyOf(*map(OneOf, sorted(set(names), key=repr))))

    # A shape with optional fields is there once for each length. Other shapes with one name have to be told apart.
    parts = sorted(({part for part in one.parts if not isinstance(part, Length)} for one in named), key=len)

    if not named or named != possible or not all(one <= other for one, other in zip(parts, parts[1:])):
        return None

    return max(named, key=lambda one: len(one.parts))


def _first(shape: Constraint, wanted: type[Constraint]) -> list[Any]:
    """What a shape says about its first item, if it is of this kind."""

    parts = shape.parts if isinstance(shape, AllOf) else ()
    return [part.part for part in parts if isinstance(part, Part) and part.at == 0 and isinstance(part.part, wanted)]


def _place_text(path: tuple[int | None, ...]) -> str:
    """Where an item stands, from outside to inside. None is an item at an unknown place."""

    found: list[str] = []

    for unknown, places in groupby(path, lambda at: at is None):
        steps = [f"[{at}]" for at in places]

        if unknown:
            found += ["an item"] * len(steps)
        elif len(steps) > 8:
            found.append(f"item {''.join(steps[:3])}...{''.join(steps[-3:])}, {len(steps)} lists deep,")
        else:
            found.append("item " + "".join(steps))

    return " of ".join(reversed(found))


def _parts(value: Any, most: int) -> int:
    """How many parts a value has, lists and their items, or ``most`` if it has more."""

    todo, count = [value], 0

    while todo and count < most:
        one = todo.pop()
        count += 1

        if isinstance(one, Exact):
            todo.append(one.value)
        elif isinstance(one, facts.Tuple):
            todo += one.items
        elif isinstance(one, tuple):
            todo += one[:most]

    return count


def _wrong_item(fact: Fact, constraint: Constraint, types: Types) -> WrongItem | None:
    """Which item of a list breaks its type, if the list is known well enough to say it.

    In lists inside each other, the text has the first step and the last one. All between say the same.
    The last one is not the innermost if there is too much to look at.
    """

    path: tuple[int | None, ...] = ()
    steps: list[str] = []
    wanted: Constraint | None = None
    got: tuple[str, ...] = ()

    left = ITEM_PARTS

    while left or len(path) < 3:  # each step looks at all that is inside
        left -= _parts(fact, left)
        found = _one_wrong(fact, constraint, types)

        if found is None:
            break

        at, says, fact, wanted = found

        if wanted is None:  # no item is there, or none should be
            steps.append(f"; {_place_text((*path, at))} {says}")
            return WrongItem("".join(dict.fromkeys((steps[0], steps[-1]))), path)

        path = (*path, at)
        steps.append(f"; {_place_text(path)} {says}")
        constraint, got = wanted, facts.kinds(fact)

    return WrongItem("".join(dict.fromkeys((steps[0], steps[-1]))), path, wanted, got) if steps else None


def _one_wrong(fact: Fact, constraint: Constraint, types: Types) -> tuple[int | None, str, Fact, Constraint | None] | None:
    """The place of a wrong item, or None for one of many, what to say about it, what it is, and what it should be."""

    failed, ways = facts.failing(fact, constraint, types), facts.opened(fact)
    whole = facts.as_tuple(ways[0]) if len(ways) == 1 else None

    if whole is None:
        return None

    if isinstance(failed, (Named, AnyOf)):
        if (meant := _meant(whole, _shapes(failed, types), types)) is None:
            return None

        failed = facts.failing(fact, meant, types)

    if isinstance(failed, Length) and failed.max is not None and len(whole.items) > failed.max:
        return failed.max, "is too much", fact, None

    if not isinstance(failed, (Part, Rest)):
        return None

    places = range(failed.start, max(len(whole.items), failed.start) + 1) if isinstance(failed, Rest) else (failed.at,)

    for at in places:
        item = whole.part(at)

        if not item and isinstance(failed, Part):
            return at, "is missing", fact, None

        result = facts.judge(item, failed.part, types) if item else SATISFIED

        if result is not SATISFIED:
            wanted, given = _type_text(failed.part), _fact_text(item)
            says = f"is {given}, not {wanted}" if result is VIOLATED else f"needs {wanted} and gets {given}"
            return at if at < len(whole.items) else None, says, item, failed.part

    return None


# -- the types of one program -----------------------------------------------------


@dataclass(frozen=True)
class Callee:
    """What a call meets. ``key`` changes whenever something here does."""

    params: tuple[str, ...] | None  # None: no such function
    needs: tuple[Constraint | None, ...]
    result: Fact
    typed: bool
    types: Types
    key: Any
    clauses: Clauses = NO_CLAUSES
    past: Callee | None = None  # what the same call met before an update


_NO_TYPES: Mapping[str, Constraint | None] = MappingProxyType({})


class Program:
    """The functions of a state with their types."""

    def __init__(self, state: State) -> None:
        self.state = state
        self.types = Types(state)
        self.signatures: dict[EntityID, tuple[Mapping[str, Constraint | None], Constraint | None]] = {}
        self.clauses: dict[EntityID, Clauses] = {}  # of functions with a ``with`` block
        self.lenient: set[EntityID] = set()  # functions with ``on_unknown: check``
        self.malformed: list[Failure] = []
        self._callees: dict[EntityID, Callee] = {}
        self.newest = self  # the version that new calls enter
        self._unproven: dict[EntityID, frozenset[EntityID] | None] = {}
        self._fitting: dict[tuple, None] = {}  # arguments that fit, the oldest first

        for entity, value in state.values.items():
            relation = relation_of(value)

            if relation is not None and relation.kind == SIGNATURE_KIND:
                target = relation.roles.get(SIGNATURE_ROLE)

                if isinstance(target, EntityID):
                    self._read(entity, target, relation.payload)
                else:
                    self.malformed.append(Failure(
                        "signature", entity, (entity, entity), VIOLATED, "function",
                        note="does not name one function"))

    def _read(self, entity: EntityID, target: EntityID, payload: Any) -> None:
        held = self.state.values[target]
        definition = _definition_of(held)

        if definition is None and function_of(held) is not None:
            return  # not loaded yet, so it cannot run

        try:
            params, result, *stored = _decode(payload)
            params = {name: None if one is None else Constraint.from_content(one) for name, one in params}
            result = None if result is None else Constraint.from_content(result)
            clauses = conditions.read_clauses(*stored, tuple(params)) if stored else NO_CLAUSES
        except (TypeError, ValueError, IndexError):
            problem = "has a contract that cannot be read"
        else:
            if definition is None:
                problem = "has types and is not a function"
            elif tuple(params) != definition.params:
                problem = f"has the parameters {definition.params} and types for {tuple(params)}"
            elif target in self.signatures:
                problem = "has types twice"
            else:
                self.signatures[target] = MappingProxyType(params), result

                if clauses != NO_CLAUSES:
                    self.clauses[target] = clauses

                if clauses.on_unknown == CHECK:
                    self.lenient.add(target)

                return

        self.malformed.append(Failure(
            "signature", target, (target, entity), VIOLATED, "function", note=problem))

    def callee(self, entity: EntityID) -> Callee:
        if entity not in self._callees:
            held = self.state.values.get(entity)
            definition = None if held is None else _definition_of(held)
            params = None if definition is None else definition.params
            types, result = self.signatures.get(entity, (_NO_TYPES, None))
            needs = tuple(types.get(name) for name in params or ())
            clauses = self.clauses.get(entity, NO_CLAUSES)
            self._callees[entity] = Callee(
                params, needs, self.types.fact(result), entity in self.signatures, self.types,
                (params, entity in self.signatures, *map(self.types.mark, (*needs, result)),
                 canonical_serialize(clauses.written())),
                clauses,
            )

        return self._callees[entity]

    def unproven(self, function: EntityID, node: EntityID) -> bool:
        """Whether a call of this version is checked when it happens."""

        if function not in self._unproven:
            try:
                self._unproven[function] = _answer(self, self, function).checks
            except RecursionError:
                self._unproven[function] = None

        checks = self._unproven[function]
        return checks is None or node in checks

    def fitting(self, entity: EntityID, name: str, arg: CanonicalNode,
                check: Callable[[], ConstraintResult]) -> ConstraintResult:
        """The result of a check, which is done once for the same content.

        The names in a type have one meaning in a state, so nothing gets out of date.
        """

        content = _digest(arg)

        if content is None:
            return check()

        key = entity, name, content

        if key in self._fitting:
            return SATISFIED

        result = check()

        if result is SATISFIED:
            with _REMEMBERING:
                if len(self._fitting) >= REMEMBERED:
                    del self._fitting[next(iter(self._fitting))]

                self._fitting[key] = None

        return result

    def cell(self, entity: EntityID) -> tuple[Fact, Any]:
        """What reading a cell gives, and its key."""

        held = self.state.values.get(entity)
        declaration = None if held is None else cell_declaration(held)

        if declaration is None:
            return (), None

        return self.types.fact(declaration.constraint), self.types.mark(declaration.constraint)

    def foreign(self, entity: EntityID) -> EntityID | None:
        """A node in the code of a function that the function does not own, or None.

        Who looks at the nodes of a function would not see it, and an answer about the function would be
        remembered although the node changes.
        """

        owned = self.state.owned_children(entity)
        held = {_definition_of(self.state.values[entity]).body}

        for node in owned:
            relation = relation_of(self.state.values[node])

            for role in CODE_ROLES.get(relation.kind, ()) if relation is not None else ():
                endpoint = relation.roles.get(role, ())
                held.update(endpoint if isinstance(endpoint, tuple) else (endpoint,))

        return min(held.difference(owned), default=None)

    def concerned(self, entity: EntityID, *others: "Program") -> bool:
        """Whether a function has types or can call one that has, or uses code of another function beside such types."""

        programs = self, *others

        if _definition_of(self.state.values[entity]) is None or not any(one.signatures for one in programs):
            return False

        if self.foreign(entity) is not None:
            return True

        # The machine follows the call nodes. The link table need not agree with them.
        targets = {entity}

        for node in self.state.owned_children(entity):
            relation = relation_of(self.state.values[node])

            if relation is not None and relation.kind == "call":
                targets.add(relation.roles.get("target"))

        return any(not targets.isdisjoint(program.signatures) for program in programs)


class _During:
    """What code of ``old`` meets that keeps running after the switch to ``new``.

    Its calls may have happened before the switch or happen after it.
    """

    def __init__(self, old: Program, new: Program) -> None:
        self.old, self.new = old, new
        self.newest = new

    def callee(self, entity: EntityID) -> Callee:
        old, new = self.old.callee(entity), self.new.callee(entity)
        return old if old.key == new.key else replace(
            new, typed=old.typed or new.typed, key=(old.key, new.key), past=old)

    def cell(self, entity: EntityID) -> tuple[Fact, Any]:
        old, new = self.old.cell(entity), self.new.cell(entity)
        return old if old[1] == new[1] else (facts.union(old[0], new[0]), (old[1], new[1]))


def _digest(content: CanonicalNode) -> bytes | None:
    """A short name for canonical content, or None if it has none.

    Different contents never get the same text. A part that is shared is written once, because
    closures that hold the same closures twice would otherwise take exponential time.
    """

    text: list[str] = []
    seen: dict[int, int] = {}

    def write(value: Any) -> None:
        kind = type(value)

        if kind is not tuple and kind is not CanonicalNode:
            if kind not in PLAIN:  # one made by the host may print as something else
                raise TypeError

            text.append(repr(value))
        elif id(value) in seen:
            text.append(f"#{seen[id(value)]}")
        else:
            seen[id(value)] = len(seen)
            text.append("(" if kind is tuple else "<")

            for part in value:
                write(part)

            text.append(")")

    try:
        write(content)
    except (TypeError, ValueError, RecursionError):  # Python does not print very large integers
        return None

    return sha256(" ".join(text).encode()).digest()


def program_of(state: State) -> Program:
    """Built once for each state, like the decoded records of its values."""

    found = state.__dict__.get("_program")

    if found is None:
        found = Program(state)
        object.__setattr__(state, "_program", found)

    return found


# -- one function --------------------------------------------------------------------

# A place is a symbol and a path from it. Every parameter and ``let`` has a symbol.
Place = tuple[int, tuple]
Scope = Mapping[str, int]
Store = Mapping[int, Any]
PLAIN = {type(None), bool, int, str}
_REMEMBERING = Lock()
ITEM_PARTS = 6000  # parts of lists inside each other that are looked at for the innermost wrong item
REMEMBERED = 1024  # arguments that are known to fit, for one program
LEARNING = 12  # nested conditions that are looked into
RELATIONS = -1  # the key in a store for what is known between integers
DIGITS = 2 ** 16  # binary digits of a number whose exact value is remembered after a multiplication
PRODUCTS = 16  # of the parts of two sums, for one product that is multiplied out
RELATED = 64  # relations kept in one store
EQUALS = -2  # the key for pairs of terms that were found equal or different
DESCRIBED = 4  # tuples inside tuples whose parts are described


class _Walk:
    """Follow the code of one function, with a fact for each name.

    ``store`` holds the fact of each symbol, and is None where nothing can arrive.
    ``same`` holds the earlier place that a place was read from: a test of one teaches
    about the other. Values never change, so all of this stays true once it is known.

    A result that has no name, such as that of a call, gets a symbol too, in ``made``.
    ``given`` holds the fact of each symbol where it was made. ``sums`` and ``terms`` say
    that a place is a sum of others, or an expression.

    The parts of a condition of a ``with`` block are ``Code`` and are followed like nodes.
    """

    def __init__(self, program: Program, interface: Any, entity: EntityID) -> None:
        self.program, self.interface, self.entity = program, interface, entity
        self.failures: list[Failure] = []
        self.used: dict[tuple[str, EntityID], Any] = {}  # what the answer depends on
        self.tests: dict[int, tuple[EntityID, Scope]] = {}  # names that hold a condition
        self.symbols = count()
        self.quiet = 0  # above 0 while a condition is looked at again
        self.closed = 0  # above 0 inside a closure
        self.checks: set[EntityID] = set()  # calls that are checked when they happen
        self.made: dict[Any, int] = {}
        self.visited: set[Any] = set()
        self.shared: set[Any] = set()  # nodes that are used in two places
        self.given: dict[int, Fact] = {}
        self.same: dict[Place, Place] = {}
        self.sums: dict[Place, Form] = {}
        self.terms: dict[Place, Any] = {}  # what a place was made of
        self.names: dict[tuple, int] = {}
        self.factors: dict[Any, frozenset[Form]] = {}  # of the atoms that are products
        self.expanded: dict[Any, Form] = {}  # the same product, multiplied out
        self.promises: dict[int, tuple] = {}  # relations that hold if a symbol has a value
        self.guarantees: dict[int, tuple[Code, Scope, Store]] = {}  # the condition behind them, and its arguments
        self.asked: dict[Any, tuple] | None = None  # the answers about one claim
        self.gave_up = False  # on a question about integers, for one claim
        self.codes: dict[int, Code] = {}

    def run(self) -> tuple[Failure, ...]:
        definition = _definition_of(self.program.state.values[self.entity])
        types, self.result = self.program.signatures.get(self.entity, (_NO_TYPES, None))
        scope, store = {}, {}

        for name in definition.params:
            scope[name] = self.symbol()
            store[scope[name]] = self.given[scope[name]] = self.program.types.fact(types.get(name))

        store = None if () in store.values() else {**store, RELATIONS: ()}
        self.params, self.clauses = scope, self.program.clauses.get(self.entity, NO_CLAUSES)

        if self.clauses.requires is not None:
            store = self.learn(self.code(self.clauses.requires), True, scope, store)

        self.value(definition.body, scope, store, True)
        return tuple(self.failures)

    def code(self, condition: Any) -> Code:
        """The parts of a condition, which keep their identity in one walk."""

        if id(condition) not in self.codes:
            self.codes[id(condition)] = code_of(condition)

        return self.codes[id(condition)]

    def symbol(self) -> int:
        return next(self.symbols)

    def callee(self, entity: EntityID) -> Callee:
        found = self.interface.callee(entity)
        self.used["callee", entity] = found.key
        return found

    # -- claims

    def judge(self, clause: str, contract: EntityID, node: EntityID, parameter: str | None,
              constraint: Constraint, fact: Fact, types: Types, must_fix: str, scope: Scope,
              store: Store) -> bool:
        """Whether a claim about a type needs a check when the program runs."""

        result = facts.judge(fact, constraint, types)
        self.gave_up = False

        if result is UNKNOWN:
            sharper = self.sharper(fact, node, constraint, scope, store, types)
            fact, result = sharper, result if sharper is fact else facts.judge(sharper, constraint, types)

        if result is SATISFIED or self.closed and result is not VIOLATED or self.impossible(store):
            return False

        if clause == "requires" and result is not VIOLATED and self.callee(contract).clauses.on_unknown == CHECK:
            return True

        item = _wrong_item(fact, constraint, types)
        self.failures.append(Failure(
            clause, contract, (self.entity, node), result, must_fix, parameter, constraint,
            facts.failing(fact, constraint, types), facts.kinds(fact),
            note=_fact_text(fact) + (item.text if item else ""), item=item,
            gave_up=self.gave_up and result is not VIOLATED))
        return False

    def sharper(self, fact: Fact, node: EntityID, constraint: Constraint, scope: Scope, store: Store,
                types: Types) -> Fact:
        """What is known about a value, with the ranges of its type that relations show for its integers."""

        todo: list[tuple[tuple[int, ...], Constraint]] = [((), constraint)]
        named = set()  # only a name can lead to itself

        # A proof that gives up takes long, so it is the last one. Another shape of a union might still be proven.
        while todo and not self.gave_up:
            path, wanted = todo.pop()
            here = facts.follow(fact, path)

            if isinstance(wanted, IntRange):
                if facts.judge(here, wanted, types) is UNKNOWN:
                    shown = self.shown(self.sum_inside(node, path, scope, store), wanted, store)
                    fact = fact if shown is None else facts.teach(fact, path, lambda old: facts.meet(old, (shown,)))
            elif isinstance(wanted, Named):
                definition = types.definition(wanted.entity)

                if definition is not None and (path, wanted.entity) not in named:
                    named.add((path, wanted.entity))
                    todo.append((path, definition))
            elif isinstance(wanted, AllOf):
                todo += ((path, part) for part in reversed(wanted.parts))
            elif isinstance(wanted, AnyOf):  # a type can have hundreds of shapes, of which few fit
                todo += ((path, part) for part in reversed(wanted.parts) if facts.judge(here, part, types) is UNKNOWN)
            elif isinstance(wanted, (Part, Rest)) and len(path) < DESCRIBED:
                there = facts.certain(here)  # a lesson about another part would claim that it exists
                places = range(wanted.start, there) if isinstance(wanted, Rest) else (wanted.at,) * (wanted.at < there)
                todo += (((*path, at), wanted.part) for at in reversed(places))

        return fact

    def shown(self, form: Form | None, wanted: IntRange, store: Store) -> Range | None:
        """The part of a range that relations show for a sum, or None."""

        if form is None:
            return None

        low, high = wanted.min, wanted.max

        if low is not None and not self.refuted(store, linear.less(form, linear.number(low))):
            low = None

        if high is not None and not self.refuted(store, linear.less(linear.number(high), form)):
            high = None

        return None if low is None and high is None else Range(low, high)

    def sum_inside(self, node: Any, path: tuple[int, ...], scope: Scope, store: Store) -> Form | None:
        """The integer at a place inside the value of an expression, if there is such a place."""

        for done, at in enumerate(path, 1):
            front, _, rest = self.items(node, scope)

            if at >= len(front):
                if rest is None:
                    return None

                (symbol, before), skipped = rest
                return self.sum_at((symbol, (*before, skipped + at - len(front), *path[done:])), store)

            node = front[at]

        return self.sum(node, scope, store)

    def claim(self, clause: str, program: Program, contract: EntityID, node: EntityID, condition: Any,
              scope: Scope, store: Store, must_fix: str) -> Failure | None:
        """The failure of a condition, or None if it holds."""

        self.asked = {}
        self.gave_up = False

        try:
            return self.claimed(clause, program, contract, node, condition, scope, store, must_fix)
        finally:
            self.asked = None

    def claimed(self, clause: str, program: Program, contract: EntityID, node: EntityID, condition: Any,
                scope: Scope, store: Store, must_fix: str) -> Failure | None:
        code = self.code(condition)
        store = self.recalled(store)

        if self.holds(code, scope, store):
            return None

        unsure = None

        # Name the first part that is wrong, or else the first that is not known.
        for part in _joined(code):
            if store is None:
                break

            if not self.holds(part, scope, store):
                wrong = self.fails(part, scope, store)

                if wrong or unsure is None:
                    unsure = part, wrong, store

                if wrong:
                    break

            store = self.learn(part, True, scope, store)

        if unsure is None:
            return None

        part, wrong, store = unsure
        note = _condition_text(program, contract, part.source)
        known = "; ".join(dict.fromkeys(
            f"{_condition_text(program, contract, one.source)} is {_fact_text(self.again(one, scope, store))}"
            for one in _places(part)
        ))
        return Failure(
            clause, contract, (self.entity, node), VIOLATED if wrong else UNKNOWN, must_fix,
            failed=part.source, condition=condition, note=note + (f", but {known}" if known else ""),
            gave_up=self.gave_up and not wrong)

    def call(self, node: EntityID, target: EntityID, args: list[tuple[EntityID, Fact]], scope: Scope,
             store: Store | None) -> Fact:
        if any(not fact for _, fact in args):
            return ()

        callee = self.callee(target)

        fits = callee.params is not None and len(args) == len(callee.params)

        if callee.typed and not self.quiet:
            if callee.params is None:
                self.failures.append(Failure("removed", target, (self.entity, node), VIOLATED, "caller"))
            elif not fits:
                self.failures.append(Failure(
                    "arity", target, (self.entity, node), VIOLATED, "caller",
                    note=f"takes {len(callee.params)} argument(s) and gets {len(args)}"))
            else:
                for name, constraint, (at, fact) in zip(callee.params, callee.needs, args):
                    if constraint is not None and self.judge(
                            "requires", target, at, name, constraint, fact, callee.types, "caller", scope, store):
                        self.checks.add(node)

                if callee.clauses.requires is not None:
                    self.required(node, target, callee, args, scope, store)

        past = callee.past if callee.past is not None and len(callee.past.params or ()) == len(args) else None
        ways = [one for one in (callee if fits else None, past) if one is not None]
        result = facts.union(*(one.result for one in ways))

        if self.quiet or store is None or not result or all(one.clauses.guarantees is None for one in ways):
            return result

        return self.promised(node, ways, args, result, scope, store)

    def arguments(self, params: tuple[str, ...], args: list[tuple[EntityID, Fact]], scope: Scope,
                  store: Store) -> tuple[Scope, Store | None]:
        """The names of a function that is called, for its conditions."""

        names = {}

        for name, (at, fact) in zip(params, args):
            names[name], store = self.bind(at, fact, scope, store)

        return names, store

    def required(self, node: EntityID, target: EntityID, callee: Callee, args: list[tuple[EntityID, Fact]],
                 scope: Scope, store: Store) -> None:
        """Claim the condition that a function requires."""

        names, inside = self.arguments(callee.params, args, scope, store)

        for name, constraint in zip(callee.params, callee.needs):
            if constraint is not None and inside is not None:  # a claim of its own
                learned = facts.meet(self.read(names[name], inside), callee.types.fact(constraint))
                inside = {**inside, names[name]: learned} if learned else None

        program = self.interface.newest
        failure = self.claim(
            "requires", program, target, node, callee.clauses.requires, names, inside, "caller")

        if failure is None or failure.result is not VIOLATED and self.closed:
            return

        if failure.result is not VIOLATED and callee.clauses.on_unknown == CHECK:
            self.checks.add(node)
        else:
            self.failures.append(failure)

    def promised(self, node: EntityID, ways: list[Callee], args: list[tuple[EntityID, Fact]], result: Fact,
                 scope: Scope, store: Store) -> Fact:
        """The result of a call after what its function guarantees."""

        symbol = self.symbol()
        self.given[symbol] = result
        found = []

        for one in ways:
            names, inside = self.arguments(one.params, args, scope, store)
            before = inside

            if inside is not None:
                inside = {**inside, symbol: result}

            if one.clauses.guarantees is not None:
                inside = self.learn(self.code(one.clauses.guarantees), True, {**names, RESULT: symbol}, inside)

            found.append(inside)

        inside = self.joined(found)

        if inside is None:
            return ()

        if len(ways) == 1 and ways[0].clauses.guarantees is not None:
            arguments = {one: fact for one, fact in before.items() if one not in store}
            self.guarantees[symbol] = self.code(ways[0].clauses.guarantees), {**names, RESULT: symbol}, arguments

        self.name(node, symbol, inside[symbol])
        self.promises[symbol] = tuple(one for one in inside[RELATIONS] if one not in store[RELATIONS])
        return inside[symbol]

    def promised_by(self, node: Any, store: Store | None) -> Store | None:
        """The store after a call, with what it promises about its arguments."""

        found = self.promises.get(self.made.get(node), ())

        if store is None or not found:
            return store

        return {**store, RELATIONS: tuple(dict.fromkeys((*store[RELATIONS], *found)))[:RELATED]}

    def name(self, node: Any, symbol: int, fact: Fact) -> None:
        """Give the value of a node a symbol."""

        self.given[symbol] = fact

        if node not in self.shared:
            self.made[node] = symbol

    # -- names and places

    def read(self, symbol: int, store: Store) -> Fact:
        return self.fact_at((symbol, ()), store)

    def fact_at(self, place: Place | None, store: Store) -> Fact:
        """All that is known about a place, also by its earlier names."""

        known = None

        while place is not None:
            symbol, path = place
            fact = facts.follow(store[symbol] if symbol in store else self.given[symbol], path)
            known = fact if known is None else facts.meet(known, fact)
            place = self.earlier(place)

        return ANY if known is None else known

    def earlier(self, place: Place) -> Place | None:
        """The same place by the name it had before."""

        symbol, path = place

        for end in range(len(path), -1, -1):
            if (symbol, path[:end]) in self.same:
                first, before = self.same[symbol, path[:end]]
                return first, (*before, *path[end:])

        return None

    def place(self, node: EntityID, scope: Scope) -> Place | None:
        """The place that an expression reads, if a test of it can teach something."""

        relation = self.node(node)

        if relation.kind == "arg":
            name = _decode(relation.payload)
            return (scope[name], ()) if isinstance(name, str) and name in scope else None

        if relation.kind == "len":
            found = self.place(relation.roles["tuple"], scope)
            return None if found is None else (found[0], (*found[1], "len"))

        if node in self.made:
            return self.made[node], ()

        if relation.kind == "item":
            at = self.node(relation.roles["index"])

            if at.kind != "lit" or type(at.payload) is not int or at.payload < 0:
                return None

            of = self.node(relation.roles["tuple"])

            if of.kind == "inspect":
                found, step = self.place(of.roles["value"], scope), {0: ("kind",), 1: ()}.get(at.payload)

                if step is None:
                    return None
            else:
                found, step = self.place(relation.roles["tuple"], scope), (at.payload,)

            return None if found is None else (found[0], (*found[1], *step))

        return None

    def teach(self, store: Store | None, place: Place | None, lesson: facts.Lesson) -> Store | None:
        """The store after what ``lesson`` keeps of a place, or None if nothing is left."""

        while store is not None and place is not None:
            symbol, path = place
            left = facts.teach(store[symbol] if symbol in store else self.given[symbol], path, lesson)
            store = {**store, symbol: left} if left else None
            place = self.earlier(place)

        return store

    def bind(self, node: Any, fact: Fact, scope: Scope, store: Store | None) -> tuple[int, Store | None]:
        """A new symbol for the value of an expression that was followed."""

        symbol = self.symbol()
        self.given[symbol] = fact

        if store is None or not fact:
            return symbol, None

        store = {**store, symbol: fact}
        place = self.place(node, scope)

        if place is not None:
            store = self.promised_by(node, self.teach(store, place, lambda old: old))
            self.same[symbol, ()] = place
        elif self.node(node).kind in ("if", "eq", "lt"):
            self.tests[symbol] = node, scope

            if store is not None and (term := self.term(node, scope, store)) is not None:
                self.terms[symbol, ()] = term
        elif store is not None:
            self.describe((symbol, ()), node, scope, store, DESCRIBED)

        return symbol, store

    # -- relations between integers

    def describe(self, place: Place, node: Any, scope: Scope, store: Store, deeper: int) -> None:
        """Say what a place is by the expression that made it."""

        symbol, path = place
        origin = self.place(node, scope)

        if origin is not None:
            self.same[place] = origin
            return

        relation = self.node(node)

        if (term := self.term(node, scope, store)) is not None:
            self.terms[place] = term

        if (found := self.sum(node, scope, store)) is not None:
            self.sums[place] = found
        elif (found := self.size(node, scope, store)) is not None:
            self.sums[symbol, (*path, "len")] = found

            if deeper:
                front, _, rest = self.items(node, scope)

                for at, item in enumerate(front[:facts.PARTS]):
                    self.describe((symbol, (*path, at)), item, scope, store, deeper - 1)

                if rest is not None:
                    (one, other), skipped = rest

                    for at in range(len(front), facts.PARTS):
                        self.same[symbol, (*path, at)] = one, (*other, skipped + at - len(front))

    def items(self, node: Any, scope: Scope) -> tuple[tuple[Any, ...], int | None, tuple[Place, int] | None]:
        """What the first items of a tuple are, if it is that long: expressions, and then the
        items of a place from a number on. Between them is how many of the expressions are there
        in any case. It is None if the tuple has all of them and no more."""

        if (place := self.place(node, scope)) is not None:
            return (), 0, (place, 0)

        relation = self.node(node)
        roles = relation.roles

        if relation.kind == "tuple":
            return roles["items"], None, None

        if relation.kind == "concat":
            front, sure, _ = self.items(roles["left"], scope)

            if sure is not None:  # the right one starts after an unknown number of items
                return front[:sure], sure, None

            more, sure, rest = self.items(roles["right"], scope)
            return (*front, *more), None if sure is None else len(front) + sure, rest

        if relation.kind == "slice":
            start = self.node(roles["start"])

            if start.kind == "lit" and type(start.payload) is int and start.payload >= 0:
                front, _, rest = self.items(roles["tuple"], scope)
                more = max(0, start.payload - len(front))
                return front[start.payload:], 0, rest and (rest[0], rest[1] + more)

        return (), 0, None

    def origin(self, place: Place) -> Place:
        """The same place by the name that it had first."""

        while (before := self.earlier(place)) is not None:
            place = before

        return place

    def sum_at(self, place: Place, store: Store) -> Form | None:
        """The integer at a place, or None if it may be something else."""

        place = self.origin(place)

        if place in self.sums:
            return self.sums[place]

        whole = facts.kinds(self.fact_at(place, store)) == ("int",)
        return linear.atom(place) if whole else None

    def sum(self, node: Any, scope: Scope, store: Store) -> Form | None:
        """An expression as a sum, or None if it is not known to be an integer."""

        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if kind == "lit":
            return linear.number(relation.payload) if type(relation.payload) is int else None

        if kind == "len":
            return self.size(roles["tuple"], scope, store)

        if kind in ("add", "sub", "mul"):
            left, right = (self.sum(roles[role], scope, store) for role in ("left", "right"))

            if left is None or right is None:
                return None

            if left.terms and right.terms and kind == "mul":
                return self.product(left, right)

            if kind != "mul":
                found = left + right if kind == "add" else left - right
            else:
                found = left.times(right.constant) if not right.terms else right.times(left.constant)

            long = any(map(_is_long, (found.constant, *(factor for _, factor in found.terms))))
            return None if long else found

        place = self.place(node, scope)
        return None if place is None else self.sum_at(place, store)

    def product(self, left: Form, right: Form) -> Form:
        """Two sums multiplied: an atom, which also equals the sum of the products of their parts."""

        name = self.interned("mul", frozenset({left, right}))

        if name not in self.factors:
            self.factors[name] = frozenset({left, right})
            parts, others = ([(linear.atom(atom), factor) for atom, factor in sorted(form.terms, key=repr)]
                             + [(None, form.constant)] * bool(form.constant)
                             for form in map(self.flat, (left, right)))

            if len(parts) * len(others) <= PRODUCTS:
                found = linear.NOTHING

                for (one, factor), (other, times) in product(parts, others):
                    both = one or other or linear.number(1)
                    both = both if one is None or other is None else self.product(one, other)
                    found += both.times(factor * times)

                if all(one.bit_length() <= linear.BITS for one in (found.constant, *(factor for _, factor in found.terms))):
                    self.expanded[name] = found

        return linear.atom(name)

    def flat(self, form: Form) -> Form:
        """A sum in which the products are multiplied out."""

        found = linear.number(form.constant)

        for atom, factor in form.terms:
            found += self.expanded.get(atom, linear.atom(atom)).times(factor)

        return found

    def size(self, node: Any, scope: Scope, store: Store) -> Form | None:
        """The length of the value of an expression that has one."""

        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if kind == "tuple":
            return linear.number(len(roles["items"]))

        if kind == "inspect":
            return linear.number(2)

        if kind in ("concat", "slice"):
            first, second = (("left", "right") if kind == "concat" else ("stop", "start"))
            measure = self.size if kind == "concat" else self.sum
            a, b = measure(roles[first], scope, store), measure(roles[second], scope, store)
            return None if a is None or b is None else a + b if kind == "concat" else a - b

        place = self.place(node, scope)

        if place is None or not any(
                kind in facts.INDEXABLE for kind in facts.kinds(self.fact_at(place, store))):
            return None

        return self.sum_at((place[0], (*place[1], "len")), store)

    def term(self, node: Any, scope: Scope, store: Store) -> Any | None:
        """What an expression is made of. Equal terms have equal values."""

        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if (found := self.sum(node, scope, store)) is not None:
            return found

        if kind == "lit":
            return self.interned("lit", canonical_serialize(relation.payload))

        if kind in ("tuple", "eq", "lt"):
            parts = roles["items"] if kind == "tuple" else (roles["left"], roles["right"])
            terms = tuple(self.term(one, scope, store) for one in parts)
            return None if None in terms else self.interned(kind, terms)

        place = self.place(node, scope)

        if place is None:
            return None

        place = self.origin(place)
        return self.terms.get(place, ("at", place))

    def interned(self, *parts: Any) -> tuple[str, int]:
        """A short name for a term or a product. One that holds others twice, which hold
        others twice, would take long to compare."""

        return "made of", self.names.setdefault(parts, len(self.names))

    def sized(self, node: Any, scope: Scope, store: Store) -> bool:
        """Whether every value that an expression can have has a length."""

        kinds = facts.kinds(self.again(node, scope, store))
        return bool(kinds) and facts.INDEXABLE.issuperset(kinds)

    def around(self, store: Store, relations: Iterable[linear.Relation]) -> list[linear.Relation]:
        """``relations`` with all that is known about their atoms, with products multiplied out.

        What a call promises holds only where the call has happened. So it is added only
        for a symbol that something else already speaks of.
        """

        found = [*store[RELATIONS], *relations]
        todo = [name for _, form in found for name in form.atoms()]
        seen = set()
        known: dict[Any, Range] = {}

        while todo:
            name = todo.pop()

            if name in seen:
                continue

            seen.add(name)
            limits = self.limits(name, store, known)

            if limits.low is not None:
                found += linear.at_most(linear.number(limits.low), linear.atom(name))

            if limits.high is not None:
                found += linear.at_most(linear.atom(name), linear.number(limits.high))

            if name in self.factors:
                todo += [one for form in self.factors[name] for one in form.atoms()]

                if name in self.expanded:
                    todo += self.expanded[name].atoms()
            elif name[0] in self.promises:
                found += self.promises[name[0]]
                todo += [one for _, form in self.promises[name[0]] for one in form.atoms()]

        return [(kind, self.flat(form)) for kind, form in found]

    def limits(self, name: Any, store: Store, known: dict[Any, Range]) -> Range:
        """The range of an atom, from the facts. ``known`` keeps the answers, since a
        product can hold the same product many times."""

        if name not in known:
            if name not in self.factors:
                known[name] = facts.bounds(self.fact_at(name, store)) or Range()
            else:
                ranges = [self.limits_of(form, store, known) for form in self.factors[name]]
                (found,) = _arithmetic("mul", ranges[0], ranges[-1])

                if len(ranges) == 1:  # a number times itself
                    found = Range(max(found.low or 0, 0), found.high)

                known[name] = Range(*(
                    None if one is None or one.bit_length() > linear.BITS else one for one in (found.low, found.high)))

        return known[name]

    def limits_of(self, form: Form, store: Store, known: dict[Any, Range]) -> Range:
        found = Range(form.constant, form.constant)

        for name, factor in form.terms:
            (scaled,) = _arithmetic("mul", self.limits(name, store, known), Range(factor, factor))
            (found,) = _arithmetic("add", found, scaled)

        return found

    def refuted(self, store: Store, relations: Iterable[linear.Relation]) -> bool:
        """Whether these relations cannot hold here."""

        found = linear.contradictory(self.around(store, relations))
        self.gave_up |= found is None
        return found is True

    def impossible(self, store: Store | None) -> bool:
        """Whether relations show that nothing arrives here."""

        return store is None or bool(store[RELATIONS]) and self.refuted(store, ())

    def integers(self, node: Any, scope: Scope, store: Store | None) -> Store | None:
        """The store after an expression has a value: what it adds up are integers."""

        relation = self.node(node)

        if relation.kind in ("add", "sub", "mul"):
            for role in ("left", "right"):
                part = relation.roles[role]
                store = self.teach(store, self.place(part, scope), lambda old: facts.meet(old, INT))
                store = self.integers(part, scope, store)

        return store

    def related(self, kind: str, truth: bool, roles: Mapping[str, Any], scope: Scope, store: Store) -> Store | None:
        """The store after a comparison has been ``truth``, with what it says about sums."""

        relations = self.compared(kind, truth, roles, scope, store)
        kept = store[RELATIONS]

        for relation in relations:
            if not relation[1].terms:
                if linear.contradictory((relation,)):
                    return None
            else:
                kept = dict.fromkeys((*kept, relation))

        store = {**store, RELATIONS: tuple(kept)[:RELATED]} if relations else store

        if kind == "eq" and (pair := self.pair(roles, scope, store)) is not None and not all(
                isinstance(term, Form) for term in pair):
            if not truth and len(pair) == 1:  # no value differs from itself
                return None

            pairs = store.get(EQUALS, frozenset())

            if len(pairs) < RELATED:
                store = {**store, EQUALS: pairs | {(truth, pair)}}

        return store

    def pair(self, roles: Mapping[str, Any], scope: Scope, store: Store) -> frozenset | None:
        """The terms of the two sides of an equation."""

        terms = {self.term(roles[role], scope, store) for role in ("left", "right")}
        return None if None in terms else frozenset(terms)

    def compared(self, kind: str, truth: bool, roles: Mapping[str, Any], scope: Scope,
                 store: Store) -> tuple[linear.Relation, ...]:
        left, right = (self.sum(roles[role], scope, store) for role in ("left", "right"))

        if left is not None and right is not None:
            if kind == "lt":
                return linear.less(left, right) if truth else linear.at_most(right, left)

            return linear.equal(left, right) if truth else linear.different(left, right)

        sides = roles["left"], roles["right"]

        # Equal values have equal lengths, if they have one.
        if kind == "eq" and truth and any(self.sized(side, scope, store) for side in sides):
            left, right = (self.size(side, scope, store) for side in sides)

            if left is not None and right is not None:
                return linear.equal(left, right)

        # There is only one tuple without parts, so one of two different tuples has some.
        if kind == "eq" and not truth and all(self.tuples(side, scope, store) for side in sides):
            left, right = (self.size(side, scope, store) for side in sides)

            if left is not None and right is not None:
                return linear.less(linear.NOTHING, left + right)

        return ()

    def tuples(self, node: Any, scope: Scope, store: Store) -> bool:
        return facts.kinds(self.again(node, scope, store)) == ("tuple",)

    def joined(self, ways: list[Store | None]) -> Store | None:
        """What holds whichever way was taken."""

        ways = [way for way in ways if way is not None]

        if len(ways) < 2:
            return ways[0] if ways else None

        one, other = ways
        found = {symbol: fact if fact is other[symbol] else facts.union(fact, other[symbol])
                 for symbol, fact in one.items() if symbol >= 0 and symbol in other}
        common = [relation for relation in one[RELATIONS] if relation in other[RELATIONS]]

        for held, way in ((one, other), (other, one)):
            common += [relation for relation in held[RELATIONS]
                       if relation not in common and self.means(relation[1], way) and self.follows(relation, way)]

        found[RELATIONS] = tuple(common[:RELATED])
        found[EQUALS] = one.get(EQUALS, frozenset()) & other.get(EQUALS, frozenset())
        return found

    def means(self, form: Form, store: Store) -> bool:
        """Whether every name in a sum certainly stands for an integer here.

        It does not if it is the result of a call that has not happened, or if the value
        may be of another kind. The range of such a name speaks of a number that may not
        exist.
        """

        todo, seen = form.atoms(), set()

        while todo:
            name = todo.pop()

            if name in seen:
                continue

            seen.add(name)

            if name in self.factors:
                todo += [one for factor in self.factors[name] for one in factor.atoms()]
                continue

            symbol, path = name

            if symbol in self.promises and symbol not in store:
                return False

            measured = path[-1:] == ("len",)
            kinds = facts.kinds(self.fact_at((symbol, path[:-1] if measured else path), store))

            if not kinds or not (facts.INDEXABLE if measured else {"int"}).issuperset(kinds):
                return False

        return True

    def follows(self, relation: linear.Relation, store: Store) -> bool:
        kind, form = relation
        zero = linear.NOTHING
        return self.refuted(store, linear.less(zero, form) if kind == "le" else linear.equal(zero, form))

    # -- whether a condition holds

    def ask(self, question: str, node: Any, scope: Scope, store: Store, answer: Callable[[], Any]) -> Any:
        """The answer to a question about a claim, which often comes up many times."""

        key = question, node, id(scope), id(store)

        if key not in self.asked:
            self.asked[key] = answer(), scope, store  # both are kept, so no other can get their id

        return self.asked[key][0]

    def holds(self, node: Any, scope: Scope, store: Store) -> bool:
        """Whether a condition certainly has a value, and is true."""

        return self.defined(node, scope, store) and self.true(node, scope, store) or self.impossible(store)

    def true(self, node: Any, scope: Scope, store: Store | None) -> bool:
        """Whether a condition is certainly true if it has a value."""

        return store is None or self.ask("true", node, scope, store, lambda: self._true(node, scope, store))

    def _true(self, node: Any, scope: Scope, store: Store) -> bool:
        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if self.again(node, scope, store) == facts.value(True):
            return True

        if kind == "if":
            yes, no = (self.case(roles["cond"], truth, scope, store) for truth in (True, False))
            return (
                (self.true(roles["then"], scope, yes) or self.fails(roles["cond"], scope, store))
                and (self.true(roles["else"], scope, no) or self.true(roles["cond"], scope, store))
            )

        if kind == "arg":
            place = self.place(node, scope)

            if place is not None and (test := self.tested(place)) is not None:
                return self.true(*test, store)

        return kind in ("lt", "eq") and self.compares(kind, True, roles, scope, store)

    def case(self, condition: Any, truth: bool, scope: Scope, store: Store | None) -> Store | None:
        """The store of one case of a proof."""

        if store is None:
            return None

        return self.ask(f"case {truth}", condition, scope, store,
                        lambda: self.recalled(self.learn(condition, truth, scope, store)))

    def recalled(self, store: Store | None) -> Store | None:
        """The store with all that the calls before it guarantee.

        What a call guarantees may have cases, and the store kept only what they have in
        common. So each guarantee is learned again, in the order of the calls: a store holds
        the symbol of a call only where the call has happened, and then the calls in its
        arguments have happened too.
        """

        for symbol, (_, _, arguments) in reversed(self.guarantees.items()):
            if store is not None and symbol in store:
                store = {**arguments, **store}

        for symbol, (code, names, _) in self.guarantees.items():
            if store is not None and symbol in store:
                store = self.learn(code, True, names, store)

        return store

    def tested(self, place: Place) -> tuple[Any, Scope] | None:
        """The condition whose answer a place holds, with its scope."""

        symbol, path = self.origin(place)
        return None if path else self.tests.get(symbol)

    def _literal(self, node: Any) -> Any:
        relation = self.node(node)
        return relation.payload if relation.kind == "lit" else None

    def fails(self, node: Any, scope: Scope, store: Store | None) -> bool:
        """Whether a condition is certainly not true."""

        return store is None or self.ask("fails", node, scope, store, lambda: self._fails(node, scope, store))

    def _fails(self, node: Any, scope: Scope, store: Store) -> bool:
        if not facts.meet(self.again(node, scope, store), facts.value(True)):
            return True

        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if kind == "if":
            yes, no = (self.case(roles["cond"], truth, scope, store) for truth in (True, False))
            return (
                (self.fails(roles["then"], scope, yes) or self.fails(roles["cond"], scope, store))
                and (self.fails(roles["else"], scope, no) or self.true(roles["cond"], scope, store))
            )

        return kind in ("lt", "eq") and self.compares(kind, False, roles, scope, store)

    def compares(self, kind: str, truth: bool, roles: Mapping[str, Any], scope: Scope, store: Store) -> bool:
        """Whether a comparison certainly has the answer ``truth``."""

        if kind == "eq" and (pair := self.pair(roles, scope, store)) is not None:
            if truth and len(pair) == 1 or (truth, pair) in store.get(EQUALS, ()):
                return True

        opposite = self.compared(kind, not truth, roles, scope, store)

        return bool(opposite) and self.refuted(store, opposite)

    def defined(self, node: Any, scope: Scope, store: Store | None) -> bool:
        """Whether an expression of a condition certainly has a value of the right kind."""

        return store is None or self.ask("defined", node, scope, store, lambda: self._defined(node, scope, store))

    def _defined(self, node: Any, scope: Scope, store: Store) -> bool:
        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if kind in ("lit", "arg"):
            return True

        if kind == "if":
            return (
                self.defined(roles["cond"], scope, store)
                and set(self.again(roles["cond"], scope, store)) <= set(BOOL)
                and all(
                    self.defined(roles[role], scope, self.case(roles["cond"], truth, scope, store))
                    for role, truth in (("then", True), ("else", False))
                )
            )

        operands = roles["items"] if kind == "tuple" else [roles[role] for role in _CODE[kind]]

        if not all(self.defined(one, scope, store) for one in operands):
            return False

        kinds = [set(facts.kinds(self.again(one, scope, store))) for one in operands]

        if kind in ("add", "sub", "mul", "lt"):
            return kinds[0] | kinds[1] <= {"int"}

        if kind == "concat":
            return kinds[0] | kinds[1] <= {"tuple"}

        if kind == "len":
            return kinds[0] <= facts.SIZED

        if kind in ("item", "slice"):
            size = self.size(operands[0], scope, store)
            bounds = [self.sum(one, scope, store) for one in operands[1:]]

            if not kinds[0] <= facts.SIZED - {"map"} or size is None or None in bounds:
                return False

            steps = [linear.NOTHING, *bounds, size]
            wrong = [linear.less(b, a) for a, b in zip(steps, steps[1:])]

            if kind == "item":
                wrong[-1] = linear.at_most(size, bounds[0])

            return all(self.refuted(store, one) for one in wrong)

        return True

    # -- expressions

    def node(self, entity: Any) -> Any:
        return entity if isinstance(entity, Code) else _node_at(self.program.state, self.entity, entity)

    def value(self, node: EntityID, scope: Scope, store: Store | None, tail: bool = False) -> Fact:
        """What an expression can be. The end of a function's body is its result."""

        while True:
            if store is None:
                return ()

            relation = self.node(node)
            kind, roles = relation.kind, relation.roles

            if kind == "let":
                name = _decode(relation.payload)

                if name in scope:
                    return ()  # the machine refuses a name that is in scope

                fact = self.value(roles["value"], scope, store)
                symbol, store = self.bind(roles["value"], fact, scope, store)
                scope, node = {**scope, name: symbol}, roles["body"]
            elif kind == "seq":
                for item in roles["items"][:-1]:
                    store = self.promised_by(item, store if self.value(item, scope, store) else None)

                node = roles["items"][-1]
            else:
                break

        if kind == "if":
            condition = facts.meet(self.value(roles["cond"], scope, store), BOOL)
            found = []

            for role, truth in (("then", True), ("else", False)):
                taken = store

                if not facts.meet(condition, facts.value(truth)):
                    taken = None

                found.append(self.value(roles[role], scope, self.learn(roles["cond"], truth, scope, taken), tail))

            return facts.union(*found)

        if not self.quiet and kind in _NAMED:
            if node in self.visited:  # it runs in two places and may give two values
                self.shared.add(node)
                self.made.pop(node, None)

            self.visited.add(node)

        fact = self.operation(node, relation, scope, store)

        if not self.quiet and fact and kind in _NAMED and self.place(node, scope) is None:
            self.name(node, self.symbol(), fact)

        if tail and not self.quiet and not self.closed and fact:
            if self.result is not None:
                self.judge("guarantees", self.entity, node, None, self.result, fact, self.program.types, "function",
                           scope, store)

            if self.clauses.guarantees is not None:
                symbol, inside = self.bind(node, fact, scope, store)
                failure = self.claim("guarantees", self.program, self.entity, node, self.clauses.guarantees,
                                     {**self.params, RESULT: symbol}, inside, "function")
                self.failures += () if failure is None else (failure,)

        return fact

    def operation(self, node: EntityID, relation: Any, scope: Scope, store: Store | None) -> Fact:
        kind, roles = relation.kind, relation.roles

        def each(*nodes: EntityID) -> list[tuple[EntityID, Fact]]:
            nonlocal store
            found = []

            for at in nodes:
                found.append((at, self.value(at, scope, store)))

                if not found[-1][1]:
                    store = None  # what comes after an operand that fails does not run

            return found

        if kind == "lit":
            return facts.value(relation.payload)

        if kind == "arg":
            name = _decode(relation.payload)
            return self.read(scope[name], store) if isinstance(name, str) and name in scope else ()

        if kind == "call":
            found = each(*roles["args"])
            return self.call(node, roles["target"], found, scope, store)

        if kind == "closure":
            self.closure(relation)
            return (Kind("closure"),)

        if kind == "tuple":
            return facts.tuple_of(fact for _, fact in each(*roles["items"]))

        if kind == "read":
            fact, self.used["cell", roles["cell"]] = self.interface.cell(roles["cell"])
            return fact

        if kind == "write":
            allowed, self.used["cell", roles["cell"]] = self.interface.cell(roles["cell"])
            return facts.meet(self.value(roles["value"], scope, store), allowed)

        if kind == "catch":
            return facts.union(
                facts.tuple_of((facts.value("ok"), self.value(roles["body"], scope, store))), _FAILED)

        found: dict[str, Fact] = {}

        for role in _CODE.get(kind, ()):
            endpoint = roles[role]
            parts = each(*endpoint) if isinstance(endpoint, tuple) else each(endpoint)
            found[role] = parts[0][1] if parts else ANY

        if store is None or kind in ("raise", "invalid"):
            return ()

        if kind in ("add", "sub", "mul", "lt"):
            left, right = (facts.bounds(found[role]) for role in ("left", "right"))
            return () if left is None or right is None else _arithmetic(kind, left, right)

        if kind == "eq":
            left, right = found["left"], found["right"]

            if not facts.meet(left, right):
                return facts.value(False)

            one = facts.only(left)
            return facts.value(True) if one is not None and one == facts.only(right) else BOOL

        if kind in ("len", "item"):
            fact = facts.follow(found["tuple"], ("len",)) if kind == "len" else _item(found["tuple"], found["index"])
            return facts.meet(fact, self.fact_at(self.place(node, scope), store))

        if kind == "slice":
            return self.slice(roles, found, scope)

        if kind == "concat":
            return _concat(found["left"], found["right"])

        if kind == "inspect":
            return facts.union(*(
                facts.tuple_of((facts.value(one), facts.union(tuple(
                    part for part in facts.opened(found["value"]) if part.kind == one))))
                for one in facts.kinds(found["value"])
            ))

        return _RESULTS.get(kind, ANY)

    def slice(self, roles: Mapping[str, Any], found: Mapping[str, Fact], scope: Scope) -> Fact:
        start, stop = facts.bounds(found["start"]), facts.bounds(found["stop"])

        for bound in (start, stop):
            if bound is None or bound.high is not None and bound.high < 0:
                return ()  # the machine does not count from the end

        first = start.low if start.low == start.high else None
        last = stop.low if stop.low == stop.high else None
        whole = self.place(roles["tuple"], scope)
        to_end = whole is not None and self.place(roles["stop"], scope) == (whole[0], (*whole[1], "len"))
        parts: list[Fact] = []

        for one in facts.opened(found["tuple"]):
            if one.kind in ("str", "bytes", "list"):
                parts.append((Kind(one.kind),))
            elif one.kind == "tuple":
                tuple_ = facts.as_tuple(one)

                if first is not None and to_end:
                    if tuple_.top is None or first <= tuple_.top:
                        top = None if tuple_.top is None else tuple_.top - first
                        parts.append(facts.tuple_of(tuple_.items[first:], tuple_.rest, top))
                elif first is not None and last is not None and last - first <= facts.PARTS:
                    if first <= last and (tuple_.top is None or last <= tuple_.top):
                        parts.append(facts.tuple_of(tuple_.part(at) for at in range(first, last)))
                else:
                    parts.append(facts.tuple_of((), facts.union(*tuple_.items, tuple_.rest), tuple_.top))
            elif one.kind in facts.INDEXABLE:
                parts.append(facts.of_kind("tuple"))

        return facts.union(*parts)

    def closure(self, relation: Any) -> None:
        """Look for calls that can only fail. The others are checked when they happen."""

        if self.quiet:
            return

        payload = _decode(relation.payload)
        names = [name for part in (payload["params"], payload["captures"]) if isinstance(part, tuple)
                 for name in part if isinstance(name, str)]
        scope = {name: self.symbol() for name in names}
        self.closed += 1
        self.given.update(dict.fromkeys(scope.values(), ANY))
        self.value(relation.roles["body"], scope, {**dict.fromkeys(scope.values(), ANY), RELATIONS: ()})
        self.closed -= 1

    # -- conditions

    def again(self, node: EntityID, scope: Scope, store: Store) -> Fact:
        """The fact of an expression whose claims are already made."""

        self.quiet += 1

        try:
            return self.value(node, scope, store)
        finally:
            self.quiet -= 1

    def learn(self, node: EntityID, truth: bool, scope: Scope, store: Store | None, depth: int = 0,
              known: dict | None = None) -> Store | None:
        """The store where a condition has been ``truth``, or None if it cannot be.

        ``known`` keeps the answers of one question. Both ways through a condition ask
        about the same parts, which would double the work at each level.
        """

        if store is None or depth > LEARNING:
            return store

        known = (self.asked if self.asked is not None else {}) if known is None else known
        question = node, truth, id(scope), id(store)

        if question not in known:
            known[question] = scope, store, self.learned(node, truth, scope, store, depth, known)

        return known[question][2]

    def learned(self, node: EntityID, truth: bool, scope: Scope, store: Store, depth: int,
                known: dict) -> Store | None:
        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if kind == "if":
            # What ``and`` joins is all true, and what ``or`` joins is all false.
            for role, other in (("then", "else"), ("else", "then")):
                if self._literal(roles[other]) is (not truth) and self._literal(roles[role]) is None:
                    way = self.learn(roles["cond"], role == "then", scope, store, depth + 1, known)
                    return self.learn(roles[role], truth, scope, way, depth, known)

            ways = []

            for role, first in (("then", True), ("else", False)):
                way = self.learn(roles["cond"], first, scope, store, depth + 1, known)
                ways.append(self.learn(roles[role], truth, scope, way, depth + 1, known))

            return self.joined(ways)

        if kind not in ("eq", "lt"):
            if not facts.meet(self.again(node, scope, store), facts.value(truth)):
                return None

            place = self.place(node, scope)
            store = self.teach(store, place, lambda old: facts.meet(old, facts.value(truth)))

            if place is not None and (test := self.tested(place)) is not None:
                node, scope = test
                return self.learn(node, truth, scope, store, depth + 1, known)

            return store

        sides = [self.again(roles[role], scope, store) for role in ("left", "right")]

        if kind == "lt":
            low, high = map(facts.bounds, sides)

            if low is None or high is None:
                return None

            if truth:
                limits = (Range(None, None if high.high is None else high.high - 1),
                          Range(None if low.low is None else low.low + 1, None))
            else:
                limits = Range(high.low, None), Range(None, low.high)

            lessons = [lambda old, limit=limit: facts.meet(old, (limit,)) for limit in limits]
        elif truth:
            lessons = [lambda old, other=other: facts.meet(old, other) for other in reversed(sides)]
        else:
            singles = [facts.only(side) for side in reversed(sides)]
            lessons = [lambda old, one=one: old if one is None else facts.without(old, one) for one in singles]

        for role, side, lesson in zip(("left", "right"), sides, lessons):
            if not lesson(side):
                return None

            store = self.integers(roles[role], scope, self.teach(store, self.place(roles[role], scope), lesson))

        return None if store is None else self.related(kind, truth, roles, scope, store)


_CODE = {  # the operands of the operations that evaluate all of them, in order
    **dict.fromkeys(("add", "sub", "mul", "lt", "eq", "concat"), ("left", "right")),
    "len": ("tuple",), "item": ("tuple", "index"), "slice": ("tuple", "start", "stop"), "inspect": ("value",),
    "record": ("kind", "fields"), "raise": ("kind", "detail"), "function": ("params", "body"),
    "apply": ("function", "args"), "applyv": ("function", "args"), "quote": ("holes",), "unquote": ("expr",),
    "activate": ("values",), "trial": ("args", "values"),
}
_NAMED = frozenset({"call", "read", "write", "item", "apply", "applyv"})  # nodes whose value gets a symbol
_ENTITY = facts.of_kind("entity_id")
_STR = facts.of_kind("str")
_TUPLE = facts.of_kind("tuple")
_FAILED = facts.tuple_of((facts.value("failed"), facts.tuple_of((_STR, _STR, ANY, facts.tuple_of((_ENTITY, _ENTITY))))))
_RESULTS = {
    "ref": _ENTITY,
    "code": facts.tuple_of((_TUPLE, _TUPLE)),
    "linksof": facts.tuple_of((), facts.tuple_of((_STR, _ENTITY))),
    "function": facts.of_kind("function"),
    "record": facts.union(*map(facts.of_kind, ("cell", "constraint", "relation"))),
    "activate": facts.value(None),
}


def _joined(code: Code) -> Iterable[Code]:
    """The parts that ``and`` joins, in order."""

    while code.kind == "if" and code.roles["else"].kind == "lit" and code.roles["else"].payload is False:
        yield from _joined(code.roles["cond"])
        code = code.roles["then"]

    yield code


def _places(code: Code) -> Iterable[Code]:
    """The names, lengths and parts that a condition speaks of."""

    if code.kind == "arg" or code.kind in ("len", "item") and code.roles["tuple"].kind in ("arg", "slice", "item"):
        yield code
        return

    for part in code.roles.get("items", ()) if code.kind == "tuple" else code.roles.values():
        yield from _places(part)


def _condition_text(program: Program, function: EntityID, condition: Any) -> str:
    from .syntax.printer import condition_text  # text is only for people

    return condition_text(program.state, function, condition)


def _is_long(number: int) -> bool:
    """Whether the exact value of a number is forgotten. Squares double the length, and a check must not take as long as the
    program. The limit is far above all that programs compare, so that no claim is lost that matters."""

    return number.bit_length() > DIGITS


def _at_least(number: int) -> int | None:
    """A number that is not greater and not long, if there is one."""

    return number if not _is_long(number) else 2 ** (DIGITS - 1) if number > 0 else None


def _arithmetic(kind: str, a: Range, b: Range) -> Fact:
    def add(x: int | None, y: int | None, sign: int = 1) -> int | None:
        return None if x is None or y is None else x + sign * y

    if kind == "add":
        return (Range(add(a.low, b.low), add(a.high, b.high)),)

    if kind == "sub":
        return (Range(add(a.low, b.high, -1), add(a.high, b.low, -1)),)

    if kind == "lt":
        if a.high is not None and b.low is not None and a.high < b.low:
            return facts.value(True)

        if a.low is not None and b.high is not None and a.low >= b.high:
            return facts.value(False)

        return BOOL

    if None not in (a.low, a.high, b.low, b.high):
        corners = [x * y for x in (a.low, a.high) for y in (b.low, b.high)]
        high = _at_least(-max(corners))
        return (Range(_at_least(min(corners)), None if high is None else -high),)

    if a.low is not None and b.low is not None and a.low >= 0 and b.low >= 0:
        return (Range(_at_least(a.low * b.low), None),)

    return INT


def _item(whole: Fact, index: Fact) -> Fact:
    at = facts.bounds(index)
    # A record also takes the name of a field.
    named = ANY if "str" in facts.kinds(index) and any(
        kind in facts.INDEXABLE - facts.SIZED for kind in facts.kinds(whole)) else ()

    if at is None:
        return named

    if at.low is not None and at.high is not None and at.high - max(at.low, 0) < facts.PARTS:
        return facts.union(named, *(facts.part_at(whole, one) for one in range(max(at.low, 0), at.high + 1)))

    return facts.union(named, facts.every_part(whole))


def _concat(left: Fact, right: Fact) -> Fact:
    found = []

    for a in map(facts.as_tuple, facts.opened(left)):
        for b in map(facts.as_tuple, facts.opened(right)):
            if a is None or b is None:
                continue

            if a.top == len(a.items):
                top = None if b.top is None else a.top + b.top
                found.append(facts.tuple_of((*a.items, *b.items), b.rest, top))
            else:
                top = None if a.top is None or b.top is None else a.top + b.top
                found.append(facts.tuple_of(a.items, facts.union(a.rest, *b.items, b.rest), top))

    return facts.union(*found)


# -- whole programs --------------------------------------------------------------------

# Answers by the code of a function, each with what it depended on. The same function is
# checked again for every version of a program that runs for long.
_ANSWERS: OrderedDict[Any, list["Answer"]] = OrderedDict()
_KEPT, _KEPT_EACH = 2000, 4


@dataclass(frozen=True)
class Answer:
    used: dict[tuple[str, EntityID], Any]  # what the answer depends on
    failures: tuple[Failure, ...]
    checks: frozenset[EntityID]  # calls that are checked when they happen


def _check(program: Program, interface: Any, entity: EntityID) -> tuple[Failure, ...]:
    """What fails in one function of ``program``, whose calls meet ``interface``."""

    try:
        return _answer(program, interface, entity).failures
    except RecursionError:
        body = _definition_of(program.state.values[entity]).body
        return (Failure("signature", entity, (entity, body), ConstraintResult.UNKNOWN, "function",
                        note="is nested too deeply to check"),)


def _answer(program: Program, interface: Any, entity: EntityID) -> Answer:
    state = program.state
    owned = state.owned_children(entity)
    code = (state.values[entity].version_id, tuple(state.values[node].version_id for node in owned),
            program.callee(entity).key)
    answers = _ANSWERS.setdefault(code, [])
    _ANSWERS.move_to_end(code)

    for answer in answers:
        if all((interface.callee(target).key if kind == "callee" else interface.cell(target)[1]) == key
               for (kind, target), key in answer.used.items()):
            return answer

    if (node := program.foreign(entity)) is None:
        walk = _Walk(program, interface, entity)
        answer = Answer(walk.used, walk.run(), frozenset(walk.checks))
    else:
        answer = Answer({}, (Failure(
            "signature", entity, (entity, entity), VIOLATED, "function",
            note=f"has the code {node.value}, which it does not own"),), frozenset())

    answers.append(answer)
    del answers[:-_KEPT_EACH]

    while len(_ANSWERS) > _KEPT:
        _ANSWERS.popitem(last=False)

    return answer


def check_state(state: State) -> tuple[Failure, ...]:
    """Every claim of a program that is not established."""

    program = program_of(state)

    if not program.signatures:
        return tuple(program.malformed)

    return (*program.malformed, *(
        failure for entity in sorted(state.values) if program.concerned(entity)
        for failure in _check(program, program, entity)
    ))


def wrong_cells(state: State) -> tuple[Failure, ...]:
    """Every cell whose first value is not established to have its type. ``Runtime`` refuses the first of them."""

    found, types = [], program_of(state).types

    for cell, declaration in sorted(cells_of(state).items()):
        needed, first = declaration.constraint, declaration.initial
        result = needed.evaluate(first, None, state)

        if result is SATISFIED:
            continue

        fact = facts.value(first)
        item = _wrong_item(fact, needed, types)
        found.append(Failure(
            "cell", cell, (cell, cell), result, "cell", None, needed, facts.failing(fact, needed, types),
            (kind_of(first),), note=_fact_text(fact) + (item.text if item else ""), item=item))

    return tuple(found)


def check_running(old: State, new: State, running: Iterable[EntityID]) -> tuple[Failure, ...]:
    """What fails if ``running`` functions of ``old`` continue and call the code of ``new``."""

    before, after = program_of(old), program_of(new)
    interface = _During(before, after)
    return tuple(
        replace(failure, running=True) for entity in sorted(set(running))
        if before.concerned(entity, after)
        for failure in _check(before, interface, entity)
    )


def unproven(caller: State, function: EntityID, node: EntityID, called: State, target: EntityID) -> bool:
    """Whether a call must be checked because its function allows what is not known."""

    program = program_of(called)

    if target not in program.lenient:
        return False

    # Nothing is remembered about old code that calls a newer version.
    return caller is not called or program.unproven(function, node)


def refused_argument(
    state: State,
    entity: EntityID,
    args: Iterable[Any],
    where: Where,
    evaluate: Callable[[Constraint, Any], ConstraintResult],
    lasting: bool,
) -> Failure | None:
    """What a call does not establish: the type of an argument, or the condition on them.

    ``lasting`` says that ``evaluate`` always gives the same answer about the same content.
    """

    program = program_of(state)
    callee = program.callee(entity)
    args = tuple(args)

    if not callee.typed:
        return None

    for name, constraint, arg in zip(callee.params, callee.needs, args):
        if constraint is None:
            continue

        failed, note = constraint, "a value that is nested too deeply to check"

        try:
            arg = canonicalize(arg)

            if lasting and isinstance(arg, CanonicalNode) and not isinstance(constraint, IsKind):
                result = program.fitting(entity, name, arg, lambda: evaluate(constraint, arg))
            else:
                result = evaluate(constraint, arg)

            if result is SATISFIED:
                continue

            fact = facts.value(arg)
            failed = facts.failing(fact, constraint, callee.types)
            item = _wrong_item(fact, constraint, callee.types)
            note = _fact_text(fact) + (item.text if item else "")
        except RecursionError:
            result = ConstraintResult.UNKNOWN

        return Failure(
            "requires", entity, where, result, "caller", name, constraint, failed, (kind_of(arg),), note=note)

    if callee.clauses.requires is None:
        return None

    for part in conditions.parts_of(callee.clauses.requires):
        answer = conditions.holds(callee.params, part, args)

        if answer is not True:
            return Failure(
                "requires", entity, where, UNKNOWN if answer is None else VIOLATED, "caller",
                failed=part, condition=callee.clauses.requires, note=_condition_text(program, entity, part))

    return None
