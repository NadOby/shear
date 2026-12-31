"""Prove the types on function lines before a program is activated (docs/checked_types.md).

A function's types are a ``signature`` relation beside it: a constraint, or None, for
each parameter and one for the result. ``check_state`` proves that every call and every
result keeps them, and ``check_running`` that code which is still running can go on with
a new version. Both follow each function once and keep facts about its names
(``shear/facts.py``). Only Satisfied is accepted.

Calls that cannot be seen in advance are checked when they happen, by
``refused_argument``: from the host, through ``apply`` or ``trial``, and in closures.

The machine and the runtime import this module only when they need it, because it reads
graph form.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any, Callable, Iterable, Mapping

from . import facts
from .canonical import canonicalize
from .cells import cell_declaration
from .constraints import Constraint, ConstraintResult, kind_of
from .facts import ANY, BOOL, INT, SATISFIED, VIOLATED, Exact, Fact, Kind, Range, Types
from .identity import EntityID
from .lang import _decode, _definition_of, _node_at, function_of
from .relations import relation_of
from .state import State

SIGNATURE_KIND, SIGNATURE_ROLE = "signature", "function"

Where = tuple[EntityID, EntityID]


@dataclass(frozen=True)
class Failure:
    """One claim that is not established, for ``ContractRejected``."""

    clause: str  # "requires", "guarantees", "arity", "removed" or "signature"
    contract: EntityID  # the function whose types make the claim
    where: Where  # the function and the node to blame
    result: ConstraintResult
    must_fix: str  # "caller" or "function"
    parameter: str | None = None
    constraint: Constraint | None = None
    failed: Constraint | None = None
    got: tuple[str, ...] | None = None  # the possible kinds
    running: bool = False
    note: str = field(default="", compare=False)  # what arrives, for people

    def facts(self) -> tuple[tuple[str, Any], ...]:
        """What a program can know about the failure. A fact that does not apply is left out."""

        found = {
            "clause": self.clause,
            "contract": self.contract,
            "result": self.result.value,
            "must_fix": self.must_fix,
            "parameter": self.parameter,
            "constraint": self.constraint,
            "failed": self.failed,
            "got": self.got,
            "running": True if self.running else None,
        }
        return tuple(sorted((name, known) for name, known in found.items() if known is not None))

    def __str__(self) -> str:
        function, node = self.where
        name = self.contract.value

        wanted, given = _type_text(self.constraint), self.note

        if self.running and wanted == given:  # an update gave the name another meaning
            wanted, given = (
                (f"the new {wanted}", f"the old {given}") if self.clause == "requires"
                else (f"the old {wanted}", f"the new {given}")
            )

        if self.clause == "requires":
            text = f"{self.parameter} of {name} needs {wanted} and gets {given}"
        elif self.clause == "guarantees":
            text = f"{name} promises {wanted} and returns {given}"
        elif self.clause == "removed":
            text = f"{name} is gone"
        else:
            text = f"{name} {self.note}"

        still = f"{function.value} is still running: " if self.running else ""
        return f"{still}{text} (at {node.value})"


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
    past: Callee | None = None  # what the same call met before an update


_NO_TYPES: Mapping[str, Constraint | None] = MappingProxyType({})


class Program:
    """The functions of a state with their types."""

    def __init__(self, state: State) -> None:
        self.state = state
        self.types = Types(state)
        self.signatures: dict[EntityID, tuple[Mapping[str, Constraint | None], Constraint | None]] = {}
        self.malformed: list[Failure] = []
        self._callees: dict[EntityID, Callee] = {}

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
            params, result = _decode(payload)
            params = {name: None if one is None else Constraint.from_content(one) for name, one in params}
            result = None if result is None else Constraint.from_content(result)
        except (TypeError, ValueError, IndexError):
            problem = "has types that cannot be read"
        else:
            if definition is None:
                problem = "has types and is not a function"
            elif tuple(params) != definition.params:
                problem = f"has the parameters {definition.params} and types for {tuple(params)}"
            elif target in self.signatures:
                problem = "has types twice"
            else:
                self.signatures[target] = MappingProxyType(params), result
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
            self._callees[entity] = Callee(
                params, needs, self.types.fact(result), entity in self.signatures, self.types,
                (params, entity in self.signatures, *map(self.types.mark, (*needs, result))),
            )

        return self._callees[entity]

    def cell(self, entity: EntityID) -> tuple[Fact, Any]:
        """What reading a cell gives, and its key."""

        held = self.state.values.get(entity)
        declaration = None if held is None else cell_declaration(held)

        if declaration is None:
            return (), None

        return self.types.fact(declaration.constraint), self.types.mark(declaration.constraint)

    def concerned(self, entity: EntityID, *others: "Program") -> bool:
        """Whether a function has types or can call one that has."""

        if _definition_of(self.state.values[entity]) is None:
            return False

        # The machine follows the call nodes. The link table need not agree with them.
        targets = {entity}

        for node in self.state.owned_children(entity):
            relation = relation_of(self.state.values[node])

            if relation is not None and relation.kind == "call":
                targets.add(relation.roles.get("target"))

        return any(not targets.isdisjoint(program.signatures) for program in (self, *others))


class _During:
    """What code of ``old`` meets that keeps running after the switch to ``new``.

    Its calls may have happened before the switch or happen after it.
    """

    def __init__(self, old: Program, new: Program) -> None:
        self.old, self.new = old, new

    def callee(self, entity: EntityID) -> Callee:
        old, new = self.old.callee(entity), self.new.callee(entity)
        return old if old.key == new.key else replace(
            new, typed=old.typed or new.typed, key=(old.key, new.key), past=old)

    def cell(self, entity: EntityID) -> tuple[Fact, Any]:
        old, new = self.old.cell(entity), self.new.cell(entity)
        return old if old[1] == new[1] else (facts.union(old[0], new[0]), (old[1], new[1]))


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
Store = Mapping[int, Fact]
LEARNING = 12  # nested conditions that are looked into


class _Walk:
    """Follow the code of one function, with a fact for each name.

    ``store`` holds the fact of each symbol, and is None where nothing can arrive.
    ``links`` holds the place that a symbol was read from: a test of one teaches about
    the other. Values never change, so all of this stays true once it is known.
    """

    def __init__(self, program: Program, interface: Any, entity: EntityID) -> None:
        self.program, self.interface, self.entity = program, interface, entity
        self.failures: list[Failure] = []
        self.used: dict[tuple[str, EntityID], Any] = {}  # what the answer depends on
        self.links: dict[int, Place] = {}
        self.tests: dict[int, tuple[EntityID, Scope]] = {}  # names that hold a condition
        self.symbols = 0
        self.quiet = 0  # above 0 while a condition is looked at again
        self.closed = 0  # above 0 inside a closure

    def run(self) -> tuple[Failure, ...]:
        definition = _definition_of(self.program.state.values[self.entity])
        types, self.result = self.program.signatures.get(self.entity, (_NO_TYPES, None))
        scope, store = {}, {}

        for name in definition.params:
            scope[name] = self.symbol()
            store[scope[name]] = self.program.types.fact(types.get(name))

        self.value(definition.body, scope, None if () in store.values() else store, True)
        return tuple(self.failures)

    def symbol(self) -> int:
        self.symbols += 1
        return self.symbols

    def callee(self, entity: EntityID) -> Callee:
        found = self.interface.callee(entity)
        self.used["callee", entity] = found.key
        return found

    # -- claims

    def judge(self, clause: str, contract: EntityID, node: EntityID, parameter: str | None,
              constraint: Constraint | None, fact: Fact, types: Types, must_fix: str) -> None:
        result = facts.judge(fact, constraint, types)

        if result is SATISFIED or self.closed and result is not VIOLATED:
            return

        self.failures.append(Failure(
            clause, contract, (self.entity, node), result, must_fix, parameter, constraint,
            facts.failing(fact, constraint, types), facts.kinds(fact), note=_fact_text(fact)))

    def call(self, node: EntityID, target: EntityID, args: list[tuple[EntityID, Fact]]) -> Fact:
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
                    if constraint is not None:
                        self.judge("requires", target, at, name, constraint, fact, callee.types, "caller")

        result = callee.result if fits else ()
        past = callee.past
        return result if past is None or len(past.params or ()) != len(args) else facts.union(result, past.result)

    # -- names and places

    def read(self, symbol: int, store: Store) -> Fact:
        known = store[symbol]

        if symbol in self.links:
            origin, path = self.links[symbol]
            known = facts.meet(known, facts.follow(self.read(origin, store), path))

        return known

    def place(self, node: EntityID, scope: Scope) -> Place | None:
        """The place that an expression reads, if a test of it can teach something."""

        relation = self.node(node)

        if relation.kind == "arg":
            name = _decode(relation.payload)
            return (scope[name], ()) if isinstance(name, str) and name in scope else None

        if relation.kind == "len":
            found = self.place(relation.roles["tuple"], scope)
            return None if found is None else (found[0], (*found[1], "len"))

        if relation.kind == "item":
            at = self.node(relation.roles["index"])

            if at.kind != "lit" or type(at.payload) is not int or at.payload < 0:
                return None

            of = self.node(relation.roles["tuple"])

            if of.kind == "inspect" and at.payload < 2:
                found = self.place(of.roles["value"], scope)
                step = ("kind",) if at.payload == 0 else ()
            else:
                found, step = self.place(relation.roles["tuple"], scope), (at.payload,)

            return None if found is None else (found[0], (*found[1], *step))

        return None

    def teach(self, store: Store | None, place: Place | None, lesson: facts.Lesson) -> Store | None:
        """The store after what ``lesson`` keeps of a place, or None if nothing is left."""

        while store is not None and place is not None:
            symbol, path = place
            left = facts.teach(store[symbol], path, lesson)
            store = {**store, symbol: left} if left else None
            place = None

            if symbol in self.links:
                origin, before = self.links[symbol]
                place = origin, (*before, *path)

        return store

    # -- expressions

    def node(self, entity: EntityID) -> Any:
        return _node_at(self.program.state, self.entity, entity)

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
                symbol = self.symbol()
                place = self.place(roles["value"], scope)

                store = {**store, symbol: fact} if fact else None

                if place is not None:
                    store = self.teach(store, place, lambda old: old)
                    self.links[symbol] = place
                elif self.node(roles["value"]).kind in ("if", "eq", "lt"):
                    self.tests[symbol] = roles["value"], scope

                scope, node = {**scope, name: symbol}, roles["body"]
            elif kind == "seq":
                for item in roles["items"][:-1]:
                    if not self.value(item, scope, store):
                        store = None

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

        fact = self.operation(node, relation, scope, store)

        if tail and not self.quiet and not self.closed and self.result is not None:
            self.judge("guarantees", self.entity, node, None, self.result, fact, self.program.types, "function")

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
            return self.call(node, roles["target"], each(*roles["args"]))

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

        if kind == "len":
            return facts.follow(found["tuple"], ("len",))

        if kind == "item":
            return _item(found["tuple"], found["index"])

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

        if start is None or stop is None:
            return ()

        if any(bound.high is not None and bound.high < 0 for bound in (start, stop)):
            return ()  # the machine does not count from the end

        first = start.low if start.low is not None and start.low == start.high else None
        last = stop.low if stop.low is not None and stop.low == stop.high else None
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
        self.value(relation.roles["body"], scope, {symbol: ANY for symbol in scope.values()})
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

        known = {} if known is None else known
        question = node, truth, id(store)

        if question not in known:
            known[question] = store, self.learned(node, truth, scope, store, depth, known)

        return known[question][1]

    def learned(self, node: EntityID, truth: bool, scope: Scope, store: Store, depth: int,
                known: dict) -> Store | None:
        relation = self.node(node)
        kind, roles = relation.kind, relation.roles

        if kind == "if":
            ways = []

            for role, first in (("then", True), ("else", False)):
                way = self.learn(roles["cond"], first, scope, store, depth + 1, known)
                ways.append(self.learn(roles[role], truth, scope, way, depth + 1, known))

            ways = [way for way in ways if way is not None]

            if len(ways) < 2:
                return ways[0] if ways else None

            return {symbol: facts.union(ways[0][symbol], ways[1][symbol]) for symbol in store}

        if kind not in ("eq", "lt"):
            if not facts.meet(self.again(node, scope, store), facts.value(truth)):
                return None

            place = self.place(node, scope)
            store = self.teach(store, place, lambda old: facts.meet(old, facts.value(truth)))

            if place is not None and not place[1] and place[0] in self.tests:
                node, scope = self.tests[place[0]]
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

            store = self.teach(store, self.place(roles[role], scope), lesson)

        return store


_CODE = {  # the operands of the operations that evaluate all of them, in order
    **dict.fromkeys(("add", "sub", "mul", "lt", "eq", "concat"), ("left", "right")),
    "len": ("tuple",), "item": ("tuple", "index"), "slice": ("tuple", "start", "stop"), "inspect": ("value",),
    "record": ("kind", "fields"), "raise": ("kind", "detail"), "function": ("params", "body"),
    "apply": ("function", "args"), "applyv": ("function", "args"), "quote": ("holes",), "unquote": ("expr",),
    "activate": ("values",), "trial": ("args", "values"),
}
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
        return (Range(min(corners), max(corners)),)

    if a.low is not None and b.low is not None and a.low >= 0 and b.low >= 0:
        return (Range(a.low * b.low, None),)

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
_ANSWERS: OrderedDict[Any, list[tuple[dict, tuple[Failure, ...]]]] = OrderedDict()
_KEPT, _KEPT_EACH = 2000, 4


def _check(program: Program, interface: Any, entity: EntityID) -> tuple[Failure, ...]:
    """What fails in one function of ``program``, whose calls meet ``interface``."""

    try:
        return _answer(program, interface, entity)
    except RecursionError:
        body = _definition_of(program.state.values[entity]).body
        return (Failure("signature", entity, (entity, body), ConstraintResult.UNKNOWN, "function",
                        note="is nested too deeply to check"),)


def _answer(program: Program, interface: Any, entity: EntityID) -> tuple[Failure, ...]:
    state = program.state
    owned = state.owned_children(entity)
    code = (state.values[entity].version_id, tuple(state.values[node].version_id for node in owned),
            program.callee(entity).key)
    answers = _ANSWERS.setdefault(code, [])
    _ANSWERS.move_to_end(code)

    for used, failures in answers:
        if all((interface.callee(target).key if kind == "callee" else interface.cell(target)[1]) == key
               for (kind, target), key in used.items()):
            return failures

    walk = _Walk(program, interface, entity)
    failures = walk.run()
    answers.append((walk.used, failures))
    del answers[:-_KEPT_EACH]

    while len(_ANSWERS) > _KEPT:
        _ANSWERS.popitem(last=False)

    return failures


def check_state(state: State) -> tuple[Failure, ...]:
    """Every claim of a program that is not established."""

    program = program_of(state)

    if not program.signatures:
        return tuple(program.malformed)

    return (*program.malformed, *(
        failure for entity in sorted(state.values) if program.concerned(entity)
        for failure in _check(program, program, entity)
    ))


def check_running(old: State, new: State, running: Iterable[EntityID]) -> tuple[Failure, ...]:
    """What fails if ``running`` functions of ``old`` continue and call the code of ``new``."""

    before, after = program_of(old), program_of(new)

    if not before.signatures and not after.signatures:
        return ()

    interface = _During(before, after)
    return tuple(
        replace(failure, running=True) for entity in sorted(set(running))
        if before.concerned(entity, after)
        for failure in _check(before, interface, entity)
    )


def refused_argument(
    state: State,
    entity: EntityID,
    args: Iterable[Any],
    where: Where,
    evaluate: Callable[[Constraint, Any], ConstraintResult],
) -> Failure | None:
    """The first argument of a call that is not established to have its type."""

    callee = program_of(state).callee(entity)

    if not callee.typed:
        return None

    for name, constraint, arg in zip(callee.params, callee.needs, args):
        if constraint is None:
            continue

        failed, note = constraint, "a value that is nested too deeply to check"

        try:
            arg = canonicalize(arg)
            result = evaluate(constraint, arg)

            if result is SATISFIED:
                continue

            fact = facts.value(arg)
            failed, note = facts.failing(fact, constraint, callee.types), _fact_text(fact)
        except RecursionError:
            result = ConstraintResult.UNKNOWN

        return Failure(
            "requires", entity, where, result, "caller", name, constraint, failed, (kind_of(arg),), note=note)

    return None
