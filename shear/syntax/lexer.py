"""Tokens of text syntax version 0 (docs/syntax.md section 2)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from typing import Any, Iterable

from . import hints


RESERVED = frozenset(
    "fn cell let if elif else true false none quote unquote literal function "
    "activate trial label raw ref code linksof apply len item slice "
    "inspect concat closure captures catch raise and or not".split()
)


class SourceError(ValueError):
    """The text is not a valid program; ``line`` and ``column`` are 1-based.

    ``file`` is the name of the file if the program was read from files. ``hint`` says what to write
    instead, if that is known. ``others`` are the errors of later declarations.
    """

    others: tuple["SourceError", ...] = ()

    def __init__(self, message: str, line: int = 1, column: int = 1, file: str | None = None,
                 hint: str | None = None) -> None:
        place = f"line {line}, column {column}: {message}"
        super().__init__(place if file is None else f"{file}: {place}")
        self.file = file
        self.message = message
        self.line = line
        self.column = column
        self.hint = hint

    def within(self, file: str) -> SourceError:
        return SourceError(self.message, self.line, self.column, file, self.hint)


@dataclass(frozen=True)
class Token:
    """One token. ``kind`` is name, int, string, op, newline, indent, dedent,
    eof or wrong, which is the rest of a line from a character that no token has; a backquoted name has ``quoted`` set and is never a keyword.
    """

    kind: str
    value: Any
    line: int
    column: int
    quoted: bool = False
    file: str | None = None


NAME = re.compile(r"[^\W\d]\w*")


_DECLARATION = re.compile(r"(?:fn|type|record|cell) ")


_INT = re.compile(r"\d+")


_STRING = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*"')


_OPS = ("==", "!=", "<=", ">=", "+=", "->", "-=", "..", "++", "(", ")", "[", "]", "{", "}", ",", ":", "=", "+", "-", "*", "<", ">", ".", "|", "?")


_CLOSING = {"(": ")", "[": "]", "{": "}"}


_NAME_ESCAPES = {"\\": "\\", "`": "`", "n": "\n", "r": "\r", "t": "\t"}


HALF = "an escape from \\ud800 to \\udfff is half of a character and needs its other half"


def _is_text(value: str) -> bool:
    """Whether every character is one. Half of a pair, such as ``\\ud800``, has no meaning alone."""

    return not any("\ud800" <= one <= "\udfff" for one in value)


def _scan_name(line: str, start: int, number: int) -> tuple[str, int]:
    """Read a backquoted name starting at ``line[start]``."""

    out: list[str] = []
    i = start + 1

    while i < len(line):
        char = line[i]

        if char == "`":
            if not out:
                raise SourceError("empty name", number, start + 1)

            # Two escapes can be the halves of one character, as in a string.
            name = "".join(out).encode("utf-16", "surrogatepass").decode("utf-16", "surrogatepass")

            if not _is_text(name):
                raise SourceError(HALF, number, start + 1)

            return name, i + 1

        if char == "\\":
            i += 1
            escape = line[i] if i < len(line) else ""

            if escape in _NAME_ESCAPES:
                out.append(_NAME_ESCAPES[escape])
            elif escape == "u" and re.fullmatch(r"[0-9a-fA-F]{4}", line[i + 1:i + 5]):
                out.append(chr(int(line[i + 1:i + 5], 16)))
                i += 4
            else:
                raise SourceError("invalid escape in name", number, i + 1)
        else:
            out.append(char)

        i += 1

    raise SourceError("unterminated name", number, start + 1)


def tokenize_files(files: Iterable[tuple[str, str]], wrong: list[SourceError] | None = None) -> list[Token]:
    """The tokens of several texts, given with their names. Each text keeps its eof token. ``wrong`` is as in ``tokenize``."""

    tokens: list[Token] = []

    for file, text in files:
        found: list[SourceError] | None = None if wrong is None else []

        try:
            tokens += (replace(token, file=file) for token in tokenize(text, found))
        except SourceError as error:
            raise together([*(wrong or ()), *(one.within(file) for one in (*(found or ()), error))]) from None
        except ValueError as error:  # a limit of the host, such as the number of digits
            raise ValueError(f"{file}: {error}") from None

        if found:
            wrong += (one.within(file) for one in found)

    return tokens


def together(errors: list[SourceError]) -> SourceError:
    """The first error, with the others."""

    errors[0].others = tuple(errors[1:])
    return errors[0]


def tokenize(text: str, wrong: list[SourceError] | None = None) -> list[Token]:
    """Split program text into tokens, with INDENT and DEDENT for blocks.

    Inside parentheses, brackets and braces the end of a line and the next indentation mean nothing.

    A character that no token has is an error. With a list ``wrong`` it goes there and the rest of its line is left
    out, so that the other lines can still be read.
    """

    tokens: list[Token] = []
    indents = [0]
    lines = text.split("\n")
    opened: list[Token] = []  # each "(", "[" or "{" that is not closed yet

    for number, raw_line in enumerate(lines, 1):
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        body = line.lstrip(" ")
        indent = len(line) - len(body)

        if not body.strip() or body.lstrip("\t ").startswith("#"):
            continue

        if body.startswith("\t"):
            raise SourceError("tabs are not allowed in indentation", number, indent + 1)

        if wrong and opened and _DECLARATION.match(line):  # what closes the brackets was left out
            opened.clear()
            tokens.append(Token("newline", None, number, 1))

        if opened:
            pass
        elif indent > indents[-1]:
            indents.append(indent)
            tokens.append(Token("indent", None, number, indent + 1))
        else:
            while indent < indents[-1]:
                indents.pop()
                tokens.append(Token("dedent", None, number, indent + 1))

            if indent != indents[-1]:
                raise SourceError("inconsistent indentation", number, indent + 1)

        pos = indent
        kept = len(opened)  # how many were opened before this line and are still open

        while pos < len(line):
            char = line[pos]
            column = pos + 1

            if char == " ":
                pos += 1
            elif char == "\t":
                raise SourceError("tabs are not allowed", number, column)
            elif char == "#":
                break
            elif char == '"':
                match = _STRING.match(line, pos)

                if match is None:
                    raise SourceError("unterminated or invalid string", number, column)

                try:
                    value = json.loads(match.group())
                except ValueError:
                    raise SourceError("invalid escape in string", number, column) from None

                if not _is_text(value):
                    raise SourceError(HALF, number, column)

                tokens.append(Token("string", value, number, column))
                pos = match.end()
            elif char == "`":
                name, pos = _scan_name(line, pos, number)
                tokens.append(Token("name", name, number, column, quoted=True))
            elif (match := NAME.match(line, pos)) is not None:
                tokens.append(Token("name", match.group(), number, column))
                pos = match.end()
            elif (match := _INT.match(line, pos)) is not None:
                pos = match.end()

                if pos < len(line) and (line[pos].isalnum() or line[pos] == "_"):
                    raise SourceError("invalid number", number, column)

                tokens.append(Token("int", int(match.group()), number, column))
            else:
                for op in _OPS:
                    if line.startswith(op, pos):
                        tokens.append(Token("op", op, number, column))

                        if op in _CLOSING:
                            opened.append(tokens[-1])
                        elif opened and op == _CLOSING[opened[-1].value]:
                            opened.pop()
                            kept = min(kept, len(opened))

                        pos += len(op)
                        break
                else:
                    error = SourceError(f"unexpected character {char!r}", number, column, hint=hints.CHARACTERS.get(char))

                    if wrong is None:
                        raise error

                    wrong.append(error)
                    tokens.append(Token("wrong", line[pos:], number, column))
                    del opened[kept:]  # what the line opened may be closed in the part that is left out
                    break

        if not opened:
            tokens.append(Token("newline", None, number, len(line) + 1))

    if opened and not wrong:  # the part that is left out may have closed it
        raise SourceError(f"{opened[-1].value!r} is never closed", opened[-1].line, opened[-1].column)

    last = len(lines)

    for _ in indents[1:]:
        tokens.append(Token("dedent", None, last, 1))

    tokens.append(Token("eof", None, last, 1))
    return tokens
