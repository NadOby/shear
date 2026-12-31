"""Line breaks for long lines of printed text (docs/syntax.md section 5)."""

from __future__ import annotations

from bisect import bisect_left

from .lexer import SourceError, tokenize


WIDTH = 100  # longer lines break
SMALL = 8  # a group with less inside stays closed: opening it gains almost nothing
DEEP = 76  # lines that start further right stay as they are


class _Line:
    """One line of text with the places of its groups and commas.

    A group is ``( )``, or ``[ ]`` around a list. The ``[ ]`` of an index is none.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self.close: dict[int, int] = {}  # the start and end of each group
        self.commas: dict[int, list[int]] = {}  # the commas directly inside each group
        opened: list[int | None] = []  # None for an index

        for token in tokenize(text):
            at = token.column - 1

            if token.kind != "op":
                continue

            if token.value == "[" and self.follows_a_value(at):
                opened.append(None)
            elif token.value in ("(", "["):
                opened.append(at)
                self.commas[at] = []
            elif token.value in (")", "]"):
                if (start := opened.pop()) is not None:
                    self.close[start] = at
            elif token.value == "," and opened and opened[-1] is not None:
                self.commas[opened[-1]].append(at)

        # The groups that may open, in the order of the text.
        self.groups = [at for at in self.commas if self.close[at] - at > SMALL]

    def follows_a_value(self, at: int) -> bool:
        """Whether the ``[`` here is an index, which stands directly after its value."""

        before = self.text[at - 1:at]
        return before.isalnum() or before in tuple('_`")]')

    def longest(self, start: int, end: int) -> int | None:
        """The longest group between two places."""

        found = []
        index = bisect_left(self.groups, start)

        # Groups inside other groups are shorter, so they are skipped.
        while index < len(self.groups) and self.close[self.groups[index]] < end:
            found.append(self.groups[index])
            index = bisect_left(self.groups, self.close[found[-1]], index)

        return max(found, key=lambda at: self.close[at] - at, default=None)

    def lines(self, indent: int) -> list[str]:
        """The text in lines, without recursion because data may be deep."""

        lines: list[str] = []
        todo = [(indent, len(self.text), indent, "")]  # start, end, indentation, what follows

        while todo:
            start, end, indent, after = todo.pop()
            size = indent + end - start + len(after)
            at = self.longest(start, end) if size > WIDTH and indent <= DEEP else None

            if at is None:
                lines.append(" " * indent + self.text[start:end] + after)
                continue

            # What stands left and right of the group is laid out in the same way.
            todo += [
                (self.close[at], end, indent, after),
                *reversed(self.inside(at, indent + 4)),
                (start, at + 1, indent, ""),
            ]

        return lines

    def inside(self, at: int, indent: int) -> list[tuple[int, int, int, str]]:
        """The pieces inside an open group: the parts of a list always have a line each."""

        start, end, commas = at + 1, self.close[at], self.commas[at]

        a_list = self.text[at] == "["

        if indent + end - start <= WIDTH and not a_list:
            return [(start, end, indent, "")]

        return [
            (low, high, indent, "," if high < end or a_list else "")
            for low, high in zip([start, *(comma + 2 for comma in commas)], [*commas, end])
        ]


def laid_out(text: str) -> str:
    """``text`` with its long lines broken inside parentheses and lists; they mean the same."""

    lines: list[str] = []

    for line in text.split("\n"):
        if len(line) <= WIDTH:
            lines.append(line)
            continue

        indent = len(line) - len(line.lstrip(" "))

        try:
            lines += _Line(line).lines(indent)
        except SourceError:  # a leaf that the syntax cannot write, or a comment
            lines.append(line)

    return "\n".join(lines)
