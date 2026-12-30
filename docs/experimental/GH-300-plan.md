# GH-300 Line breaks inside parentheses

Program text may break a line anywhere between `(` and its `)`. The printer does so for
long lines. The program does not change. The [executable acceptance](../../tests/test_line_breaks.py)
states the interface.

## Reading

- Between `(` and its `)` a line break means nothing, and neither do blank lines,
  comments and the indentation of the lines. Tabs stay errors.
- The last part of any list in parentheses may have a comma after it: arguments,
  parameters, fields and pairs as well as tuples, which already allow it.
- A `(` that is never closed is an error at that `(`.
- Statements still end at the end of a line outside parentheses. There is no
  continuation after an operator, inside `[ ]` alone or with a backslash.

## Printing

A line of at most 100 characters prints as before. In a longer one the printer opens
the longest group in parentheses, then the next longest, until each line fits or no group
is left:

    Slice:
        (
            ("EVAL", child(e.of, mode)),
            ("TUPLE", "slice"),
            ("END",),
        )

- The parts stand one level deeper, on one line if they fit there together, or else one
  for each line. The `)` is back at the indentation of the line that opened the group.
- A tuple with one part for each line has a comma after the last one. Nothing else gets
  a comma, so a single expression in parentheses stays one.
- A part that is still too long is opened by the same rule.
- A line without parentheses to open stays long. A group with less than 8 characters
  inside stays closed, and so does every group in a line that starts right of column 77.
  Otherwise the review showed very deep data growing with the square of its depth, and
  `f(x)` breaking into three lines without gain.

This holds for every line: statements, function lines, types and cells.

## Structure

The lexer drops line ends inside parentheses. A new module `shear/syntax/layout.py`
works on a finished line of text and its tokens, so the printer's rules for expressions
do not change.

## Acceptance

1. Text with breaks parses to the same state as text without, for each kind of list.
2. Errors have the right line and column, including an open parenthesis.
3. The printed layout is as above, at and around the limit.
4. Every corpus example and generated program prints with breaks to text that parses to
   the same code and prints the same again. With few exceptions its lines fit: each longer
   line has no group left to open.
5. All lanes and earlier acceptance suites pass. Golden records change only in the text of
   programs with longer lines.
