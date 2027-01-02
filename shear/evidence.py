"""What Python found about the values in a function, written down for ``shapes.sr`` (GH-406).

The search of ``contracts.py`` runs once more, without what it knows about relations between integers. Here each
shape that it finds gets a reason that ``shapes.sr`` can repeat. Nothing here is trusted: with a wrong reason
``shapes.sr`` only says no. A claim without a reason is left open.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product
from typing import Any, Iterator, Mapping

from . import contracts, facts
from .contracts import _Walk, program_of
from .identity import EntityID
from .lang import _decode, _definition_of
from .shapes import ANY, FAILED, FALSE, INT, TRUE, TUPLE, Described, Shape, Union, exact, of_kind
from .state import State

OPEN, STAYS, WHOLE = ("open",), ("stays",), ("whole",)
NOTHING = ("plain", (), ())  # about code that nothing arrives at
TRIES = 300  # of cases, for one claim
DEEPEST = 6  # cases inside each other
MANY = 40  # cases of one value
PARTS = "str", "bytes", "list"
SIZED = {*PARTS, "map", "cell", "constraint", "relation"}


class Unfound(Exception):
    """No reason was found for what the search says about some code."""


# -- the search


@dataclass
class Step:
    """One visit of a node."""

    node: Any
    store: Any
    scope: Mapping[str, int]
    steps: list["Step"] = field(default_factory=list)
    fact: facts.Fact = ()
    last: Any = None  # the node whose value it is, behind each ``let`` and sequence


class Search(_Walk):
    """The search without relations between integers, which writes down what it sees."""

    def __init__(self, program: Any, entity: EntityID) -> None:
        super().__init__(program, program, entity)
        self.steps = [Step(None, None, {})]

    def value(self, node: Any, scope: Any, store: Any, tail: bool = False) -> facts.Fact:
        if self.quiet or self.closed:
            return super().value(node, scope, store, tail)

        step = Step(node, store, scope)
        self.steps[-1].steps.append(step)
        self.steps.append(step)

        try:
            step.fact = super().value(node, scope, store, tail)
        finally:
            self.steps.pop()

        return step.fact

    def operation(self, node: Any, *more: Any) -> facts.Fact:
        if not self.quiet and not self.closed:
            self.steps[-1].last = node

        return super().operation(node, *more)

    def refuted(self, store: Any, relations: Any) -> bool:
        return False

    def compares(self, *question: Any) -> bool:
        return False

    def related(self, kind: str, truth: bool, roles: Any, scope: Any, store: Any) -> Any:
        return store

    # What a call promises about the names of its arguments.
    def promised(self, *call: Any) -> facts.Fact:
        found = super().promised(*call)
        self.guarantees.clear()
        return found

    def promised_by(self, node: Any, store: Any) -> Any:
        return store

    def term(self, *question: Any) -> None:
        return None

    def integers(self, node: Any, scope: Any, store: Any) -> Any:
        return store


# -- shapes, as shapes.sr sees them


def joined(*unions: Union) -> Union:
    return (ANY,) if any(ANY in one for one in unions) else tuple(dict.fromkeys(shape for one in unions for shape in one))


def kind_of(shape: Shape) -> str:
    return {"kind": shape[-1], "text": "str", "exact": shape[-1], "range": "int", "list": "tuple"}.get(shape[0], "")


def item(whole: Any, at: int) -> Union:
    return whole[2][at] if at < len(whole[2]) else whole[1]


def below(a: int | None, b: int | None) -> bool:
    """Whether a is certainly smaller, where None is no limit."""

    return a is not None and b is not None and a < b


class Shapes:
    def __init__(self, table: list[Union]) -> None:
        self.table = table
        self.known: dict[Any, bool] = {}

    def of(self, fact: facts.Fact, number: Any) -> Union:
        """A fact of the search as a union."""

        if fact == facts.ANY:
            return (ANY,)

        found: list[Shape] = []

        for one in fact:
            match one:
                case facts.Kind(kind):
                    found += of_kind(kind)
                case facts.Range(low, high):
                    found.append(("range", low, high))
                case facts.Exact():
                    found.append(exact(one.value))
                case facts.Name():
                    found.append(("name", number(one.entity)))
                case facts.Tuple():
                    found.append(("list", (one.top, self.of(one.rest, number), tuple(self.of(part, number) for part in one.items))))

        return tuple(found)

    def opened(self, union: Union, everything: bool = False) -> Union:
        """Without names, and if asked also with a shape for each kind."""

        found, todo = {}, [*reversed(union)]
        seen = set()

        while todo:
            one = todo.pop()

            if one[0] == "name" or everything and one == ANY:
                number = one[1] if one[0] == "name" else 0

                if number not in seen:
                    seen.add(number)
                    todo += reversed(self.table[number])
            else:
                found[one] = None

        return tuple(found)

    # Whether one is inside the other

    def inside(self, a: Union, b: Union) -> bool:
        if ANY in b or a == b:
            return True

        return all(self.one_inside(one, b) for one in a)

    def one_inside(self, one: Shape, b: Union) -> bool:
        question = one, b

        if question not in self.known:
            self.known[question] = False  # a type that is inside itself only by itself
            self.known[question] = self._one_inside(one, b)

        return self.known[question]

    def _one_inside(self, one: Shape, b: Union) -> bool:
        if any(self.has(big, one) for big in b):
            return True

        if one[0] == "name" or one == ANY:
            return self.inside(self.opened((one,), True), b)

        if one[0] == "range":
            return self.covered(one[1], one[2], [big for big in b if big[0] == "range"])

        if one[0] == "list" and one[1][2]:
            top, rest, (first, *more) = one[1]
            parts = self.opened(first)
            return parts != first[:1] and all(
                any(self.has(big, ("list", (top, rest, ((part,), *more)))) for big in b) for part in parts)

        return False

    @staticmethod
    def covered(low: int | None, high: int | None, ranges: list[Shape]) -> bool:
        while True:
            ends = [end for _, start, end in ranges if (start is None or low is not None and start <= low) and not below(end, low)]

            if not ends:
                return False

            if None in ends or high is not None and max(ends) >= high:
                return None in ends or high is not None

            low = max(ends) + 1

    def has(self, big: Shape, one: Shape) -> bool:
        if big == ANY or big == one:
            return True

        if big[0] == "name":
            return one[0] != "name" and self.one_inside(one, self.table[big[1]])

        if big[0] == "kind":
            return one[0] in ("kind", "exact", "text") and kind_of(one) == big[1]

        if big[0] == one[0] == "range":
            return (big[1] is None or one[1] is not None and one[1] >= big[1]) and (
                big[2] is None or one[2] is not None and one[2] <= big[2])

        if big[0] == one[0] == "list":
            (top, rest, items), (most, more, parts) = big[1], one[1]
            return (len(items) <= len(parts) and (top is None or most is not None and most <= top)
                    and all(self.inside(part, item(big[1], at)) for at, part in enumerate(parts))
                    and (most == len(parts) or self.inside(more, rest)))

        return False

    def meet(self, a: Shape, b: Shape, deeper: int = 20) -> bool:
        """Whether two values can be equal."""

        if ANY in (a, b) or deeper == 0:
            return True

        if "name" in (a[0], b[0]):
            return any(self.meet(x, y, deeper - 1) for x in self.opened((a,)) for y in self.opened((b,)))

        if a[0] == b[0] == "range":
            return not below(a[2], b[1]) and not below(b[2], a[1])

        if a[0] == b[0] == "list":
            if below(a[1][0], len(b[1][2])) or below(b[1][0], len(a[1][2])):
                return False

            return all(any(self.meet(x, y, deeper - 1) for x in item(a[1], at) for y in item(b[1], at))
                       for at in range(max(len(a[1][2]), len(b[1][2]))))

        return a == b or "kind" in (a[0], b[0]) and kind_of(a) == kind_of(b)

    def both_inside(self, a: Union, b: Union, out: Union) -> bool:
        """Whether the values that two unions share are in a third one."""

        def shared(one: Shape, other: Shape) -> bool:
            if not self.meet(one, other) or self.one_inside(other, out):
                return True

            if one[0] != "range" or other[0] != "range":
                return False

            low = max((low for low in (one[1], other[1]) if low is not None), default=None)
            high = min((high for high in (one[2], other[2]) if high is not None), default=None)
            return self.covered(low, high, [big for big in self.opened(out) if big[0] == "range"])

        return all(self.one_inside(one, out) or all(shared(one, other) for other in b) for one in a)

    def single(self, union: Union) -> bool:
        if len(union) != 1 or union[0] == ANY:
            return False

        kind, *more = union[0]

        if kind == "list":
            top, _, items = more[0]
            return top == len(items) and all(map(self.single, items))

        return kind in ("text", "exact") or kind == "range" and more[0] is not None and more[0] == more[1]

    # What an operation gives

    def result(self, kind: str, parts: list[Union], to_end: bool = False) -> Union:
        if () in parts:
            return ()

        if kind == "tuple":
            return (("list", (len(parts), (), tuple(parts))),)

        if kind == "slice":
            return self.slice(*parts, to_end)

        pairs = product(self.opened(parts[0], kind == "inspect"), self.opened(parts[-1]) if len(parts) > 1 else (ANY,))

        if kind == "eq":
            if parts[0] == parts[1] and self.single(parts[0]):
                return (TRUE,)

            return (TRUE, FALSE) if any(self.meet(a, b) for a, b in pairs) else (FALSE,)

        return joined(*(getattr(self, kind)(a, b) for a, b in pairs))

    @staticmethod
    def numbers(kind: str, a: Shape, b: Shape) -> Union:
        ranges = [facts.Range(*(one[1:] if one[0] == "range" else (None, None))) for one in (a, b) if one[0] == "range" or one == ANY]

        if len(ranges) < 2:
            return ()

        return tuple(("range", one.low, one.high) if isinstance(one, facts.Range) else exact(one.value)
                     for one in contracts._arithmetic(kind, *ranges))

    def add(self, a: Shape, b: Shape) -> Union:
        return self.numbers("add", a, b)

    def sub(self, a: Shape, b: Shape) -> Union:
        return self.numbers("sub", a, b)

    def mul(self, a: Shape, b: Shape) -> Union:
        return self.numbers("mul", a, b)

    def lt(self, a: Shape, b: Shape) -> Union:
        return self.numbers("lt", a, b)

    @staticmethod
    def len(a: Shape, _: Shape) -> Union:
        if a[0] == "list":
            return (("range", len(a[1][2]), a[1][0]),)

        if a[0] == "text":
            return (("range", len(a[1]), len(a[1])),)

        return (("range", 0, None),) if a == ANY or kind_of(a) in SIZED else ()

    @staticmethod
    def item(a: Shape, b: Shape) -> Union:
        if a[0] != "list":
            return of_kind("str") if kind_of(a) == "str" else (ANY,) if a == ANY or kind_of(a) in SIZED else ()

        if b[0] != "range" and b != ANY:
            return ()

        low, high = b[1:] if b[0] == "range" else (None, None)
        top, rest, items = a[1]
        found = [part for at, part in enumerate(items) if not below(at, low) and not below(high, at)]
        last = max(len(items), low or 0)
        return joined(*found, () if below(high, len(items)) or top is not None and top <= last else rest)

    @staticmethod
    def concat(a: Shape, b: Shape) -> Union:
        if not {a[0], b[0]} <= {"list", "any"}:
            return ()

        (top, rest, items), (most, more, parts) = (one[1] if one[0] == "list" else TUPLE[1] for one in (a, b))
        whole = None if top is None or most is None else top + most

        if top == len(items):
            return (("list", (whole, more, (*items, *parts))),)

        return (("list", (whole, joined(rest, more, *parts), items)),)

    @staticmethod
    def inspect(a: Shape, _: Shape) -> Union:
        return (("list", (2, (), ((("text", kind_of(a)),), (a,)))),)

    def slice(self, whole: Union, start: Union, stop: Union, to_end: bool) -> Union:
        first, last = (one[0][1] if self.single(one) and one[0][0] == "range" and one[0][1] >= 0 else None for one in (start, stop))
        found = []

        if any(len(one) == 1 and one[0][0] == "range" and below(one[0][2], 0) for one in (start, stop)):
            return ()

        for one in self.opened(whole, True):
            if one[0] != "list":
                found.append(of_kind(kind_of(one)) if kind_of(one) in PARTS else (TUPLE,) if kind_of(one) in SIZED else ())
                continue

            top, rest, items = one[1]

            if first is not None and to_end:
                if not below(top, first):
                    found.append((("list", (None if top is None else top - first, rest, items[first:])),))
            elif first is not None and last is not None and last - first <= facts.PARTS:
                if first <= last and not below(top, last):
                    found.append((("list", (last - first, (), tuple(item(one[1], at) for at in range(first, last)))),))
            else:
                found.append((("list", (top, joined(rest, *items), ())),))

        return joined(*found)


# -- reasons

# The shape of each name, and the code that gave it its value.
Env = dict[Any, tuple[Union, Any]]


def is_number(node: Any) -> bool:
    """Whether code is one known value. A cell can be read twice with different results."""

    return node[0] == "gives" and not node[2] and len(node[1]) == 1 and (
        node[1][0][0] in ("text", "exact") or node[1][0][0] == "range" and None is not node[1][0][1] == node[1][0][2])


def is_place(node: Any) -> bool:
    """Whether code only reads a name, or a part or the length of it."""

    while node[0] == "op" and (node[1] == "len" or node[1] == "item" and is_number(node[2][1])):
        node = node[2][0]

    return node[0] == "arg"


def is_worked_out(node: Any) -> bool:
    """Whether it can teach something to work out the code of a name again."""

    return node[0] == "if" or node[0] == "op" and node[1] in ("eq", "lt", "tuple") or is_place(node)


def origin(node: Any, env: Env) -> Any:
    while node[0] == "arg" and node[1] in env and (meaning := env[node[1]][1]) is not None and is_place(meaning):
        node = meaning

    return node


def is_length(stop: Any, whole: Any, env: Env) -> bool:
    stop = origin(stop, env)
    return stop[:2] == ("op", "len") and is_place(of := origin(stop[2][0], env)) and of == origin(whole, env)


def shape_of(seen: Any) -> Union:
    return shape_of(seen[1]) if seen[0] == "end" else seen[1]


def is_catch(node: Any) -> bool:
    return node[3] == ("gives", FAILED, ()) and node[2][:2] == ("op", "tuple") and node[1] == ("gives", (FALSE, TRUE), ())


def numbers_in(node: Any) -> frozenset[int]:
    """The integers that a condition names."""

    found, todo = set(), [node]

    while todo:
        one = todo.pop()

        if isinstance(one, tuple):
            if one[:1] == ("range",) and len(one) == 3 and one[1] is not None:
                found.add(one[1])

            todo += one

    return frozenset(found)


class Writer:
    """Writes down the evidence for one function."""

    def __init__(self, described: Described, entity: EntityID) -> None:
        self.described, self.entity = described, entity
        self.ground, self.node = described.question(entity)
        self.shapes = Shapes(self.ground[0])
        self.search = Search(program_of(described.state), entity)
        self.tries = 0
        self.left_open: list[tuple[Any, ...]] = []  # the claims without a reason

    def fact(self, fact: facts.Fact) -> Union:
        return self.shapes.of(fact, self.described.types.number)

    def better(self, computed: Union, fact: facts.Fact) -> Union:
        """What the search found, if it follows."""

        found = self.fact(fact)
        return found if self.shapes.inside(computed, found) else computed

    def write(self) -> Any:
        """The argument ``way`` of ``holds``."""

        _, names, needs, _, requires, _ = self.ground[2]
        # The conditions that the search cannot prove, by the node of the claim.
        self.unproven = {(one.clause, one.where[1]) for one in self.search.run() if one.condition is not None}
        self.unproven |= {("requires", node) for node in self.search.checks}
        first = self.search.steps[0].steps[0]
        env: Env = {name: (shape, None) for name, shape in zip(names, needs)}

        if () in needs:
            return "goes", NOTHING, ()

        if requires is None:
            return "goes", self.code(self.node, first, env, True), ()

        return self.way(requires, True, self.node, first, env, True)

    # The code of the function. Each ``Step`` has those of its parts in order.

    def code(self, node: Any, step: Step, env: Env, tail: bool) -> Any:
        return self.body(node, step, iter(step.steps), env, tail)

    def body(self, node: Any, step: Step, steps: Iterator[Step], env: Env, tail: bool) -> Any:
        kind = node[0]

        if kind == "let":
            _, name, value, body = node

            first = self.code(value, next(steps), env, False)

            if not shape_of(first):
                return "plain", (), (first, NOTHING)

            more = self.body(body, step, steps, {**env, name: (shape_of(first), value)}, tail)
            return "plain", shape_of(more), (first, more)

        if kind == "seq":
            parts = []

            for at, one in enumerate(node[1]):
                last = at + 1 == len(node[1])
                parts.append(self.body(one, step, steps, env, tail) if last else self.code(one, next(steps), env, False))

                if not shape_of(parts[-1]):
                    return "plain", (), (*parts, *(NOTHING,) * (len(node[1]) - len(parts)))

            return "plain", shape_of(parts[-1]), tuple(parts)

        if kind == "if":
            return self.branch(node, step, steps, env, tail)

        seen = self.call(node, step, steps, env) if kind == "call" else self.operation(node, step, steps, env)
        return self.end(node, seen, env, step) if tail else seen

    def branch(self, node: Any, step: Step, steps: Iterator[Step], env: Env, tail: bool) -> Any:
        if is_catch(node):  # the search has one step for it
            asked = "plain", node[1][1], ()
            parts = ("plain", (("text", "ok"),), ()), self.code(node[2][2][1], next(steps), env, False)
            value = "plain", self.shapes.result("tuple", [*map(shape_of, parts)]), parts
            ways = [(node[2], value), (node[3], ("plain", FAILED, ()))]
            ways = [("goes", self.end(way, seen, env, step) if tail else seen, ()) for way, seen in ways]
        else:
            asked, ways = self.code(node[1], next(steps), env, False), []

            for answer in (True, False):
                taken = next(steps) if shape_of(asked) else None
                can = self.can_be(answer, shape_of(asked))
                ways.append(self.way(node[1], answer, node[2 if answer else 3], taken, env, tail) if can else ("goes", NOTHING, ()))

        computed = joined(*(shape_of(way[1]) for way in ways if way[0] == "goes"))
        return "branch", self.better(computed, step.fact), asked, *ways

    def can_be(self, answer: bool, union: Union) -> bool:
        return any(self.shapes.meet(TRUE if answer else FALSE, one) for one in union)

    def way(self, condition: Any, answer: bool, node: Any, step: Step, env: Env, tail: bool) -> Any:
        """One way through an ``if``, with the smaller shapes that its condition teaches."""

        if step.store is None:
            return "never", self.never(condition, not answer, env)

        learned, left = [], {}

        for name, (shape, meaning) in env.items():
            if meaning is None or not is_place(meaning):  # others are read from these
                new = self.fact(self.search.read(step.scope[name], step.store))

                if not self.shapes.inside(shape, new):
                    left[name] = new

        found = True

        while left and found:  # one may be needed for another
            found = False

            for name, new in [*left.items()]:
                self.tries = TRIES
                proof = self.split(condition, not answer, name, new, env[name][0], env, None, DEEPEST)

                if proof is not None:
                    learned.append((name, new, proof))
                    env = {**env, name: (new, env[name][1])}
                    del left[name]
                    found = True

        for name, new in left.items():  # or at least which of its shapes it cannot have
            old = self.shapes.opened(env[name][0], True)
            some = tuple(one for one in old if any(self.shapes.meet(one, other) for other in self.shapes.opened(new, True)))
            self.tries = TRIES

            if len(some) < len(old):
                proof = self.split(condition, not answer, name, some, env[name][0], env, None, DEEPEST)

                if proof is not None:
                    learned.append((name, some, proof))
                    env = {**env, name: (some, env[name][1])}

        return "goes", self.code(node, step, env, tail), tuple(learned)

    def parts(self, nodes: Any, steps: Iterator[Step], env: Env) -> tuple[Any, ...]:
        parts = []

        for node in nodes:
            parts.append(self.code(node, next(steps), env, False))

            if not shape_of(parts[-1]):
                break

        return *parts, *(NOTHING,) * (len(nodes) - len(parts))

    def operation(self, node: Any, step: Step, steps: Iterator[Step], env: Env) -> Any:
        kind = node[0]

        if kind == "arg":
            shape, meaning = env[node[1]]
            found = self.fact(step.fact)

            if meaning is None or self.shapes.inside(shape, found):
                return "plain", self.better(shape, step.fact), ()

            inner = self.again(meaning, env, env, True)
            return ("plain", found, (inner,)) if self.shapes.inside(shape_of(inner), found) else ("plain", shape, ())

        parts = self.parts((node[2],) if kind == "kept" else node[-1], steps, env)
        computed = self.computed(node, parts, env)

        if kind == "kept":  # either the shape or the value
            found = self.fact(step.fact)
            return "plain", found if self.shapes.both_inside(computed, node[1], found) else computed, parts

        return "plain", self.better(computed, step.fact), parts

    def computed(self, node: Any, parts: tuple[Any, ...], env: Env) -> Union:
        shapes = [*map(shape_of, parts)]

        if () in shapes or node[0] == "fails":
            return ()

        if node[0] == "gives":
            return node[1]

        if node[0] == "kept":
            return shapes[0]

        return self.shapes.result(node[1], shapes, node[1] == "slice" and is_length(node[2][2], node[2][0], env))

    def call(self, node: Any, step: Step, steps: Iterator[Step], env: Env) -> Any:
        _, target, nodes = node
        args = self.parts(nodes, steps, env)
        shapes = [*map(shape_of, args)]
        open_ = (True,) * len(args)

        if () in shapes:
            return "calls", (), open_, OPEN, OPEN, args

        contract = next((one for one in self.ground[1] if one[0] == target), None)

        if contract is None:
            return "calls", (ANY,), open_, OPEN, OPEN, args

        _, names, needs, result, requires, guarantees = contract

        if len(names) != len(nodes):
            raise Unfound("a call with the wrong number of arguments")

        open_ = tuple(not self.shapes.inside(shape, needed) for shape, needed in zip(shapes, needs))
        self.left_open += (("argument", step.last, target, at) for at, one in enumerate(open_) if one)
        inner: Env = {name: (shape, code) for name, shape, code in zip(names, shapes, nodes)}
        # While an argument is open, the claim about it comes first.
        kept = OPEN if any(open_) else self.reason(requires, inner, env, ("requires", step.last, target), step)
        found, promise = self.fact(step.fact), OPEN

        if not self.shapes.inside(result, found):
            self.tries = TRIES
            promise = None if guarantees is None else self.split(
                guarantees, False, "result", found, result, {**inner, "result": (result, None)}, env, DEEPEST)

            if promise is None:
                found, promise = result, OPEN

        return "calls", found, open_, kept, promise, args

    def end(self, node: Any, seen: Any, env: Env, step: Step) -> Any:
        """A result of the function."""

        out = shape_of(seen)
        open_ = not self.shapes.inside(out, self.ground[2][3])
        self.left_open += [("result", step.last)] * open_
        inner = {**env, "result": (out, node)}
        # If the function has a name ``result`` of its own, it means another value in the condition.
        outer = env if "result" in env else None
        return "end", seen, open_, self.reason(self.ground[2][5], inner, outer, ("guarantees", step.last), step) if out else OPEN

    def reason(self, condition: Any, names: Env, outer: Env | None, claim: tuple[Any, ...], step: Step) -> Any:
        """Why a condition holds."""

        if condition is None:
            return OPEN

        self.tries = TRIES
        known = (claim[0], step.last) not in self.unproven
        proof = self.holds(condition, names, outer, 3) if known else None
        self.left_open += () if proof is not None else (claim,)
        return proof or OPEN

    # Conditions

    def again(self, node: Any, names: Env, outer: Env, unfold: bool) -> Any:
        """Some code worked out again. With ``unfold`` also the code that gave a name its value."""

        kind = node[0]

        if kind == "arg":
            shape, meaning = names[node[1]]

            if unfold and meaning is not None and is_worked_out(meaning):
                inner = self.again(meaning, outer, outer, unfold)

                if is_place(meaning) or not self.shapes.inside(shape, shape_of(inner)):
                    return "plain", shape_of(inner), (inner,)

            return "plain", shape, ()

        if kind == "if":
            asked = self.again(node[1], names, outer, unfold)
            ways = [("goes", self.again(one, names, outer, unfold) if self.can_be(answer, shape_of(asked)) else NOTHING, ())
                    for answer, one in ((True, node[2]), (False, node[3]))]
            return "branch", joined(*(shape_of(seen) for _, seen, _ in ways)), asked, *ways

        if kind not in ("op", "gives", "kept", "fails", "call"):
            raise Unfound(f"{kind} in a condition")

        parts = []

        for one in (node[2],) if kind == "kept" else node[-1]:
            parts.append(self.again(one, names, outer, unfold) if () not in map(shape_of, parts) else NOTHING)

        parts = tuple(parts)

        if kind == "call":
            contract = next((one for one in self.ground[1] if one[0] == node[1]), None)
            result = () if () in map(shape_of, parts) else (ANY,) if contract is None else contract[3]
            return "calls", result, (True,) * len(parts), OPEN, OPEN, parts

        return "plain", self.computed(node, parts, names if names is outer else {}), parts

    def shown(self, condition: Any, answer: bool, names: Env, outer: Env | None, total: bool = False) -> Any | None:
        """The reason that a condition has no other answer, by working it out again."""

        self.tries -= 1
        outer = names if outer is None else outer

        for unfold in (False, True):
            seen = self.again(condition, names, outer, unfold)

            if self.shapes.inside(shape_of(seen), (TRUE if answer else FALSE,)) and (not total or self.total(condition, seen)):
                return "shown", seen

        return None

    def total(self, node: Any, seen: Any) -> bool:
        """Whether a condition certainly has a value."""

        if node[0] in ("arg", "gives"):
            return node[0] == "arg" or not node[2]

        if node[0] == "if":
            return (self.total(node[1], seen[2]) and self.shapes.inside(shape_of(seen[2]), (TRUE, FALSE))
                    and all(self.total(one, way[1]) for one, way, answer in zip(node[2:], seen[3:], (True, False))
                            if self.can_be(answer, shape_of(seen[2]))))

        if node[0] != "op" or not all(map(self.total, node[2], seen[2])):
            return False

        kind, parts = node[1], [*map(shape_of, seen[2])]

        if kind in ("tuple", "eq", "inspect"):
            return True

        if kind == "item":
            at = parts[1]
            whole = self.shapes.opened(parts[0]) if len(parts[0]) == 1 else ()
            return (self.shapes.single(at) and at[0][0] == "range" and len(whole) == 1 and whole[0][0] == "list"
                    and 0 <= at[0][1] < len(whole[0][1][2]))

        wanted = {"len": (*map(tuple, (("kind", one) for one in (*PARTS, "map"))), TUPLE), "concat": (TUPLE,), "slice": ()}
        return all(self.shapes.inside(one, wanted.get(kind, (INT,))) for one in parts)

    def never(self, condition: Any, answer: bool, env: Env) -> Any:
        """Why a condition has only this answer, also if the search knows it from several names."""

        self.tries = TRIES

        if (proof := self.shown(condition, answer, env, None)) is not None:
            return proof

        for name, (shape, meaning) in env.items():
            if meaning is None or not is_place(meaning):
                if (proof := self.split(condition, answer, name, (), shape, env, None, DEEPEST)) is not None:
                    return proof

        raise Unfound("a condition that never has an answer")

    def split(self, condition: Any, answer: bool, name: Any, new: Union, old: Union, names: Env, outer: Env | None,
              deeper: int) -> Any | None:
        """Why a condition has only this answer, or else the value of ``name`` is in ``new``."""

        if self.tries < 0:
            return None

        if self.shapes.inside(old, new):
            return STAYS

        if (proof := self.shown(condition, answer, names, outer)) is not None:
            return proof

        if not deeper:
            return None

        def proven(pieces: list[Union], split: Any) -> Any | None:
            proofs = []

            for one in pieces:
                more = self.split(condition, answer, name, new, one, {**names, name: (one, None)}, outer, deeper - 1)

                if more is None:
                    return None

                proofs.append(more)

            return "cases", name, False, split, tuple(pieces), tuple(proofs)

        shapes = self.shapes.opened(old, True)

        if len(shapes) > 1 or shapes != old:
            stay = tuple(one for one in shapes if self.shapes.one_inside(one, new))
            go = tuple(one for one in shapes if one not in stay)
            inner = {**names, name: (go, None)}
            proof = self.shown(condition, answer, inner, outer) if len(go) > 1 else None

            if proof is not None:
                return "cases", name, False, WHOLE, (stay, go), (STAYS, proof)

            return proven([*((stay,) if stay else ()), *((one,) for one in go)], WHOLE)

        return next((proof for split, pieces in self.pieces(shapes[0], new, numbers_in(condition))
                     if (proof := proven(pieces, split)) is not None), None)

    def pieces(self, one: Shape, new: Union, numbers: frozenset[int]) -> Iterator[tuple[Any, list[Union]]]:
        """Ways to split a shape into smaller ones that are in ``new`` or not, or at the numbers of a condition."""

        others = [big for big in self.shapes.opened(new) if big[0] == one[0]]

        if one[0] == "range":
            _, low, high = one
            edges = {cut for _, start, end in others for cut in (start, None if end is None else end + 1) if cut is not None}

            few = None not in (low, high) and high - low < MANY
            singles = {*range(low + 1, high + 1)} if few else set()

            for some in (edges, {cut + more for cut in numbers for more in (0, 1)}, singles):
                cuts = sorted(cut for cut in some if (low is None or low < cut) and (high is None or cut <= high))

                if not cuts:
                    continue

                ranges = tuple(("range", start, end) for start, end in zip((low, *cuts), (*(cut - 1 for cut in cuts), high)))
                yield ("shapes", (), ranges), [(part,) for part in ranges]

        elif one[0] == "list":
            top, rest, items = one[1]
            others = [big[1] for big in others if self.shapes.meet(one, big)]
            edges = {cut for most, _, parts in others for cut in (len(parts) - 1, most) if cut is not None}

            for some in (edges, {cut + more for cut in numbers for more in (-1, 0)}):
                cuts = sorted(cut for cut in some if len(items) <= cut < facts.PARTS and (top is None or cut < top))

                if not cuts:
                    continue

                starts = len(items), *(cut + 1 for cut in cuts)
                lists = [(("list", (end, rest if end is None or end > start else (), (*items, *(rest,) * (start - len(items))))),)
                         for start, end in zip(starts, (*cuts, top))]
                yield ("lengths", (), tuple(cuts)), lists

            wants = [joined(*(item(big, at) for big in others)) for at in range(len(items))]

            # A part that fits already says least about what does not.
            for at in sorted(range(len(items)), key=lambda at: self.shapes.inside(items[at], wants[at])):
                parts, wanted = self.shapes.opened(items[at], True), wants[at]

                def whole(union: Union) -> Union:
                    return (("list", (top, rest, (*items[:at], union, *items[at + 1:]))),)

                if len(parts) > 1:
                    stay = tuple(one for one in parts if self.shapes.one_inside(one, wanted))
                    go = tuple(one for one in parts if one not in stay)

                    if stay and go:
                        yield ("shapes", (at,), parts), [whole(stay), whole(go)]
                    elif len(parts) <= MANY:
                        yield ("shapes", (at,), parts), [whole((one,)) for one in parts]
                elif parts:
                    for (kind, path, *how), unions in self.pieces(parts[0], wanted, numbers):
                        yield (kind, (at, *path), *how), [whole(union) for union in unions]

    def holds(self, condition: Any, names: Env, outer: Env | None, deeper: int) -> Any | None:
        """Why a condition is true."""

        if self.tries < 0:
            return None

        if (proof := self.shown(condition, True, names, outer, True)) is not None or not deeper:
            return proof

        for name, far in self.used(condition, names, outer):
            env = outer if far else names
            shapes = self.shapes.opened(env[name][0], True)

            if len(shapes) > MANY or not shapes:
                continue

            if len(shapes) > 1:
                ways = [(WHOLE, [(one,) for one in shapes])]
            else:
                ways = [*self.pieces(shapes[0], (), numbers_in(condition) | {0})]

            for split, cases in ways:
                proofs = []

                for one in cases:
                    case = {**env, name: (one, None)}
                    proof = self.holds(condition, names if far else case, case if far else outer, deeper - 1)

                    if proof is None:
                        break

                    proofs.append(proof)
                else:
                    return "cases", name, far, split, tuple(cases), tuple(proofs)

        return None

    def used(self, condition: Any, names: Env, outer: Env | None) -> Iterator[tuple[Any, bool]]:
        """The names that a condition depends on, which are not read from others."""

        todo, seen = [(condition, False)], set()

        while todo:
            node, far = todo.pop()

            if node[0] == "arg" and (node[1], far) not in seen:
                seen.add((node[1], far))
                _, meaning = (outer if far else names)[node[1]]

                if meaning is None or not is_place(meaning):
                    yield node[1], far

                if meaning is not None and is_worked_out(meaning):
                    todo.append((meaning, outer is not None))
            elif node[0] in ("op", "gives", "fails", "call"):
                todo += ((one, far) for one in node[-1])
            elif node[0] in ("if", "kept"):
                todo += ((one, far) for one in node[1:] if one[0] in ("arg", "op", "if", "gives", "call", "kept", "fails"))
