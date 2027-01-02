"""Evidence about a function against real values (GH-406).

``Trial`` runs a function that ``shapes.py`` described with random values, and looks whether each value has the shape that the
evidence says. It knows nothing about how ``shapes.sr`` reasons. ``forged`` changes evidence, mostly into something false.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from shear.evidence import OPEN, shape_of

TEXTS = ("a", "ok", "failed", "leaf", "pair", "")


@dataclass(frozen=True)
class Other:
    """A value of a kind that has no finer shape."""

    kind: str
    content: Any = None


class Stopped(Exception):
    """The function gives no value."""


class Wrong(AssertionError):
    """A value without the shape that it should have."""


def kind_of(value: Any) -> str:
    if isinstance(value, Other):
        return value.kind

    return "none" if value is None else {bool: "bool", int: "int", str: "str", tuple: "tuple"}[type(value)]


def same(a: Any, b: Any) -> bool:
    if type(a) is tuple and type(b) is tuple:
        return len(a) == len(b) and all(map(same, a, b))

    return type(a) is type(b) and a == b


def is_int(value: Any) -> bool:
    return type(value) is int


class Trial:
    """Runs of one function."""

    def __init__(self, rng: random.Random, ground: Any, node: Any, way: Any) -> None:
        self.rng, self.node, self.way = rng, node, way
        self.types, contracts, self.mine = ground
        self.contracts = {one[0]: one for one in contracts}
        self.texts = (*TEXTS, *{shape[1] for shape in self.shapes() if shape[0] == "text"})
        self.numbers = sorted({0, 1, 2, *(
            one + more for shape in self.shapes() if shape[0] == "range" for one in shape[1:] if one is not None for more in (-1, 0, 1))})

    def shapes(self) -> Iterator[Any]:
        """Every shape in the types, the code and the evidence."""

        todo, seen = [self.types, self.node, self.way, self.mine], set()

        while todo:
            one = todo.pop()

            if not isinstance(one, tuple) or id(one) in seen:
                continue

            seen.add(id(one))
            todo += one

            if len(one) == (3 if one and one[0] == "range" else 2) and one[0] in ("range", "text"):
                yield one

    # -- shapes

    def has(self, union: Any, value: Any) -> bool:
        return any(self.one_has(shape, value) for shape in union)

    def one_has(self, shape: Any, value: Any) -> bool:
        kind, *more = shape

        match kind:
            case "any":
                return True
            case "name":
                return self.has(self.types[more[0]], value)
            case "kind":
                return kind_of(value) == more[0]
            case "text":
                return type(value) is str and value == more[0]
            case "exact":
                return same(value, self.exact(*more))
            case "range":
                low, high = more
                return is_int(value) and (low is None or low <= value) and (high is None or value <= high)
            case "list":
                top, rest, items = more[0]
                return type(value) is tuple and len(items) <= len(value) and (top is None or len(value) <= top) and all(
                    self.has(items[at] if at < len(items) else rest, one) for at, one in enumerate(value))

        raise ValueError(shape)

    @staticmethod
    def exact(content: Any, kind: str) -> Any:
        return content if kind in ("none", "bool") else Other(kind, content)

    def draw(self, union: Any, deep: int = 4) -> Any:
        """A random value of one of the shapes."""

        rng = self.rng

        for _ in range(8):
            if not union:
                break

            kind, *more = rng.choice(union)

            match kind:
                case "any":
                    return self.draw(self.types[0] if deep > 0 else (("range", 0, 3), ("exact", None, "none")), deep - 1)
                case "name":
                    if deep > -12:
                        return self.draw(self.types[more[0]], deep - 1)
                case "kind":
                    return rng.choice(self.texts) if more[0] == "str" else Other(more[0], rng.randrange(2))
                case "text":
                    return more[0]
                case "exact":
                    return self.exact(*more)
                case "range":
                    low, high = more
                    fit = [one for one in (*self.numbers, low, high) if self.one_has(("range", low, high), one)]

                    if fit:
                        return rng.choice(fit)
                case "list":
                    top, rest, items = more[0]
                    longer = 0 if not rest or deep < 0 else rng.choice((0, 0, 1, 2, 3))
                    count = len(items) + longer if top is None else min(top, len(items) + longer)
                    return tuple(self.draw(items[at] if at < len(items) else rest, deep - 1) for at in range(count))

        raise Stopped

    # -- code

    def run(self) -> bool:
        """Call the function once. Whether its requirements let the values in."""

        _, names, needs, _, requires, _ = self.mine

        try:
            env = {name: self.draw(needed) for name, needed in zip(names, needs)}

            if requires is not None and self.condition(requires, env) is not True:
                return False
        except Stopped:
            return False

        self.ended = self.mine[3] == (("any",),) and self.mine[5] is None  # nothing is said about the result

        try:
            self.follow(self.way, self.node, env)
            self.expect(self.ended, "nothing was found about the result")
        except Stopped:
            pass

        return True

    def condition(self, node: Any, env: Any) -> Any:
        """The value of a condition of a contract."""

        return self.value(node, None, env)

    def expect(self, ok: bool, *why: Any) -> None:
        if not ok:
            raise Wrong(*why)

    def follow(self, way: Any, node: Any, env: Any) -> Any:
        if way is None:
            return self.value(node, None, env)

        self.expect(way[0] == "goes", "a way that is never taken", node)

        for name, shape, _ in way[2]:
            self.expect(self.has(shape, env[name]), name, env[name], shape)

        return self.value(node, way[1], env)

    def value(self, node: Any, seen: Any, env: Any) -> Any:
        """The value of some code. Each part is compared with what was found about it, if something was."""

        if seen is not None and seen[0] == "end":
            _, inner, open_, guarantees = seen
            found = self.value(node, inner, env)
            self.ended = True
            self.expect(open_ or self.has(self.mine[3], found), "the result", found)

            if guarantees != OPEN and self.mine[5] is not None:
                self.holds(self.mine[5], {**env, "result": found})

            return found

        found = self.worked_out(node, seen, env)
        self.expect(seen is None or self.has(shape_of(seen), found), node, found, seen and shape_of(seen))
        return found

    def holds(self, condition: Any, env: Any) -> None:
        try:
            answer = self.condition(condition, env)
        except Stopped:
            answer = None

        self.expect(answer is True, "a condition", condition, env)

    def worked_out(self, node: Any, seen: Any, env: Any) -> Any:
        kind, *more = node

        def each(nodes: Any, found: Any) -> list[Any]:
            return [self.value(one, None if seen is None else found[at], env) for at, one in enumerate(nodes)]

        match kind:
            case "arg":
                return env[more[0]]
            case "let":
                name, value, body = more
                first, last = (None, None) if seen is None else seen[2]
                return self.value(body, last, {**env, name: self.value(value, first, env)})
            case "seq":
                return each(more[0], seen and seen[2])[-1]
            case "if":
                asked = self.value(more[0], seen and seen[2], env)

                if type(asked) is not bool:
                    raise Stopped

                return self.follow(seen and seen[3 if asked else 4], more[1 if asked else 2], env)
            case "call":
                return self.call(more[0], each(more[1], seen and seen[5]), seen, env)
            case "op":
                return self.operation(more[0], each(more[1], seen and seen[2]))
            case "gives":
                each(more[1], seen and seen[2])
                return self.draw(more[0])
            case "kept":
                found, = each(more[1:], seen and seen[2])

                if not self.has(more[0], found):
                    raise Stopped

                return found
            case "fails":
                each(more[0], seen and seen[2])
                raise Stopped

        raise ValueError(node)

    def call(self, target: Any, args: list[Any], seen: Any, env: Any) -> Any:
        contract = self.contracts.get(target)

        if contract is None:
            return self.draw((("any",),))

        _, names, needs, result, requires, guarantees = contract
        fits = [*map(self.has, needs, args)]
        inner = dict(zip(names, args))

        if seen is not None:
            self.expect(all(open_ or fit for open_, fit in zip(seen[2], fits)), "an argument of", target, args)

            if seen[3] != OPEN and requires is not None:
                self.holds(requires, inner)

        if not all(fits) or requires is not None and self.condition(requires, inner) is not True:
            raise Stopped

        for _ in range(6):
            found = self.draw(result)

            if guarantees is None or self.condition(guarantees, {**inner, "result": found}) is True:
                return found

        raise Stopped

    def operation(self, kind: str, parts: list[Any]) -> Any:
        if kind == "tuple":
            return tuple(parts)

        if kind == "inspect":
            return kind_of(parts[0]), parts[0]

        if kind == "eq":
            return same(*parts)

        if kind in ("add", "sub", "mul", "lt") and all(map(is_int, parts)):
            a, b = parts
            return {"add": a + b, "sub": a - b, "mul": a * b, "lt": a < b}[kind]

        if kind == "len" and type(parts[0]) in (tuple, str):
            return len(parts[0])

        if kind == "len" and isinstance(parts[0], Other) and parts[0].kind in ("bytes", "list", "map"):
            return self.rng.randrange(4)

        if kind == "concat" and type(parts[0]) is type(parts[1]) is tuple:
            return parts[0] + parts[1]

        if kind in ("item", "slice") and type(parts[0]) in (tuple, str) and all(map(is_int, parts[1:])):
            whole, start, *stop = parts

            if kind == "item" and 0 <= start < len(whole):
                return whole[start]

            if stop and 0 <= start <= stop[0] <= len(whole):
                return whole[start:stop[0]]

        raise Stopped


def places(way: Any) -> Iterator[tuple[tuple[int, ...], Any]]:
    """Each part of evidence with the way to it."""

    todo = [((), way)]

    while todo:
        path, one = todo.pop()
        yield path, one

        if isinstance(one, tuple):
            todo += (((*path, at), part) for at, part in enumerate(one))


def put(whole: Any, path: tuple[int, ...], part: Any) -> Any:
    if not path:
        return part

    at, *more = path
    return *whole[:at], put(whole[at], tuple(more), part), *whole[at + 1:]


def is_range(one: Any) -> bool:
    return isinstance(one, tuple) and len(one) == 3 and one[0] == "range"


def is_union(one: Any) -> bool:
    return isinstance(one, tuple) and bool(one) and all(
        isinstance(shape, tuple) and shape and shape[0] in ("any", "kind", "text", "exact", "range", "list", "name") for shape in one)


SEEN = {"plain": 3, "branch": 5, "calls": 6, "end": 4}  # with the number of parts, because a name can be the same word
PROOFS = {"open": 1, "stays": 1, "shown": 2, "cases": 6}


def is_one_of(kinds: dict[str, int], one: Any) -> bool:
    return isinstance(one, tuple) and bool(one) and isinstance(one[0], str) and kinds.get(one[0]) == len(one)


def is_learned(one: Any) -> bool:
    return isinstance(one, tuple) and len(one) == 3 and is_union(one[1]) and is_one_of(PROOFS, one[2])


def forged(rng: random.Random, way: Any) -> Any:
    """The evidence with a claim that is stronger, or another reason. It stays what ``Way`` says."""

    choices = []
    found = [one for _, one in places(way)]
    names = [one[1] if one[0] == "cases" else one[0] for one in found if is_learned(one) or is_one_of(PROOFS, one) and one[0] == "cases"]

    for path, one in places(way):
        for kinds in (SEEN, PROOFS):
            if is_one_of(kinds, one) and rng.random() < 0.3:
                choices.append((path, rng.choice([other for other in found if is_one_of(kinds, other)])))

        if is_one_of(SEEN, one) and one[0] == "end":
            choices.append((path, one[1]))
        elif is_learned(one):
            choices.append((path, (rng.choice(names), *one[1:])))

        if one is True and path:
            choices.append((path, False))  # a claim that was open, or an answer
        elif is_range(one):
            _, low, high = one
            choices.append((path, ("range", 0 if low is None else low + 1, high)))
            choices.append((path, ("range", low, 0 if high is None else high - 1)))
        elif is_union(one):
            choices += [(path, one[:at] + one[at + 1:]) for at in range(len(one))]
        elif one == OPEN:
            choices.append((path, ("stays",)))
        elif is_one_of(PROOFS, one) and one[0] == "cases":
            choices.append((path, (one[0], rng.choice(names), *one[2:])))
            choices.append((path, (*one[:2], not one[2], *one[3:])))
            choices.append((path, (*one[:4], one[4][:-1], one[5][:-1])))

    path, part = rng.choice(choices)
    return put(way, path, part)
