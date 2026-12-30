"""Line breaks for long lines of printed text (docs/syntax.md section 5)."""

from __future__ import annotations

from bisect import bisect_left

from .lexer import SourceError, tokenize


WIDTH = 100  # longer lines break
SMALL = 8  # a group with less inside stays closed: opening it gains almost nothing
DEEP = 76  # lines that start further right stay as they are


class _Line:
    """One line of text with the places of its parentheses and commas."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.close: dict[int, int] = {}  # each "(" and its ")"
        self.commas: dict[int, list[int]] = {}  # the commas directly inside each "("
        opened: list[int] = []

        for token in tokenize(text):
            at = token.column - 1

            if token.kind != "op":
                continue

            if token.value == "(":
                opened.append(at)
                self.commas[at] = []
            elif token.value == ")":
                self.close[opened.pop()] = at
            elif token.value == "," and opened:
                self.commas[opened[-1]].append(at)

        # The groups that may open, in the order of the text.
        self.groups = [at for at in self.commas if self.close[at] - at > SMALL]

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
        """The pieces between the parentheses of an open group."""

        start, end, commas = at + 1, self.close[at], self.commas[at]

        if indent + end - start <= WIDTH:
            return [(start, end, indent, "")]

        # A comma that ends the group ("(a,)") belongs to the part before it.
        ends = commas if commas and commas[-1] == end - 1 else [*commas, end]
        call = self.text[at - 1].isalnum() or self.text[at - 1] in "_`"  # f(a, b), not a tuple
        return [
            (low, high, indent, "," if high < end or commas and not call else "")
            for low, high in zip([start, *(comma + 2 for comma in commas)], ends)
        ]


def laid_out(text: str) -> str:
    """``text`` with its long lines broken inside parentheses; they mean the same."""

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
