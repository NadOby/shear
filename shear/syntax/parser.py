"""Text to the input format: ``parse`` (docs/syntax.md)."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Mapping

from ..cells import CellDeclaration, cell_declaration, cells_of
from ..conditions import CHECK, NAMES as CLAUSE_NAMES, REFUSE, RESULT, Clauses, problem
from ..constraints import AnyOf, Constraint, IntRange, IsKind, Named, OneOf
from ..identity import EntityID
from ..operations import ARITY
from ..lang import (
    FUNCTION_ROLE,
    LINKS_KIND,
    Function,
    _Builder,
    _definition_of,
    function_of,
)
from ..relations import Relation, relation_of
from ..state import State
from ..values import Value
from . import hints
from .lexer import NAME, RESERVED, SourceError, Token, together, tokenize, tokenize_files
from .forms import _FALSE, _ONE, _TRUE, _ZERO, _map_links
from .printer import _name
from .types import (
    BUILTIN,
    SIGNATURE_KIND,
    SIGNATURE_ROLE,
    TYPE_KIND,
    TYPE_ROLE,
    Field,
    Known,
    Shape,
    Signature,
    Type,
    constraint_entities,
    cyclic,
    field_error,
    named_type,
    read,
    shape_of,
    signature_relation,
    type_relation,
)


_ORDINARY, _HOLES = 0, 1


_ADDITIVE = {"+": "add", "-": "sub", "++": "concat"}


_ASSIGNMENTS = {"=": None, "+=": "add", "-=": "sub"}


_COMPARISONS = ("<", "==", "!=", "<=", ">=", ">")


def _base_kinds(base: State | None) -> dict[str, str]:
    kinds: dict[str, str] = {}

    if base is not None:
        for entity, value in base.values.items():
            if cell_declaration(value) is not None:
                kinds[entity.value] = "cell"
            elif function_of(value) is not None or _definition_of(value) is not None:
                kinds[entity.value] = "fn"

    return kinds


class _Parser:
    def __init__(self, tokens: list[Token], base: State | None) -> None:
        self.tokens = tokens
        self.pos: int  # _declarations sets it
        self.kinds = _base_kinds(base)
        self.globals: dict[str, Token] = {}  # every cell and function of the text, also those further down
        self.declared: dict[str, str] = {}
        self.places: dict[str, Token] = {}
        self.mode = _ORDINARY
        self.locals: list[str] = []
        self.used: dict[str, None] = {}
        self.collectors: list[dict[str, None]] = []
        self.extra: dict[str, dict[str, None]] = {}
        self.type_names: set[str] = set()
        self.types: dict[str, Type] = {}  # what is known about types
        self.results: dict[str, Constraint | None] = {}
        self.signatures: dict[str, Signature] = {}
        self.spans: dict[int, int] = {}  # where each type declaration ends
        self.declared_types: dict[str, Type] = {}
        self.outside: set[str] = set()  # names around a closure that it does not capture
        self.written: dict[int, tuple[Any, Token]] = {}  # where each expression starts, by its identity
        self.again: list[SourceError] = []  # each ``let`` with a name that is taken
        self.bodies: dict[str, tuple[Any, Token, dict[str, None]]] = {}
        self.firsts: dict[str, Token] = {}  # where the first value of each cell is written
        self.records: dict[str, Shape] = {}
        self.variant_shapes: dict[str, list[Shape]] = {}
        found = self._prescan()
        self._declarations(base, found)
        self.env = Known(self.types, self.results.get)

    # -- token access ------------------------------------------------------

    def peek(self, ahead: int = 0) -> Token:
        return self.tokens[min(self.pos + ahead, len(self.tokens) - 1)]

    def adjacent(self) -> bool:
        """Whether ``..`` and the next token stand together."""

        here, after = self.peek(), self.peek(1)
        return (after.line, after.column) == (here.line, here.column + 2)

    def next(self) -> Token:
        token = self.peek()

        if token.kind != "eof":
            self.pos += 1

        return token

    def error(self, message: str, token: Token | None = None, hint: str | None = None) -> SourceError:
        token = token or self.peek()
        return SourceError(message, token.line, token.column, token.file, hint)

    def placed(self, token: Token, node: Any) -> Any:
        """Remember that ``node`` starts at ``token``."""

        self.written.setdefault(id(node), (node, token))  # held, so that no other gets its identity
        return node

    def is_op(self, value: str, ahead: int = 0) -> bool:
        token = self.peek(ahead)
        return token.kind == "op" and token.value == value

    def is_word(self, value: str, ahead: int = 0) -> bool:
        token = self.peek(ahead)
        return token.kind == "name" and not token.quoted and token.value == value

    def accept_op(self, value: str) -> bool:
        if self.is_op(value):
            self.next()
            return True

        return False

    def accept_dots(self) -> bool:
        """``...`` is the tokens ``..`` and ``.``, so that ``int in 0.....`` reads."""

        if self.is_op("..") and self.is_op(".", 1) and self.adjacent():
            self.pos += 2
            return True

        return False

    def more(self) -> bool:
        """Whether a comma and another part follow; the last part may have a comma too."""

        return self.accept_op(",") and not self.is_op(")")

    def close(self) -> None:
        """The end of parentheses after the last part."""

        self.accept_op(",")
        self.expect_op(")")

    def expect_op(self, value: str, **instead: str) -> Token:
        """Read ``value``. ``instead`` is a hint for a sign that often stands there, by its name in ``hints.SIGNS``."""

        if not self.is_op(value):
            hint = next((text for name, text in instead.items() if self.is_op(hints.SIGNS[name])), None)
            raise self.error(f"expected {value!r}", hint=hint or self.called_again())

        return self.next()

    def called_again(self) -> str | None:
        """What to write instead of ``f(1)(2)``, if that is here."""

        before = self.peek(-1)
        return hints.CALL if self.is_op("(") and before.kind == "op" and before.value in (")", "]") else None

    def expect_int(self) -> int:
        token = self.next()

        if token.kind != "int":
            raise self.error("expected a number", token)

        return token.value

    def end_of_statement(self, called: bool = True) -> None:
        """``called`` says that the line can end with a call."""

        token = self.peek()

        if token.kind != "newline":
            hint = (hints.OPERATORS.get(token.value) if token.kind == "op" else None) or (self.called_again() if called else None)
            raise self.error("unexpected " + _describe(token), hint=hint)

        self.next()

    def _prescan(self) -> list[tuple[str, int]]:
        """Register every declared name first, so uses may come before it.

        Returns the word and position of every declaration.
        """

        found: list[tuple[str, int]] = []
        self.starts: list[int] = []  # of each line outside declarations, and of the declarations
        depth = 0
        at_start = True
        tokens = self.tokens

        for index, token in enumerate(tokens):
            if token.kind == "indent":
                depth += 1
            elif token.kind == "dedent":
                depth -= 1
            elif token.kind in ("newline", "eof"):  # a file that follows starts a line
                at_start = True
            else:
                if at_start and depth == 0:
                    self.starts.append(index)

                if (
                    at_start
                    and depth == 0
                    and token.kind == "name"
                    and not token.quoted
                    and token.value in ("cell", "fn", "type", "record")
                    and tokens[index + 1].kind == "name"
                ):
                    found.append((token.value, index))

                    if token.value in ("cell", "fn"):
                        self.kinds[tokens[index + 1].value] = token.value
                        self.globals[tokens[index + 1].value] = token
                    else:
                        self.type_names.add(tokens[index + 1].value)

                at_start = False

        return found

    def _declarations(self, base: State | None, found: list[tuple[str, int]]) -> None:
        """Read types, result types and the types of cells, which function bodies may use before they appear."""

        if base is not None:
            described = read(base)
            self.type_names.update(constraint_entities(base.values))
            self.types.update(described.types)
            self.results.update(
                (function.value, signature.result) for function, signature in described.signatures.items()
            )
            self.results.update((cell.value, held.constraint) for cell, held in cells_of(base).items())

            for word, index in found:  # the text replaces these
                name = self.tokens[index + 1].value
                self.types.pop(name, None)
                self.results.pop(name, None)

                if word in ("cell", "fn"):
                    self.type_names.discard(name)

        first: dict[str, Token] = {}

        for word, index in found:
            if word in ("type", "record"):
                self.pos = index + 1
                name = self.next()
                declared = self.record_type() if word == "record" else self.type_declaration(name.value)
                self.spans[index] = self.pos
                self.declared_types.setdefault(name.value, declared)
                first.setdefault(name.value, name)

        self.types.update(self.declared_types)
        loops = cyclic({
            **({} if base is None else constraint_entities(base.values)),
            **{name: declared.constraint for name, declared in self.declared_types.items()},
        })

        for name, token in first.items():
            if name in loops:
                raise self.error(f"{name!r} contains itself outside a field", token)

        for name, declared in self.types.items():
            if declared.form == "record":
                self.records[name] = declared.shapes[0]
            else:
                for shape in declared.shapes:
                    self.variant_shapes.setdefault(shape.name, []).append(shape)

        for word, index in found:
            if word == "fn":
                self.pos = index

                # Nothing between the parentheses of a function line has its own.
                while self.peek().kind not in ("newline", "eof") and not self.accept_op(")"):
                    self.next()

                if self.accept_op("->"):
                    try:
                        self.results[self.tokens[index + 1].value] = self.type_expr()
                    except SourceError:
                        pass  # the function is read again below, which says it in its place

            if word == "cell":
                self.pos = index + 2

                try:
                    self.expect_op(":")
                    self.results[self.tokens[index + 1].value] = self.type_expr()
                except SourceError:
                    pass  # as for a function

        self.pos = 0

    # -- types -------------------------------------------------------------

    def type_expr(self) -> Constraint:
        parts = [self.type_part()]

        while self.accept_op("|"):
            parts.append(self.type_part())

        whole = AnyOf(*parts)
        return whole if len(whole.parts) > 1 else parts[0]

    def type_part(self) -> Constraint:
        token = self.next()

        if token.kind in ("int", "string"):
            return OneOf(token.value)

        if token.kind == "op" and token.value == "-":
            return OneOf(-self.expect_int())

        if token.kind != "name":
            raise self.error("expected a type", token)

        if not token.quoted:
            if token.value in ("true", "false", "none"):
                return OneOf({"true": True, "false": False, "none": None}[token.value])

            if token.value == "int" and self.is_word("in"):
                self.next()
                low = self.optional_int()
                self.expect_op("..")
                high = self.optional_int()

                try:
                    return IntRange(low, high)
                except ValueError as exc:
                    raise self.error(str(exc), token) from None

            if token.value in BUILTIN:
                if self.is_op("["):
                    raise self.error("a type has nothing in '[' and ']'", hint=hints.ITEMS)

                return IsKind(BUILTIN[token.value])

        if token.value not in self.type_names:
            hint = None if token.quoted else hints.TYPES.get(token.value)
            raise self.error(f"unknown type {token.value!r}", token, hint or hints.UNDECLARED)

        return Named(EntityID(token.value))

    def fields(self) -> tuple[Field, ...]:
        """Read ``(NAME[?][: TYPE][...], ...)``."""

        self.expect_op("(")
        found: tuple[Field, ...] = ()

        if self.accept_op(")"):
            return found

        while True:
            token = self.next()

            if token.kind != "name":
                raise self.error("expected a field name", token)

            mark = "?" if self.accept_op("?") else ""
            constraint = self.type_expr() if self.accept_op(":") else None

            dots = self.peek()

            if self.accept_dots():
                if mark:
                    raise self.error("a field is optional or rest, not both: a rest field must come last", dots)

                mark = "..."

            new = Field(token.value, constraint, mark)

            if message := field_error(found, new):
                raise self.error(message, token)

            found += (new,)

            if self.more():
                continue

            self.expect_op(")")
            return found

    def record_type(self) -> Type:
        fields = self.fields()
        self.end_of_statement(called=False)
        return named_type("record", (Shape("", fields),))

    def type_declaration(self, type_name: str) -> Type:
        self.expect_op("=")

        if self.peek().kind != "newline":
            constraint = self.type_expr()
            self.end_of_statement(called=False)
            return Type("union", (), constraint)

        self.next()

        if self.peek().kind != "indent":
            raise self.error("expected an indented block")

        self.next()
        shapes: list[Shape] = []

        while self.peek().kind not in ("dedent", "eof"):
            token = self.next()

            if token.kind != "name":
                raise self.error("expected a shape name", token)

            shape = shape_of(token.value, self.fields() if self.is_op("(") else (), "variant")

            if any(other.tag == shape.tag for other in shapes):
                raise self.error(f"{token.value!r} is already a shape of {type_name!r}", token)

            shapes.append(shape)
            self.end_of_statement(called=False)

        if self.peek().kind == "dedent":
            self.next()

        return named_type("variant", tuple(shapes))

    # -- declarations ------------------------------------------------------

    def run(self, base: State | None) -> State:
        entities: dict[EntityID, Any] = {}
        used_by: dict[str, dict[str, None]] = {}
        errors: list[SourceError] = []

        while self.pos < len(self.tokens):
            start = self.pos

            try:
                self.declaration(entities, used_by)
            except SourceError as error:  # what follows the declaration can be read all the same
                errors.append(error)
                after = bisect_right(self.starts, start)
                self.pos = self.starts[after] if after < len(self.starts) else len(self.tokens)
            except RecursionError:
                if not errors:
                    raise

                break

        if errors:
            raise together(errors)

        for name, used in used_by.items():
            used.update(self.extra.get(name, {}))

        described: dict[str, list[tuple[str, Relation]]] = {
            "names": [(name, type_relation(EntityID(name), one)) for name, one in self.declared_types.items()],
            "signature": [(name, signature_relation(EntityID(name), one)) for name, one in self.signatures.items()],
        }
        return _merge(base, entities, used_by, self.declared, described)

    def declaration(self, entities: dict[EntityID, Any], used_by: dict[str, dict[str, None]]) -> None:
        """Read one declaration, or the end of a file."""

        token = self.peek()

        if token.kind == "eof":  # of one file, where ``next`` stops
            self.pos += 1
            return

        if token.kind == "indent":
            raise self.error("unexpected indent")

        if self.is_word("type") or self.is_word("record"):
            end = self.spans.get(self.pos)

            if end is None:
                raise self.error("expected a name", self.peek(1))

            self.next()
            name = self.declaration_name("type").value
            self.pos = end
            entities[EntityID(name)] = self.declared_types[name].constraint
        elif self.is_word("cell"):
            name, content = self.cell()
            entities[EntityID(name)] = content
        elif self.is_word("fn"):
            name, content, used = self.function()
            entities[EntityID(name)] = content
            used_by[name] = used
        else:
            raise self.error(
                "expected a 'type', 'record', 'cell' or 'fn' declaration, found " + _describe(token),
                hint=None if token.quoted else hints.OUTSIDE.get(token.value) or hints.NAMES.get(token.value),
            )

    def declaration_name(self, kind: str) -> Token:
        token = self.next()

        if token.kind != "name":
            raise self.error("expected a name", token)

        # ``record`` may be a local name, but no declaration takes it.
        if not token.quoted and (token.value in RESERVED or token.value == "record"):
            raise self.error(
                f"{token.value!r} is reserved and cannot be declared "
                f"(write it in backquotes to use it as a name)",
                token,
            )

        if kind == "type" and not token.quoted and token.value in BUILTIN:
            raise self.error(f"{token.value!r} is a built-in type", token)

        if token.value in self.declared:
            first = self.places[token.value]
            where = "" if first.file is None else f" in {first.file}, line {first.line}"
            raise self.error(f"{token.value!r} is already declared{where}", token)

        self.declared[token.value] = kind
        self.places[token.value] = token
        return token

    def cell(self) -> tuple[str, CellDeclaration]:
        self.next()
        name = self.declaration_name("cell")
        self.expect_op(":")
        constraint = self.type_expr()

        self.expect_op("=")
        self.firsts[name.value] = self.peek()
        initial = self.data()
        self.end_of_statement(called=False)
        return name.value, CellDeclaration(constraint, initial)

    def optional_int(self) -> int | None:
        if self.accept_op("-"):
            return -self.expect_int()

        if self.peek().kind == "int":
            return self.next().value

        return None

    def function(self) -> tuple[str, Function, dict[str, None]]:
        self.next()
        name = self.declaration_name("fn")
        self.expect_op("(")
        types: dict[str, Constraint] = {}
        params = self.params(types)
        result = self.type_expr() if self.accept_op("->") else None
        self.expect_op(":", brace=hints.BLOCK, paren=hints.PARAMETERS)
        self.env = Known(self.types, self.results.get)

        for param in params:
            self.env = self.env.declare(param, types.get(param))

        signature = Signature(tuple((param, types.get(param)) for param in params), result)
        self.locals = list(params)
        self.used = {}
        self.mode = _ORDINARY
        self.enter_suite()

        if self.is_word("with") and self.is_op("{", 1):
            signature = replace(signature, clauses=self.with_block(signature))

        body = self.block()

        try:
            function = Function(tuple(params), body)
        except TypeError as exc:
            raise self.error(str(exc), name) from None

        self.bodies[name.value] = body, name, self.used

        if signature.typed():
            self.signatures[name.value] = signature

        return name.value, function, self.used

    def with_block(self, signature: Signature) -> Clauses:
        """``with { CLAUSE: VALUE, ... }``, the first statement of a function."""

        self.next()
        self.next()
        policy = None
        conditions: dict[str, list[Any]] = {}

        while True:
            token = self.next()

            if token.kind != "name" or token.quoted or token.value not in CLAUSE_NAMES:
                known = ", ".join(CLAUSE_NAMES)
                raise self.error(f"expected a clause ({known}), found {_describe(token)}", token)

            self.expect_op(":")

            if token.value != "on_unknown":
                before = conditions.setdefault(token.value, [])
                before.append(self.contract_condition(signature, token, before))
            elif policy is None:
                policy = self.policy()
            else:
                raise self.error(f"{token.value!r} is already written", token)

            comma = self.accept_op(",")

            if self.accept_op("}"):
                break

            if not comma:
                raise self.error("expected ',' or '}'")

        self.end_of_statement()

        if self.peek().kind in ("dedent", "eof"):
            raise self.error("a function needs a body after its with block")

        return Clauses(on_unknown=policy, **{name: _joined(held) for name, held in conditions.items()})

    def policy(self) -> str:
        token = self.next()

        if token.kind != "name" or token.quoted or token.value not in (REFUSE, CHECK):
            raise self.error(f"expected {REFUSE!r} or {CHECK!r}", token)

        return token.value

    def contract_condition(self, signature: Signature, clause: Token, before: list[Any]) -> Any:
        """The condition of ``requires`` or ``guarantees``, which names the parameters only.

        It may rely on the conditions ``before`` it, as on the right of ``and``.
        """

        outer, used, start = self.env, self.used, self.peek()

        if clause.value == "guarantees":
            if RESULT in self.locals or RESULT in self.kinds:
                raise self.error("'result' is the result in a guarantee and cannot be another name here", clause)

            self.locals.append(RESULT)
            self.env = self.env.declare(RESULT, signature.result)

        for known in before:
            self.env = self.env.narrow(known)

        self.used = {}

        try:
            node = self.expr()
            message = problem(node, self.locals)
        finally:
            self.env, self.used = outer, used

            if clause.value == "guarantees":
                self.locals.pop()

        if message is not None:
            raise self.error(message, start)

        return node

    def params(self, types: dict[str, Constraint] | None = None) -> list[str]:
        """Read parameter names up to and including the closing ``)``.

        ``types`` collects ``: TYPE``, which only a declaration allows.
        """

        names: list[str] = []

        if self.accept_op(")"):
            return names

        while True:
            token = self.next()
            self.check_local(token)

            if token.value in names:
                raise self.error(f"duplicate parameter {token.value!r}", token)

            names.append(token.value)

            if types is not None and self.accept_op(":"):
                types[token.value] = self.type_expr()

            if self.more():
                continue

            if self.is_op("..") and self.is_op(".", 1):
                raise self.error("expected ')'", hint=hints.ITEMS)

            self.expect_op(")", dots="a range is 'int in LOW..HIGH', as in 'int in 0..5'", equals="a parameter has no default value. The caller gives every one")
            return names

    def check_local(self, token: Token) -> None:
        if token.kind != "name":
            raise self.error("expected a name", token)

        if not token.quoted and token.value in RESERVED:
            raise self.error(
                f"{token.value!r} is reserved "
                f"(write it in backquotes to use it as a name)",
                token,
            )

        if token.value in self.kinds:
            place = self.globals.get(token.value)
            other = place is not None and place.file != token.file
            raise self.error(
                f"{token.value!r} is both a local and a global name" + (
                    f", declared in {place.file}, line {place.line}" if other else ""), token)

    # -- blocks and statements ---------------------------------------------

    def suite(self) -> Any:
        self.enter_suite()
        return self.block()

    def enter_suite(self) -> None:
        if self.peek().kind != "newline":
            raise self.error("expected the end of the line after ':'")

        self.next()

        if self.peek().kind != "indent":
            raise self.error("expected an indented block")

        self.next()

    def block(self) -> Any:
        mark, env = len(self.locals), self.env
        items: list[tuple] = []

        while self.peek().kind not in ("dedent", "eof"):
            items.append(self.statement())

        if self.peek().kind == "dedent":
            self.next()

        del self.locals[mark:]
        self.env = env
        return self.fold(items)

    def fold(self, items: list[tuple]) -> Any:
        nodes: list[Any] = []

        for index, item in enumerate(items):
            if item[0] == "let":
                _, name, value, token = item

                if index == len(items) - 1:
                    raise self.error("a let must be followed by a statement", token, hints.LAST)

                nodes.append(self.placed(token, ("let", name, value, self.fold(items[index + 1:]))))
                break

            nodes.append(item[1])

        return nodes[0] if len(nodes) == 1 else ("seq", *nodes)

    def statement(self) -> tuple:
        token = self.peek()

        if token.kind == "indent":
            raise self.error("unexpected indent")

        if self.is_word("let"):
            return self.let_statement()

        if self.is_word("if"):
            return self.if_statement()

        if self.is_word("elif") or self.is_word("else"):
            raise self.error(f"{token.value} without if")

        if self.is_word("with") and self.is_op("{", 1):
            raise self.error("a with block must come first in a declared function")

        if self.is_word("match") and self.peek(1).kind == "name" and self.is_op(":", 2):
            return self.match_statement()

        if self.at_write():
            return ("expr", self.assignment())

        node = self.expr()
        self.end_of_statement()
        return ("expr", node)

    def let_statement(self) -> tuple:
        token = self.next()
        name = self.next()
        self.check_local(name)

        if name.value in self.locals:
            self.again.append(self.error(
                f"let name {name.value!r} is already in scope", name,
                "a name keeps its value to the end of its block. Use another name, also if it is a parameter"))

        if self.peek().kind == "name" and self.is_op("(", 1):  # as in "let rec f(x)", but not "let mut x"
            raise self.error("expected '='", hint=hints.INSIDE)

        self.expect_op("=", paren=hints.INSIDE, colon="a let has no type. Types belong to function lines, cells and fields")
        value = (
            self.write()
            if self.at_write()
            else self.expr()
        )
        self.end_of_statement()
        self.locals.append(name.value)
        self.env = self.env.bind(name.value, value)
        return ("let", name.value, value, token)

    def if_statement(self) -> tuple:
        token = self.peek()
        branches: list[tuple[Any, Any]] = []

        while not branches or self.is_word("elif"):
            self.next()
            condition = self.expr()

            if self.is_word("then"):
                raise self.error("expected ':'", hint=hints.IF)

            self.expect_op(":", brace=hints.BLOCK, equals="compare with '=='")
            branches.append((condition, self.suite_knowing(self.env.narrow(condition))))

        if not self.is_word("else"):
            raise self.error("an if needs an else part", token, "both ways have a result")

        self.next()

        if self.is_word("if"):
            raise self.error("expected ':'", hint="write 'elif' instead of 'else if'")

        self.expect_op(":", brace=hints.BLOCK)
        node = self.suite()

        for condition, then in reversed(branches):
            node = ("if", condition, then, node)

        return ("expr", self.placed(token, node))

    def suite_knowing(self, env: Known) -> Any:
        outer, self.env = self.env, env

        try:
            return self.suite()
        finally:
            self.env = outer

    def match_statement(self) -> tuple:
        """``match NAME:`` is an ``if`` chain on the first part of ``NAME``."""

        token = self.next()
        subject = self.next()
        name = subject.value
        declared = self.env.variant(name) if name in self.locals else None

        if declared is None:
            hint = None

            if name in self.locals:
                hint = (f"give {name!r} a type with shapes, as in '{_name(name)}: TYPE' on the function line, "
                        "or take it from a cell with such a type")
            elif self.kinds.get(name) == "cell":
                held = self.env.of_constraint(self.results.get(name))

                if held is not None and self.types[held[0]].form == "variant":
                    hint = f"a cell may change meanwhile. Read it once with 'let NAME = {_name(name)}' and match NAME"
                elif name not in self.results:  # the line of the cell has an error of its own
                    hint = "correct the line of the cell first"
                else:
                    hint = "give the cell a type with shapes, and read it once with 'let' before the match"

            raise self.error("match needs a variant", subject, hint)

        type_name = self.env.names[name][0]
        self.expect_op(":")
        self.end_of_statement()

        if self.peek().kind != "indent":
            raise self.error("expected an indented block")

        self.next()
        cases: list[tuple[Shape, Any]] = []
        other = None

        while self.peek().kind not in ("dedent", "eof"):
            case = self.next()

            if case.kind == "name" and case.value == "else" and not case.quoted:
                if not cases:
                    raise self.error("match needs at least one case", case)

                self.expect_op(":")
                other = self.suite()
                break

            shape = next((one for one in declared.shapes if one.name == case.value), None)

            if case.kind != "name" or shape is None:
                hint = None if case.quoted else hints.CASES.get(case.value)
                raise self.error(f"{type_name!r} has no shape {case.value!r}", case, hint)

            if any(shape == one for one, _ in cases):
                raise self.error(f"{shape.name!r} is already a case", case)

            if self.is_op("("):
                use = f", such as {name}.{shape.fields[0].name}" if shape.fields else ""
                raise self.error("expected ':'", hint=f"a case is only the name, '{shape.name}:'. Use the fields of {name}{use}")

            self.expect_op(":")
            cases.append((shape, self.suite_knowing(self.env.narrowed(name, shape))))

        if self.peek().kind != "dedent":
            raise self.error("'else' must be the last case")

        self.next()

        if other is None:
            missing = [shape.name for shape in declared.shapes if all(shape != one for one, _ in cases)]

            if missing:
                raise self.error(f"match does not cover {', '.join(missing)}", token)

            other = ("raise", ("lit", "no_shape"), ("arg", name))

        for shape, body in reversed(cases):
            other = ("if", ("eq", ("item", ("arg", name), _ZERO), ("lit", shape.tag)), body, other)

        return ("expr", self.placed(token, other))

    def assignment(self) -> Any:
        node = self.write()
        self.end_of_statement()
        return node

    def at_write(self) -> bool:
        follow = self.peek(1)
        return self.peek().kind == "name" and follow.kind == "op" and follow.value in _ASSIGNMENTS

    def write(self) -> Any:
        """``NAME = EXPR``: a write of a global cell, without its newline.

        ``NAME += EXPR`` and ``NAME -= EXPR`` read the cell first.
        """

        name = self.next()
        op = _ASSIGNMENTS[self.next().value]

        if name.value in self.locals:
            raise self.error(
                f"cannot assign to {name.value!r}: only global cells can be assigned",
                name,
                "a name keeps its value. Give the new value another name with 'let'",
            )

        if self.kinds.get(name.value) != "cell":
            raise self.error(f"cannot assign to {name.value!r}: it is not a cell", name,
                             None if name.value in self.kinds else f"a new name is 'let {name.value} = VALUE'")

        value = self.expr()
        self.use(name)

        if op is not None:
            value = (op, ("read", name.value), value)

        return self.placed(name, ("write", name.value, value))

    def use(self, token: Token) -> None:
        if token.value == FUNCTION_ROLE:
            raise self.error("'function' cannot be used as a global name", token)

        self.record(token.value)

    def record(self, name: str) -> None:
        self.used[name] = None

        # A name in a hole, or in a call that computes the code, belongs to
        # the enclosing function only; a name in the code being built (a
        # quote or an fn body) is also a name of the target it is installed in.
        if self.mode == _HOLES:
            for collector in self.collectors:
                collector[name] = None

    # -- expressions -------------------------------------------------------

    def expr(self) -> Any:
        token = self.peek()
        node = self.placed(token, self.condition())

        if self.is_word("if"):
            self.next()
            condition = self.condition()

            if not self.is_word("else"):
                raise self.error("expected 'else'", hint="an if always has an else, as in 'A if CONDITION else B'")

            self.next()
            return self.placed(token, ("if", condition, node, self.expr()))

        return node

    def condition(self) -> Any:
        """Comparisons joined by ``and``, ``or`` and ``not``, which are an ``if``."""

        either: list[Any] = []
        both: list[Any] = []
        env = self.env

        while True:
            negations = 0

            while self.is_word("not"):
                self.next()
                negations += 1

            token = self.peek()
            node = self.placed(token, self.compare(self.additive()))

            for _ in range(negations):
                node = ("if", node, _FALSE, _TRUE)

            both.append(node)

            if self.is_word("and"):
                self.next()
                self.env = self.env.narrow(node)
                continue

            self.env = env
            node = both.pop()

            while both:
                node = ("if", both.pop(), node, _FALSE)

            either.append(node)

            if not self.is_word("or"):
                break

            self.next()

        node = either.pop()

        while either:
            node = ("if", either.pop(), _TRUE, node)

        return node

    def compare(self, left: Any) -> Any:
        """``left``, compared with what follows it if a comparison does."""

        token = self.peek()

        if token.kind != "op" or token.value not in _COMPARISONS:
            return left

        self.next()
        right = self.additive()
        follow = self.peek()

        if follow.kind == "op" and follow.value in _COMPARISONS:
            raise self.error("comparisons cannot be chained", follow, "join two comparisons with 'and'")

        if token.value in ("<=", ">"):  # comparisons are of integers
            right = ("add", right, _ONE)

        node = ("eq" if token.value in ("==", "!=") else "lt", left, right)
        return ("if", node, _FALSE, _TRUE) if token.value in ("!=", ">=", ">") else node

    def additive(self) -> Any:
        token = self.peek()
        node = self.multiplicative()

        while self.peek().kind == "op" and self.peek().value in _ADDITIVE:
            op = _ADDITIVE[self.next().value]
            node = self.placed(token, (op, node, self.multiplicative()))

        return node

    def multiplicative(self) -> Any:
        token = self.peek()
        # Not a method of its own: each level of nesting would need one more frame of the host.
        node = self.indexes(token, self.placed(token, self.atom()))

        while self.is_op("*"):
            self.next()
            start = self.peek()
            right = self.indexes(start, self.placed(start, self.atom()))
            node = self.placed(token, ("mul", node, right))

        return node

    def indexes(self, token: Token, node: Any) -> Any:
        """``node`` with any number of ``[INDEX]``, ``[START:END]`` or ``.FIELD`` after it."""

        while self.is_op("[") or self.is_op("."):
            if self.next().value == ".":
                node = self.placed(token, self.field_access(node))
                continue

            start = None if self.is_op(":") else self.expr()

            if self.accept_op(":"):
                node = ("slice", node, _ZERO if start is None else start, self.slice_end(node))
            else:
                node = ("item", node, start)

            node = self.placed(token, node)
            self.expect_op("]")

        return node

    def field_access(self, node: Any) -> Any:
        """``node.FIELD``, after the dot: an item, or a slice for a rest field."""

        token = self.next()

        if token.kind != "name":
            raise self.error("expected a field name", token)

        subject = repr(node[1]) if node[:1] == ("arg",) else "this value"
        method = hints.METHODS.get(token.value, hints.METHOD) if self.is_op("(") else None
        info = self.env.type_of(node) if self.mode == _ORDINARY else None

        if info is None:
            hint = "give it a type where it comes from, such as a record in the line of a cell or on the function line"

            if self.mode != _ORDINARY:
                hint = "nothing has a type inside a quote or 'fn(...)'. Write the number of the part, as in VALUE[0]"
            elif node[:1] == ("read",):
                known = node[1] in self.results  # else the line of the cell has an error of its own
                hint = f"give the cell {node[1]!r} a record as its type" if known else "correct the line of the cell first"

            if token.value in ("length", "size"):
                hint += ". The length of a list or a text is len(VALUE)"

            raise self.error(f"the type of {subject} is not known here", token, method or hint)

        type_name, shape = info

        if shape is None:
            raise self.error(f"{subject} may have any shape of {type_name!r} here", token)

        for at, one in enumerate(shape.fields, shape.offset):
            if one.name != token.value:
                continue

            if one.mark != "...":
                return ("item", node, ("lit", at))

            if node[:1] != ("arg",):
                raise self.error("a rest field needs a parameter or let name before '.'", token)

            return ("slice", node, ("lit", at), ("len", node))

        raise self.error(f"{shape.name or type_name!r} has no field {token.value!r}", token, method)

    def slice_end(self, node: Any) -> Any:
        if not self.is_op("]"):
            return self.expr()

        if not isinstance(node, tuple) or node[:1] != ("arg",):
            raise self.error("a slice without an end needs a parameter or let name before '['")

        return ("len", node)

    def atom(self) -> Any:
        token = self.peek()

        if token.kind in ("int", "string"):
            self.next()
            return ("lit", token.value)

        if token.kind == "op":
            if token.value == "-":
                self.next()
                return ("lit", -self.expect_int())

            if token.value == "(":
                self.next()
                return self.parenthesized(
                    self.expr,
                    lambda items: ("tuple", *items),
                )

            if token.value == "[":
                self.next()
                return self.list_parts()

            raise self.error("unexpected " + _describe(token))

        if token.kind == "name":
            # ``record(...)`` is the operation; ``record`` alone is a name.
            if not token.quoted and (token.value in RESERVED or token.value == "record" and self.is_op("(", 1)):
                return self.builtin(token)

            return self.name_use(token)

        raise self.error("unexpected " + _describe(token))

    def parenthesized(
        self,
        element: Callable[[], Any],
        build: Callable[[list], Any],
    ) -> Any:
        """Read what follows ``(``: a group, or a tuple; consumes the ``)``."""

        if self.accept_op(")"):
            return build([])

        first = element()

        if self.accept_op(")"):
            return first

        items = [first]

        while self.accept_op(","):
            if self.accept_op(")"):
                return build(items)

            items.append(element())

            if self.accept_op(")"):
                return build(items)

        self.expect_op(")")
        raise AssertionError("unreachable")

    def another(self) -> bool:
        """Whether a list goes on after one of its parts; consumes the ``]`` if not."""

        if self.accept_op(","):
            return not self.accept_op("]")

        self.expect_op("]")
        return False

    def list_parts(self) -> Any:
        """What follows ``[``: ``a, ...b, c]`` joins the lists between the dots and what the dots spread."""

        start = self.peek(-1)
        joined: list[Any] = []
        written: list[Any] | None = None  # the list that the next part belongs to
        more = not self.accept_op("]")

        while more:
            if self.accept_dots():
                joined.append(self.expr())
                written = None
            else:
                if written is None:
                    joined.append(written := ["tuple"])

                written.append(self.expr())

            more = self.another()

        if len(joined) == 1 and written is None:
            raise self.error("a list of one spread value is that value: write it without '[...' and ']'", start)

        parts = [tuple(one) if isinstance(one, list) else one for one in joined]
        whole = parts[0] if parts else tuple(["tuple"])  # a new one each time, for ``placed``

        for one in parts[1:]:
            whole = "concat", whole, one

        return whole

    def call_args(self) -> list[Any]:
        self.expect_op("(")
        args: list[Any] = []

        if self.accept_op(")"):
            return args

        while True:
            args.append(self.expr())

            if self.more():
                continue

            self.expect_op(")", equals="arguments have no names. They go by their order")
            return args

    def in_mode(self, mode: int, parse: Callable[[], Any]) -> Any:
        saved = self.mode
        self.mode = mode

        try:
            return parse()
        finally:
            self.mode = saved

    def name_use(self, token: Token) -> Any:
        self.next()
        name = token.value
        kind = self.kinds.get(name)
        call = self.is_op("(")
        shape = name in self.records or name in self.variant_shapes

        if self.mode == _ORDINARY and shape and (kind is not None or name in self.locals):
            other = "a local name" if name in self.locals else "a cell" if kind == "cell" else "a function"
            raise self.error(f"{name!r} is both a shape and {other}; rename one of them", token)

        if self.mode == _ORDINARY and name in self.locals:
            if call:
                return ("apply", ("arg", name), *self.call_args())

            return ("arg", name)

        if kind == "cell":
            if call:
                raise self.error(f"{name!r} is a cell and cannot be called", token)

            self.use(token)
            return ("read", name)

        if kind == "fn":
            if not call:
                raise self.error(
                    f"{name!r} is a function; write ref({name}) to use it as a value",
                    token,
                )

            self.use(token)
            return ("call", name, *self.call_args())

        # In code as data, a name is a parameter of that code, whatever types exist.
        if self.mode == _HOLES:
            if call:
                return ("apply", ("arg", name), *self.call_args())

            return ("arg", name)

        if shape:
            return self.build(token, call)

        hint = None if token.quoted else hints.NAMES.get(name)

        if name in self.outside:
            hint = f"a closure sees only what it names. Add {name} to its captures"

        raise self.error(f"unknown name {name!r}", token, hint)

    def build(self, token: Token, call: bool) -> Any:
        """``Shape(...)`` or ``Record(...)``: a tuple with its number of parts checked.

        A shape without parts is written without parentheses.
        """

        name = token.value
        shapes = [self.records[name]] if name in self.records else self.variant_shapes[name]

        takes = " or ".join(dict.fromkeys(shape.parts_text() for shape in shapes))

        if not call and (name in self.records or all(shape.fields for shape in shapes)):
            raise self.error(f"{name!r} takes {takes} in parentheses", token)

        args = self.call_args() if call else []
        # Two types may share a shape name: the tuple is the same for both.
        shape = next((one for one in shapes if one.accepts(len(args))), None)

        if shape is None:
            raise self.error(f"{name!r} takes {takes}", token)

        tag = () if shape.tag is None else (("lit", shape.tag),)
        return ("tuple", *tag, *args)

    def global_function(self, token: Token) -> str:
        if token.kind != "name":
            raise self.error("expected a function name", token)

        if self.kinds.get(token.value) != "fn":
            raise self.error(f"{token.value!r} is not a declared function", token)

        self.use(token)
        return token.value

    def fixed_args(self, token: Token, count: int) -> list[Any]:
        args = self.call_args()

        if len(args) != count:
            raise self.error(
                f"{token.value} takes {count} argument(s), got {len(args)}",
                token,
            )

        return args

    def builtin(self, token: Token) -> Any:
        name = token.value
        self.next()

        if name in ("true", "false", "none"):
            return ("lit", {"true": True, "false": False, "none": None}[name])

        if name in ("inspect", "record", "len", "item", "slice", "concat"):
            return (name, *self.fixed_args(token, ARITY[name]))

        if name == "apply":
            return ("applyv", *self.fixed_args(token, 2))

        if name == "function":
            return ("function", *self.fixed_args(token, 2))

        if name == "raise":
            return ("raise", *self.fixed_args(token, 2))

        if name == "catch":
            self.expect_op("(")
            body = self.expr()

            kinds: list[str] = []

            while self.more():
                kind = self.next()

                if kind.kind != "string":
                    raise self.error(
                        "catch kinds must be string literals",
                        kind,
                    )

                kinds.append(kind.value)

            self.expect_op(")")
            return ("catch", body, tuple(kinds)) if kinds else ("catch", body)

        if name in ("ref", "code", "linksof"):
            self.expect_op("(")
            target = self.global_function(self.next())
            self.close()
            return (name, target)

        if name == "fn":
            return self.fn_value(token)

        if name == "closure":
            return self.closure_value(token)

        if name == "quote":
            if self.mode == _HOLES:
                raise self.error("quote inside quote is not supported; use raw", token)

            self.expect_op("(")
            template = self.in_mode(_HOLES, self.expr)
            self.close()
            return ("quote", template)

        if name in ("unquote", "literal"):
            if self.mode != _HOLES:
                raise self.error(f"{name} outside quote", token)

            self.expect_op("(")
            inner = self.in_mode(_ORDINARY, self.expr)
            self.close()
            return (
                ("unquote", inner)
                if name == "unquote"
                else ("lit", ("unquote", inner))
            )

        if name == "label":
            self.expect_op("(")
            label = self.next()

            if label.kind != "name" or (
                not label.quoted and label.value in RESERVED
            ):
                raise self.error("expected a label name", label)

            self.expect_op(",")
            inner = self.expr()
            self.close()
            return ("label", label.value, inner)

        if name == "activate":
            self.expect_op("(")
            return ("activate", *self.pairs(self.target_pair))

        if name == "trial":
            return self.trial(token)

        if name == "raw":
            self.expect_op("(")
            data = self.data()
            self.close()
            # Raw data is code as data: its names are names of the code built.
            return self.in_mode(_HOLES, lambda: _map_links(data, self.use_raw))

        raise self.error(f"unexpected {name!r}", token, hints.IF if name == "if" else None)

    def use_raw(self, name: str) -> str:
        if name in self.kinds and name != FUNCTION_ROLE:
            self.record(name)

        return name

    def fn_value(self, token: Token) -> Any:
        if self.mode == _HOLES:
            raise self.error("fn inside quote is not supported; use raw", token)

        if self.peek().kind == "name":
            raise self.error("expected '('", hint=hints.INSIDE if self.is_op("(", 1) else hints.NAMES["lambda"])

        self.expect_op("(")
        params = self.params()
        self.expect_op(":", paren=hints.PARAMETERS)

        if self.peek().kind == "newline":
            raise self.error("unexpected newline", hint=f"{hints.INSIDE}. A short one can stay as 'fn(x): VALUE' on one line")

        body = self.in_mode(_HOLES, self.expr)
        return ("function", ("lit", tuple(params)), ("quote", body))

    def closure_value(self, token: Token) -> Any:
        """Read ``closure(params) captures(names): body``."""

        if self.mode == _HOLES:
            raise self.error(
                "closure inside quote is not supported; use raw",
                token,
            )

        outer = tuple(self.locals)

        self.expect_op("(")
        params = self.params()

        if not self.is_word("captures"):
            raise self.error("expected 'captures' after closure parameters",
                             hint="name what it uses from around it: closure(x) captures(a): x + a")

        self.next()
        self.expect_op("(")
        captures = self.params()

        overlap = set(params) & set(captures)

        if overlap:
            name = sorted(overlap)[0]
            raise self.error(
                f"{name!r} is both a closure parameter and a capture",
                token,
            )

        for name in captures:
            if name not in outer:
                raise self.error(
                    f"capture {name!r} is not in scope",
                    token,
                )

        self.expect_op(":")
        saved, env, outside = self.locals, self.env, self.outside
        self.locals = [*captures, *params]
        self.outside = (outside | set(saved)) - set(self.locals)
        self.env = env.restrict(tuple(captures))

        try:
            body = self.expr()
        finally:
            self.locals, self.env, self.outside = saved, env, outside

        return ("closure", tuple(params), tuple(captures), body)

    def target_pair(self) -> list[Any]:
        """One ``TARGET = VALUE`` pair of activate or trial."""

        token = self.next()
        target: Any = self.global_function(token)

        if self.accept_op("."):
            label = self.next()

            if label.kind != "name":
                raise self.error("expected a label name", label)

            target = (target, label.value)

        self.expect_op("=")
        installed: dict[str, None] = {}
        self.collectors.append(installed)

        try:
            value = self.expr()
        finally:
            self.collectors.pop()

        # The code installed into a function is resolved through that
        # function's links, so the names it uses are links of the target too.
        self.extra.setdefault(token.value, {}).update(installed)
        return [target, value]

    def pairs(
        self,
        pair: Callable[[], list[Any]],
        first: bool = True,
    ) -> list[Any]:
        """Read ``pair`` items separated by commas, up to and including ``)``."""

        items: list[Any] = []

        if first and self.is_op(")"):
            raise self.error("expected at least one TARGET = VALUE")

        while True:
            items.extend(pair())

            if self.more():
                continue

            self.expect_op(")")
            return items

    def trial(self, token: Token) -> Any:
        self.expect_op("(")
        callee = self.global_function(self.next())
        call = ("call", callee, *self.call_args())
        items: list[Any] = []

        while self.more():
            items.extend(self.target_pair())

        self.expect_op(")")
        return ("trial", call, *items)

    # -- data literals -----------------------------------------------------

    def data(self) -> Any:
        token = self.next()

        if token.kind in ("int", "string"):
            return token.value

        if token.kind == "op" and token.value == "-":
            return -self.expect_int()

        if token.kind == "op" and token.value == "(":
            return self.parenthesized(self.data, tuple)

        if token.kind == "op" and token.value == "[":
            items = []
            more = not self.accept_op("]")

            while more:
                items.append(self.data())
                more = self.another()

            return tuple(items)

        if (
            token.kind == "name"
            and not token.quoted
            and token.value in ("true", "false", "none")
        ):
            return {"true": True, "false": False, "none": None}[token.value]

        raise self.error("expected a data literal", token)


def _joined(conditions: list[Any]) -> Any:
    """One condition for several lines, as ``and`` joins them."""

    *before, whole = conditions

    for one in reversed(before):
        whole = "if", one, whole, _FALSE

    return whole


def _describe(token: Token) -> str:
    if token.kind == "eof":
        return "end of text"

    if token.kind in ("newline", "indent", "dedent"):
        return token.kind

    return repr(token.value)


def _merge(
    base: State | None,
    entities: dict[EntityID, Any],
    used_by: dict[str, dict[str, None]],
    declared: dict[str, str],
    described: dict[str, list[tuple[str, Relation]]],
) -> State:
    """The state for the declarations, over ``base`` if there is one."""

    declared_ids = {EntityID(name) for name in declared}
    functions = {
        EntityID(name)
        for name, kind in declared.items()
        if kind == "fn"
    }
    values: dict[EntityID, Value] = {}

    if base is not None:
        stale = {
            entity
            for entity, value in base.values.items()
            if (relation := relation_of(value)) is not None
            and (
                relation.kind == LINKS_KIND and relation.roles.get(FUNCTION_ROLE) in functions
                or relation.kind == TYPE_KIND and relation.roles.get(TYPE_ROLE) in declared_ids
                or relation.kind == SIGNATURE_KIND and relation.roles.get(SIGNATURE_ROLE) in declared_ids
            )
        }

        for entity, value in base.values.items():
            if entity not in declared_ids and entity not in stale:
                values[entity] = value

    taken = set(values) | declared_ids

    for entity, content in entities.items():
        values[entity] = Value.create(entity, content)

    def add(stem: str, relation: Relation) -> None:
        entity = EntityID(stem)
        suffix = 0

        while entity in taken:
            suffix += 1
            entity = EntityID(f"{stem}.{suffix}")

        taken.add(entity)
        values[entity] = Value.create(entity, relation)

    for name, used in used_by.items():
        if used:
            add(f"{name}.links", Relation(
                LINKS_KIND,
                {
                    FUNCTION_ROLE: EntityID(name),
                    **{target: EntityID(target) for target in used},
                },
            ))

    for suffix_name, relations in described.items():
        for name, relation in relations:
            add(f"{name}.{suffix_name}", relation)

    ownership = {}

    if base is not None:
        ownership = {
            owner: tuple(child for child in children if child in values)
            for owner, children in base.ownership.items()
            if owner in values
        }

    return State.create(values, ownership)


class _Walk(_Builder):
    """Builds the graph form once more and keeps where each of its nodes was written."""

    def __init__(self, name: str, scope: Mapping[str, EntityID], written: Mapping[int, tuple[Any, Token]],
                 start: Token) -> None:
        super().__init__(EntityID(name), 0, scope)
        self.written = written
        self.here = start
        self.found: list[Token] = []  # in the order of the nodes

    def _allocate(self) -> EntityID:
        self.found.append(self.here)
        return super()._allocate()

    def expr(self, expr: Any) -> EntityID:
        outer = self.here
        self.here = self.written.get(id(expr), (None, outer))[1]

        try:
            return super().expr(expr)
        finally:
            self.here = outer


@dataclass(frozen=True)
class Source:
    """A program and where its parts were written. The state itself does not know the text."""

    state: State
    _written: Mapping[int, tuple[Any, Token]]
    _bodies: Mapping[str, tuple[Any, Token, Mapping[str, None]]]
    _firsts: Mapping[str, Token]
    again: tuple[SourceError, ...] = ()  # each ``let`` with a name that is taken: it fails when it runs
    _found: dict[str, list[Token]] = field(default_factory=dict)  # the places of each function that was asked for

    def token(self, function: EntityID, node: EntityID | None = None) -> Token | None:
        """Where a node of the loaded program starts, or the name of its function.

        A node that no text stands for, such as a part of ``x != y``, has the place of what it is in.
        For a cell it is where its first value starts.
        """

        name = function.value

        if name in self._firsts:
            return self._firsts[name]

        if name not in self._bodies:
            return None

        start = self._bodies[name][1]

        if node is None:
            return start

        if name not in self._found:
            self._found[name] = self._walked(name)

        # Nodes are numbered in the order in which they are built, after the last dot of their names.
        found, number = self._found[name], node.value.rpartition(".")[2]
        return found[int(number)] if number.isdecimal() and int(number) < len(found) else start

    def _walked(self, name: str) -> list[Token]:
        body, start, used = self._bodies[name]
        walk = _Walk(name, {one: EntityID(one) for one in used}, self._written, start)

        try:
            walk.expr(body)
        except RecursionError:
            return []

        return walk.found


def parse(text: str, base: State | None = None) -> State:
    """Read program text into an input-format state.

    The state holds the declared types, cells and functions, a links relation
    for each function that uses global names, and the names of types and the
    signatures and contracts of functions. With ``base`` (an input-format
    state), it also holds every entity of ``base`` that the text does not
    declare, except the links relations of functions the text declares, and
    names resolve against ``base`` too. Raises ``SourceError``.
    """

    wrong: list[SourceError] = []

    try:
        tokens = tokenize(text, wrong)
    except SourceError as error:
        raise together([*wrong, error]) from None

    return _read(tokens, wrong, base)[1]


def _read(tokens: list[Token], wrong: list[SourceError], base: State | None) -> tuple[_Parser, State]:
    """Read a program. ``wrong`` holds the errors of the tokens of this kind."""

    parser = None

    try:
        parser = _Parser(tokens, base)
        state = parser.run(base)
    except SourceError as error:
        if not wrong:
            raise

        raise together(_certain(tokens, wrong, [error, *error.others])) from None
    except RecursionError:
        if wrong:
            raise together(wrong) from None

        if parser is None or parser.pos >= len(tokens) or tokens[0].file is None:  # a text alone: the caller says it
            raise

        raise parser.error("the program is nested too deeply") from None

    if wrong:  # pragma: no cover - the grammar has no place for such a token
        raise together(wrong)

    return parser, state


def _certain(tokens: list[Token], wrong: list[SourceError], found: list[SourceError]) -> list[SourceError]:
    """The errors in the order of the text, without those that only follow from a wrong character.

    These are the parser's own error at the character, one at a name that it touches, as in ``f'x'``, those about names
    that may be declared in the part of a line that was left out, and one at a bracket at the left edge that may close
    one from such a part. The parser goes on after an error at the next line that starts at the left edge.
    """

    places: dict[tuple[str | None, int, int], int] = {}
    doubtful: set[int] = set()
    hidden: set[str] = set()  # messages about names in lines that start at the left edge
    edge = None
    left_out = None  # the file, as a tuple, if a part of this declaration was left out

    for index, token in enumerate(tokens):
        here = token.file, token.line, token.column

        if token.kind != "eof" or here not in places:  # the end of a text has the place of its last line
            places[here] = index  # an indent has the place of the token after it, which counts

        if token.column == 1:
            edge = token.line

            if token.kind == "name":
                left_out = None
            elif left_out == (token.file,) and token.kind == "op" and token.value in (")", "]", "}"):
                doubtful.add(index)

        if token.kind != "wrong":
            continue

        left_out = (token.file,)
        doubtful.add(index)
        names = NAME.findall(token.value)
        before = tokens[index - 1]  # the eof at the end, if the text begins with the character

        if before.kind == "name" and (before.line, before.column + len(before.value)) == (token.line, token.column):
            doubtful.add(index - 1)
            names.append("".join(NAME.findall(before.value + token.value)[:2]))  # "fo$o" may be meant as "foo"

        if token.line == edge:
            hidden.update(text.format(name) for name in map(repr, names) for text in (
                "unknown name {}", "unknown type {}", "cannot assign to {}: it is not a cell"))

    def place(one: SourceError) -> int:
        return places[one.file, one.line, one.column]

    return sorted([*wrong, *(one for one in found if place(one) not in doubtful and one.message not in hidden)], key=place)


def parse_files(files: Iterable[tuple[str, str]]) -> State:
    """Read one program from several texts, given with the names of their files.

    The texts share one global scope, and their order means nothing. Each text holds whole
    declarations. The state is that of one text with all of them and does not know the files.
    Raises ``SourceError`` with the name of the file.
    """

    return parse_source(files).state


def parse_source(files: Iterable[tuple[str, str]]) -> Source:
    """As ``parse_files``, and also where everything was written."""

    wrong: list[SourceError] = []
    parser, state = _read(tokenize_files(files, wrong), wrong, None)
    return Source(state, parser.written, parser.bodies, parser.firsts, tuple(parser.again))
