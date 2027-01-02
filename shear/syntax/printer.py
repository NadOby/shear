"""Graph form to text: ``render`` and ``render_program`` (docs/syntax.md)."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from ..cells import CellDeclaration, cell_declaration
from ..conditions import RESULT
from ..identity import EntityID
from ..lang import (
    _ARITY,
    _decode,
    _definition_of,
    function_at,
)
from ..state import State
from .lexer import RESERVED
from .layout import laid_out
from .forms import _FALSE, _ONE, _TRUE, _ZERO, _map_links, _tup
from .types import (
    Described,
    Known,
    Signature,
    Type,
    constraint_entities,
    read,
    shapes_by_tag,
    tag_test,
    type_name,
    type_text,
)


_IDENTIFIER = re.compile(r"[^\W\d]\w*")


class _NoSyntax(Exception):
    """A piece of input form the syntax cannot express (rendered as raw)."""


def _name(name: str, field: bool = False) -> str:
    """A name as text: bare if it is an identifier, backquoted otherwise.

    The name of a field may be a reserved word: its place makes it a name.
    """

    if _IDENTIFIER.fullmatch(name) and (field or name not in RESERVED and name != "record"):
        return name

    out: list[str] = []

    for char in name:
        code = ord(char)

        if char in "\\`":
            out.append("\\" + char)
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        elif code < 0x20 or code == 0x7F or 0xD800 <= code <= 0xDFFF:
            out.append(f"\\u{code:04x}")
        else:
            out.append(char)

    return "`" + "".join(out) + "`"


def _scalar(value: Any) -> bool:
    return value is None or isinstance(value, (bool, int, str))


def _data_text(value: Any) -> str:
    """A data literal as text; raises ``_NoSyntax`` for anything else."""

    if value is True:
        return "true"

    if value is False:
        return "false"

    if value is None:
        return "none"

    if isinstance(value, int):
        return str(value)

    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)

    if _tup(value):
        return "[" + ", ".join(map(_data_text, value)) + "]"

    raise _NoSyntax


def _raw_text(value: Any) -> str:
    """Data as text for ``raw``; a leaf the syntax cannot write is shown in
    angle brackets, which the parser rejects.
    """

    if _tup(value):
        return "[" + ", ".join(map(_raw_text, value)) + "]"

    try:
        return _data_text(value)
    except _NoSyntax:
        return f"<{value!r}>"


# operation: (symbol, own precedence, left operand needs, right operand needs)
_INFIX = {
    "add": ("+", 2, 2, 3),
    "sub": ("-", 2, 2, 3),
    "mul": ("*", 3, 3, 4),
    "lt": ("<", 1, 2, 2),
    "eq": ("==", 1, 2, 2),
}


_PLAIN = {"inspect", "record", "len", "raise"}


_ASSIGNING = {"add": "+=", "sub": "-="}


# Precedence between an inline if (0) and a comparison (1).
_OR, _AND, _NOT = 0.25, 0.5, 0.75


# Operations that may give a boolean, although their form does not show it.
_MAYBE_BOOLEAN = {"arg", "read", "call", "apply", "applyv", "item", "unquote"}


def _is(node: Any, literal: tuple) -> bool:
    """Whether ``node`` is exactly ``literal``; ``1`` and ``true`` differ."""

    return _tup(node) and node == literal and type(node[1]) is type(literal[1])


def _successor(node: Any) -> bool:
    """Whether ``node`` adds 1, as the right side of ``<=`` does."""

    return _tup(node) and len(node) == 3 and node[0] == "add" and _is(node[2], _ONE)


def _connective(node: Any, statement: bool) -> tuple | None:
    """``("not", a)``, ``("and", a, b)`` or ``("or", a, b)`` for such an ``if``.

    An ``if`` counts only when its last operand is a truth value. For a
    statement that must show in its form, so that a block that calls a
    function in one branch stays a block.
    """

    if not _tup(node) or len(node) != 4 or node[0] != "if":
        return None

    _, condition, then, other = node

    if statement:
        then, other = _single(then), _single(other)

    if _is(then, _FALSE) and _is(other, _TRUE):
        return "not", condition

    if _is(other, _FALSE) and _truth(then, statement):
        return "and", condition, then

    if _is(then, _TRUE) and _truth(other, statement):
        return "or", condition, other

    return None


def _truth(node: Any, statement: bool) -> bool:
    op = node[0] if _tup(node) and node else None

    if op in ("eq", "lt"):
        return len(node) == 3

    return _connective(node, statement) is not None or not statement and op in _MAYBE_BOOLEAN


def _expression(node: Any) -> Any:
    """A statement ``if`` that is a connective, with one-item blocks opened."""

    if _connective(node, True) is None:
        return node

    _, condition, then, other = node
    return "if", condition, _expression(_single(then)), _expression(_single(other))


def _single(node: Any) -> Any:
    """The statement of a block that holds only one, which reads the same."""

    while _tup(node) and len(node) == 2 and node[0] == "seq":
        node = node[1]

    return node


def _built(value: Any) -> Any:
    """The code that builds a literal, which is what its text parses to."""

    return ("tuple", *map(_built, value)) if _tup(value) else ("lit", value)


class _Renderer:
    """Prints the input form of one function as text.

    ``names`` maps the function's link names to the names of their current
    target entities; ``known`` is every global name. Precedence levels: 0
    inline if, ``fn`` and ``closure``, 1 comparison, 2 addition and ``++``, 3
    multiplication, 4 atoms. ``mode`` is 0 in ordinary code, 1 in a quote
    template (holes allowed) and 2 in a template that is a literal's value
    (no holes).
    """

    def __init__(
        self,
        names: dict[str, str],
        known: frozenset[str],
        env: Known,
    ) -> None:
        self.names = names
        self.known = known
        self.env = env  # what is known about local names here
        self.tags = shapes_by_tag(env.types)
        self.records = {name for name, one in env.types.items() if one.form == "record"}
        # A name that also means one of these is not written, because text refuses it.
        self.shapes = self.records | {shape.name for shapes in self.tags.values() for shape in shapes}

    def knowing(self, env: Known, print_: Callable[[], Any]) -> Any:
        outer, self.env = self.env, env

        try:
            return print_()
        finally:
            self.env = outer

    def raw(self, node: Any) -> str:
        mapped = _map_links(
            node,
            lambda name: self.names.get(name, name),
        )
        return "raw(" + _raw_text(mapped) + ")"

    # -- blocks ------------------------------------------------------------

    def block(
        self,
        node: Any,
        locs: frozenset[str],
        depth: int,
        tail: bool = True,
    ) -> list[str]:
        if _tup(node) and len(node) > 1 and node[0] == "seq":
            items = node[1:]
            lines: list[str] = []

            for index, item in enumerate(items):
                lines += self.statement(
                    item,
                    locs,
                    depth,
                    tail and index == len(items) - 1,
                )

            return lines

        return self.statement(node, locs, depth, tail)

    def statement(
        self,
        node: Any,
        locs: frozenset[str],
        depth: int,
        tail: bool,
    ) -> list[str]:
        pad = "    " * depth

        try:
            if _tup(node) and node and isinstance(node[0], str):
                op, rest = node[0], node[1:]

                if op == "seq" and len(rest) > 0:
                    return self.block(node, locs, depth, tail)

                if op == "let" and len(rest) == 3 and tail:
                    name = rest[0]

                    if (
                        not isinstance(name, str)
                        or not name
                        or name in self.known
                    ):
                        raise _NoSyntax

                    value = self.let_value(rest[1], locs)
                    return [
                        f"{pad}let {_name(name)} = {value}",
                        *self.knowing(
                            self.env.bind(name, rest[1]),
                            lambda: self.block(rest[2], locs | {name}, depth, True),
                        ),
                    ]

                if op == "if" and _connective(node, True) is not None:
                    return [pad + self.expr(_expression(node), locs)[0]]

                if op == "if" and len(rest) == 3 and (lines := self.match_form(node, locs, depth)):
                    return lines

                if op == "if" and len(rest) == 3:
                    lines = []
                    word = "if"
                    other: Any = node

                    while _tup(other) and len(other) == 4 and other[0] == "if":
                        condition = self.operand(other[1], locs, 0, False, 0)
                        lines += [
                            f"{pad}{word} {condition}:",
                            *self.knowing(
                                self.env.narrow(other[1]),
                                lambda: self.block(other[2], locs, depth + 1, True),
                            ),
                        ]
                        word, other = "elif", _single(other[3])

                        if _connective(other, True) is not None:
                            break

                    return [
                        *lines,
                        f"{pad}else:",
                        *self.block(other, locs, depth + 1, True),
                    ]

                if op == "write" and len(rest) == 2:
                    return [pad + self.assignment(node, locs)]

            return [pad + self.expr(node, locs)[0]]
        except _NoSyntax:
            return [pad + self.raw(node)]

    def match_form(self, node: Any, locs: frozenset[str], depth: int) -> list[str] | None:
        """``match e:`` for an ``if`` chain over the shapes of ``e``, or None."""

        head = tag_test(node[1])
        declared = None if head is None else self.env.variant(head[0])

        if declared is None:
            return None

        subject = head[0]
        shapes = {shape.tag: shape for shape in declared.shapes}
        cases = []

        # A tag that is repeated or foreign ends the chain; the rest is ``else``.
        while _tup(node) and len(node) == 4 and node[0] == "if":
            test = tag_test(node[1])

            if test is None or test[0] != subject or test[1] not in shapes:
                break

            cases.append((shapes.pop(test[1]), node[2]))
            node = _single(node[3])

        if not cases:
            return None

        pad = "    " * depth
        lines = [f"{pad}match {_name(subject)}:"]

        for shape, body in cases:
            lines.append(f"{pad}    {_name(shape.name)}:")
            lines += self.knowing(
                self.env.narrowed(subject, shape),
                lambda: self.block(body, locs, depth + 2, True),
            )

        if shapes or node != ("raise", ("lit", "no_shape"), ("arg", subject)):
            lines += [f"{pad}    else:", *self.block(node, locs, depth + 2, True)]

        return lines

    def let_value(
        self,
        node: Any,
        locs: frozenset[str],
    ) -> str:
        """The value of a let: an expression, or a cell write."""

        if _tup(node) and len(node) == 3 and node[0] == "write":
            try:
                return self.assignment(node, locs)
            except _NoSyntax:
                pass

        return self.operand(node, locs, 0, False, 0)

    def assignment(self, node: Any, locs: frozenset[str]) -> str:
        """A cell write, with ``+=`` or ``-=`` when it starts from its own cell."""

        target, value, symbol = self.link(node[1], 0), node[2], "="

        if target in locs:
            raise _NoSyntax

        own = [("read", link) for link, name in self.names.items() if name == target]

        if _tup(value) and len(value) == 3 and value[0] in _ASSIGNING and value[1] in own:
            symbol, value = _ASSIGNING[value[0]], value[2]

        return f"{_name(target)} {symbol} {self.operand(value, locs, 0, False, 0)}"

    # -- expressions -------------------------------------------------------

    def expr(
        self,
        node: Any,
        locs: frozenset[str],
        mode: int = 0,
        strict: bool = False,
    ) -> tuple[str, int]:
        try:
            return self._expr(node, locs, mode, strict)
        except _NoSyntax:
            if strict:
                raise

            return self.raw(node), 4

    def operand(
        self,
        node: Any,
        locs: frozenset[str],
        mode: int,
        strict: bool,
        need: int,
    ) -> str:
        text, prec = self.expr(node, locs, mode, strict)
        return text if prec >= need else "(" + text + ")"

    def quoted(self, value: Any, locs: frozenset[str]) -> str | None:
        """A literal that is code, as ``quote(...)``."""

        try:
            return "quote(" + self.expr(value, locs, 2, True)[0] + ")"
        except _NoSyntax:
            return None

    def written(self, node: Any, locs: frozenset[str], mode: int) -> tuple | None:
        """The parts of a value that prints as a list, or None."""

        if _tup(node) and node[:1] == ("tuple",):
            return node[1:]

        if mode == 0 and _tup(node) and len(node) == 2 and node[0] == "lit" and _tup(node[1]):
            return None if self.quoted(node[1], locs) else _built(node[1])[1:]

        return None

    def joined(self, node: Any, locs: frozenset[str], mode: int, strict: bool) -> tuple[str, int]:
        """Values joined by ``++``: ``[a, ...b, c]`` if one of them is a written list.

        They keep ``++`` where that text would give other code: if a written list is empty or
        two stand side by side.
        """

        values = []

        while _tup(node) and len(node) == 3 and node[0] == "concat":
            values.append(node[2])
            node = node[1]

        values = [node, *reversed(values)]
        lists = [self.written(one, locs, mode) for one in values]
        before = [None, *lists]

        # Lists and not generators, so that deep code needs no more of Python's stack.
        if all(one is None for one in lists) or any(
            one is not None and (not one or last is not None) for one, last in zip(lists, before)
        ):
            texts = [self.operand(one, locs, mode, strict, 3 if at else 2) for at, one in enumerate(values)]
            return " ++ ".join(texts), 2

        texts = []

        for one, items in zip(values, lists):
            if items is None:
                texts.append("..." + self.operand(one, locs, mode, strict, 4))
            else:
                texts += [self.operand(item, locs, mode, strict, 0) for item in items]

        return "[" + ", ".join(texts) + "]", 4

    def shape(self, items: tuple, locs: frozenset[str]) -> Any:
        """The shape whose name stands for a tuple of ``items``, or None."""

        if not items or not _tup(items[0]) or len(items[0]) != 2 or items[0][0] != "lit":
            return None

        for shape in self.tags.get(items[0][1], ()) if isinstance(items[0][1], str) else ():
            taken = shape.name in self.records or shape.name in self.known or shape.name in locs

            if shape.accepts(len(items) - 1) and not taken:
                return shape

        return None

    def link(
        self,
        link: Any,
        mode: int,
    ) -> str:
        """The global name for a link name: the current target entity's name
        in code; in a template the link name itself, which the code built
        from the template resolves through its own function's links.
        """

        if not isinstance(link, str):
            raise _NoSyntax

        target = (
            self.names.get(link)
            if mode == 0
            else (link if link in self.known else None)
        )

        if target is None:
            raise _NoSyntax

        return target

    def _expr(
        self,
        node: Any,
        locs: frozenset[str],
        mode: int,
        strict: bool,
    ) -> tuple[str, int]:
        if not _tup(node) or not node or not isinstance(node[0], str):
            raise _NoSyntax

        op, rest = node[0], node[1:]

        if op in _ARITY and len(rest) != _ARITY[op]:
            raise _NoSyntax

        def operand(child: Any, need: int = 0) -> str:
            return self.operand(
                child,
                locs,
                mode,
                strict,
                need,
            )

        if op == "lit":
            return self.literal(rest[0], locs, mode), 4

        if op == "arg":
            name = rest[0]

            if (
                not isinstance(name, str)
                or not name
                or name in self.known
            ):
                raise _NoSyntax

            if mode == 0 and (name not in locs or name in self.shapes):
                raise _NoSyntax

            return _name(name), 4

        if op == "concat":
            return self.joined(node, locs, mode, strict)

        if op == "lt" and _successor(rest[1]):
            return f"{operand(rest[0], 2)} <= {operand(rest[1][1], 2)}", 1

        if op in ("item", "slice") and mode == 0 and (found := self.env.field(node)):
            return f"{operand(rest[0], 4)}.{_name(found.name, True)}", 4

        if op in _INFIX:
            symbol, prec, left, right = _INFIX[op]
            return (
                f"{operand(rest[0], left)} "
                f"{symbol} "
                f"{operand(rest[1], right)}",
                prec,
            )

        form = _connective(node, False)

        if form is not None:
            word, left, *right = form

            if word == "and":
                first = operand(left, _NOT)
                second = self.knowing(self.env.narrow(left), lambda: operand(right[0], _AND))
                return f"{first} and {second}", _AND

            if word == "or":
                return f"{operand(left, _AND)} or {operand(right[0], _OR)}", _OR

            if _tup(left) and len(left) == 3 and left[0] == "eq":
                return f"{operand(left[1], 2)} != {operand(left[2], 2)}", 1

            if _tup(left) and len(left) == 3 and left[0] == "lt":
                symbol, end = (">", left[2][1]) if _successor(left[2]) else (">=", left[2])
                return f"{operand(left[1], 2)} {symbol} {operand(end, 2)}", 1

            return f"not {operand(left, _NOT)}", _NOT

        if op == "if":
            return (
                f"{operand(rest[1], _OR)} "
                f"if {operand(rest[0], _OR)} "
                f"else {operand(rest[2])}",
                0,
            )

        if op in ("call", "read", "ref", "code", "linksof"):
            if not rest:
                raise _NoSyntax

            name = self.link(rest[0], mode)

            if mode == 0 and (name in locs or op in ("call", "read") and name in self.shapes):
                raise _NoSyntax

            if op == "read":
                return _name(name), 4

            if op == "call":
                return (
                    f"{_name(name)}("
                    f"{', '.join(operand(arg) for arg in rest[1:])}"
                    f")",
                    4,
                )

            return f"{op}({_name(name)})", 4

        if op == "apply":
            head = rest[0] if rest else None

            if (
                _tup(head)
                and len(head) == 2
                and head[0] == "arg"
                and isinstance(head[1], str)
            ):
                name = head[1]

                if (
                    name
                    and name not in self.known
                    and (mode != 0 or name in locs and name not in self.shapes)
                ):
                    return (
                        f"{_name(name)}("
                        f"{', '.join(operand(arg) for arg in rest[1:])}"
                        f")",
                        4,
                    )

            target = operand(head)
            return f"apply({target}, {operand(('tuple', *rest[1:]))})", 4

        if op == "applyv":
            return (
                f"apply({operand(rest[0])}, {operand(rest[1])})",
                4,
            )

        if op == "tuple":
            shape = self.shape(rest, locs) if mode == 0 else None

            if shape is None:
                return "[" + ", ".join(map(operand, rest)) + "]", 4

            args = ", ".join(map(operand, rest[1:]))
            bare = not args and any(not one.fields for one in self.tags[shape.tag] if one.name == shape.name)
            return _name(shape.name) + ("" if bare else f"({args})"), 4

        if op == "item":
            return f"{operand(rest[0], 4)}[{operand(rest[1])}]", 4

        if op == "slice":
            whole, start, end = rest
            to_end = _tup(whole) and whole[:1] == ("arg",) and end == ("len", whole)
            first = "" if _is(start, _ZERO) and not to_end else operand(start)
            return f"{operand(whole, 4)}[{first}:{'' if to_end else operand(end)}]", 4

        if op in _PLAIN:
            return (
                f"{op}({', '.join(operand(arg) for arg in rest)})",
                4,
            )

        if op == "catch":
            if len(rest) == 1:
                return f"catch({operand(rest[0])})", 4

            if (
                len(rest) != 2
                or not _tup(rest[1])
                or not rest[1]
                or not all(
                    isinstance(kind, str) and kind
                    for kind in rest[1]
                )
                or len(set(rest[1])) != len(rest[1])
            ):
                raise _NoSyntax

            kinds = ", ".join(
                json.dumps(kind, ensure_ascii=False)
                for kind in rest[1]
            )
            return (
                f"catch({operand(rest[0])}, {kinds})",
                4,
            )

        if op == "quote":
            if mode != 0:
                raise _NoSyntax

            return (
                "quote("
                + self.expr(rest[0], locs, 1, True)[0]
                + ")",
                4,
            )

        if op == "unquote":
            if mode != 1 or len(rest) != 1:
                raise _NoSyntax

            return (
                "unquote("
                + self.expr(rest[0], locs, 0, False)[0]
                + ")",
                4,
            )

        if op == "function":
            if mode == 0:
                text = self.fn_form(rest, locs)

                if text is not None:
                    return text, 0

            return (
                f"function({operand(rest[0])}, {operand(rest[1])})",
                4,
            )

        if op == "closure":
            return self.closure_form(rest, locs, mode, strict), 0

        if op == "label":
            if (
                len(rest) != 2
                or not isinstance(rest[0], str)
                or not rest[0]
            ):
                raise _NoSyntax

            return (
                f"label({_name(rest[0])}, {operand(rest[1])})",
                4,
            )

        if op == "activate":
            if not rest or len(rest) % 2:
                raise _NoSyntax

            return (
                "activate("
                + ", ".join(
                    self.pairs(rest, locs, mode, strict)
                )
                + ")",
                4,
            )

        if op == "trial":
            call = rest[0] if rest else None

            if (
                not (
                    _tup(call)
                    and len(call) >= 2
                    and call[0] == "call"
                )
                or len(rest) % 2 == 0
            ):
                raise _NoSyntax

            name = self.link(call[1], mode)

            if mode == 0 and name in locs:
                raise _NoSyntax

            head = (
                f"{_name(name)}("
                f"{', '.join(operand(arg) for arg in call[2:])}"
                f")"
            )
            return (
                "trial("
                + ", ".join(
                    [
                        head,
                        *self.pairs(
                            rest[1:],
                            locs,
                            mode,
                            strict,
                        ),
                    ]
                )
                + ")",
                4,
            )

        raise _NoSyntax

    def pairs(
        self,
        items: tuple,
        locs: frozenset[str],
        mode: int,
        strict: bool,
    ) -> list[str]:
        """``TARGET = VALUE`` texts for the interleaved targets and values."""

        if len(items) % 2:
            raise _NoSyntax

        texts = []

        for target, value in zip(
            items[0::2],
            items[1::2],
        ):
            if (
                _tup(target)
                and len(target) == 2
                and isinstance(target[1], str)
                and target[1]
            ):
                name = self.link(target[0], mode)
                suffix = "." + _name(target[1])
            else:
                name = self.link(target, mode)
                suffix = ""

            if mode == 0 and name in locs:
                raise _NoSyntax

            texts.append(
                f"{_name(name)}{suffix} = "
                f"{self.operand(value, locs, mode, strict, 0)}"
            )

        return texts

    def literal(
        self,
        value: Any,
        locs: frozenset[str],
        mode: int,
    ) -> str:
        if mode == 0:
            if _scalar(value):
                return _data_text(value)

            if _tup(value):
                return self.quoted(value, locs) or self.expr(_built(value), locs)[0]

            raise _NoSyntax

        if _scalar(value):
            return _data_text(value)

        if (
            mode == 1
            and _tup(value)
            and len(value) == 2
            and value[0] == "unquote"
        ):
            return (
                "literal("
                + self.expr(value[1], locs, 0, False)[0]
                + ")"
            )

        raise _NoSyntax

    def fn_form(
        self,
        rest: tuple,
        locs: frozenset[str],
    ) -> str | None:
        """``fn(params): body`` for a function value with a literal body."""

        params, body = rest

        if not (
            _tup(params)
            and len(params) == 2
            and params[0] == "lit"
            and _tup(params[1])
            and all(
                isinstance(name, str) and name
                for name in params[1]
            )
            and len(set(params[1])) == len(params[1])
            and not any(name in self.known for name in params[1])
        ):
            return None

        if (
            _tup(body)
            and len(body) == 2
            and body[0] == "quote"
        ):
            mode, template = 1, body[1]
        elif (
            _tup(body)
            and len(body) == 2
            and body[0] == "lit"
            and _tup(body[1])
        ):
            mode, template = 2, body[1]
        else:
            return None

        try:
            text = self.expr(
                template,
                locs,
                mode,
                True,
            )[0]
        except _NoSyntax:
            return None

        return (
            "fn("
            + ", ".join(_name(name) for name in params[1])
            + "): "
            + text
        )

    def closure_form(
        self,
        rest: tuple,
        locs: frozenset[str],
        mode: int,
        strict: bool,
    ) -> str:
        """``closure(params) captures(names): body``."""

        if mode != 0 or len(rest) != 3:
            raise _NoSyntax

        params, captures, body = rest

        if not (
            _tup(params)
            and _tup(captures)
            and all(
                isinstance(name, str) and name
                for name in params
            )
            and all(
                isinstance(name, str) and name
                for name in captures
            )
            and len(set(params)) == len(params)
            and len(set(captures)) == len(captures)
            and not set(params) & set(captures)
            and not any(name in self.known for name in params)
            and not any(name in self.known for name in captures)
            and all(name in locs for name in captures)
        ):
            raise _NoSyntax

        closure_locs = frozenset((*captures, *params))
        body_text = self.knowing(
            self.env.restrict(captures),
            lambda: self.expr(body, closure_locs, 0, True)[0],
        )

        return (
            "closure("
            + ", ".join(_name(name) for name in params)
            + ") captures("
            + ", ".join(_name(name) for name in captures)
            + "): "
            + body_text
        )


def _global_names(state: State) -> frozenset[str]:
    return frozenset(
        entity.value
        for entity, value in state.values.items()
        if _definition_of(value) is not None
        or cell_declaration(value) is not None
    )


def _render(
    state: State,
    function: EntityID,
    known: frozenset[str],
    described: Described,
) -> str:
    value = state.values.get(function)
    definition = (
        None
        if value is None
        else _definition_of(value)
    )
    code = function_at(state, function)

    if definition is None or code is None:
        raise ValueError(
            f"{function.value} is not a function of the state"
        )

    names = {
        link: target.value
        for link, target in definition.links.items()
        if isinstance(target, EntityID)
    }
    known = known | frozenset(names.values())

    def result(link: str) -> Any:
        held = state.values.get(EntityID(names[link])) if link in names else None
        cell = None if held is None else cell_declaration(held)

        if cell is not None:
            return cell.constraint

        signature = described.signatures.get(EntityID(names[link])) if link in names else None
        return None if signature is None else signature.result

    env = Known(described.types, result)
    signature = described.signatures.get(function)
    types = {} if signature is None else dict(signature.params)

    for param in code.params:
        env = env.declare(param, types.get(param))

    renderer = _Renderer(
        names,
        known,
        env,
    )

    def annotation(mark: str, constraint: Any) -> str:
        return "" if constraint is None else mark + type_text(constraint, described.types, _name)

    params = ", ".join(
        _name(param) + annotation(": ", types.get(param))
        for param in code.params
    )
    returns = "" if signature is None else annotation(" -> ", signature.result)
    lines = [
        f"fn {_name(function.value)}({params}){returns}:",
        *([] if signature is None else _with_block(renderer, signature, code.params)),
        *renderer.block(
            code.body,
            frozenset(code.params),
            1,
        ),
    ]
    return "\n".join(lines) + "\n"


UNSAID = "    # with: not expressible in the syntax"


def _with_block(renderer: _Renderer, signature: Signature, params: tuple[str, ...]) -> list[str]:
    """The ``with`` block of a function, or a comment if the syntax cannot write it."""

    written = signature.clauses.written()

    try:
        clauses = [
            f"        {name}: {line},"
            for name, held in written
            for line in ([held] if isinstance(held, str) else _condition_lines(renderer, signature, params, held))
        ]
    except _NoSyntax:
        return [UNSAID]

    return ["    with {", *clauses, "    }"] if written else []


def _condition_lines(
    renderer: _Renderer, signature: Signature, params: tuple[str, ...], node: Any,
) -> list[str]:
    """A condition with a line for each part that ``and`` joins."""

    env, lines = renderer.env, []

    if RESULT not in params:
        env = env.declare(RESULT, signature.result)

    while (form := _connective(node, False)) is not None and form[0] == "and":
        lines.append(_condition(renderer, env, params, form[1]))
        env, node = env.narrow(form[1]), form[2]

    return [*lines, _condition(renderer, env, params, node)]


def _condition(renderer: _Renderer, env: Known, params: tuple[str, ...], node: Any) -> str:
    return renderer.knowing(
        env, lambda: renderer.operand(_unquoted(node), frozenset((*params, RESULT)), 0, True, 0))


def _unquoted(node: Any) -> Any:
    """A condition without literals that are code, because ``quote`` is not part of conditions."""

    if not _tup(node):
        return node

    if node[:1] == ("lit",):
        return _built(node[1])

    return tuple(map(_unquoted, node))


def condition_text(state: State, function: EntityID, node: Any) -> str:
    """A condition of a function, or a part of one, for people."""

    described = read(state)
    signature = described.signatures.get(function, Signature((), None))
    env = Known(described.types, lambda name: None).declare(RESULT, signature.result)

    for name, constraint in signature.params:
        env = env.declare(name, constraint)

    params = function_at(state, function).params
    renderer = _Renderer({}, frozenset(), env)

    try:
        return _condition(renderer, env, params, node)
    except _NoSyntax:
        return repr(node)


def render(
    state: State,
    function: EntityID,
) -> str:
    """Print one function of a graph-form state as an ``fn`` declaration.

    Names are the current target entity names, so a rename shows in the
    text of the callers. Anything the syntax cannot express prints as
    ``raw(...)``.
    """

    described = read(state)
    text = _render(
        state,
        function,
        _global_names(state),
        described,
    )
    return laid_out(text)


def _type_text(name: str, declared: Type | None, types: Any) -> str:
    """A type declaration, or a comment where the syntax cannot write it."""

    if declared is None:
        return f"# type {type_name(name, _name)}: not expressible in the syntax\n"

    if declared.form == "union":
        return f"type {type_name(name, _name)} = {type_text(declared.constraint, types, _name)}\n"

    def fields(shape: Any) -> str:
        return ", ".join(
            _name(one.name, True)
            + ("?" if one.mark == "?" else "")
            + ("" if one.constraint is None else ": " + type_text(one.constraint, types, _name))
            + ("..." if one.mark == "..." else "")
            for one in shape.fields
        )

    if declared.form == "record":
        return f"record {type_name(name, _name)}({fields(declared.shapes[0])})\n"

    shapes = "".join(
        f"    {_name(shape.name)}{f'({fields(shape)})' if shape.fields else ''}\n" for shape in declared.shapes
    )
    return f"type {type_name(name, _name)} =\n{shapes}"


def _cell_text(
    entity: EntityID,
    declaration: CellDeclaration,
    types: Any,
) -> str:
    name = _name(entity.value)
    kind = type_text(declaration.constraint, types, _name)

    try:
        if kind is None:
            raise _NoSyntax

        return (
            f"cell {name}: {kind} = "
            f"{_data_text(_decode(declaration.initial))}"
        )
    except _NoSyntax:
        return f"# cell {name}: not expressible in the syntax"


def render_program(state: State) -> str:
    """Print every type, cell and function of a graph-form state.

    Types come first, then cells, then functions in ``EntityID`` order, separated by
    one blank line.
    """

    known = _global_names(state)
    described = read(state)
    types = [
        _type_text(name, described.types.get(name), described.types)
        for name in sorted(constraint_entities(state.values), key=EntityID)
    ]
    cells: list[str] = []
    parts: list[str] = []

    for entity in sorted(state.values):
        value = state.values[entity]
        declaration = cell_declaration(value)

        if declaration is not None:
            cells.append(
                _cell_text(entity, declaration, described.types)
            )
        elif _definition_of(value) is not None:
            parts.append(_render(state, entity, known, described))

    if cells:
        parts.insert(
            0,
            "\n".join(cells) + "\n",
        )

    return laid_out("\n".join(types + parts))
