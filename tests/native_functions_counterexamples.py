"""Loops whose closed size is wrong at a0a1eaf, in the --unseen format of GH-274.

``pair`` stops at the shorter of two lengths; its size counts only one of them.
``carry`` returns a loop that starts from a value carried from step to step.
The last program only repeats a refusal, which the format requires.
"""
import runpy
from pathlib import Path

base = runpy.run_path(str(Path(__file__).with_name("native_functions_unseen.py")))
arg, lit, program, grown, loop = (base[n] for n in ("arg", "lit", "program", "grown", "loop"))
row, at, out = map(arg, ("row", "at", "out"))
advance, more = ("add", at, lit(1)), ("lt", at, ("len", row))

pair = ("row", "other", "at", "out"), (
    "if", more, ("if", ("lt", at, ("len", arg("other"))),
                 ("call", "pair", row, arg("other"), advance, ("concat", out, ("tuple", at))),
                 ("tuple", at, at, at, at)), out)
inner = loop("inner", ("row", "at", "out"), 1, [lit(7)])
carry = ("row", "at", "last", "out"), (
    "if", more, ("call", "carry", row, advance, ("item", row, at), ("concat", out, ("tuple", at))),
    ("tuple", ("call", "inner", row, lit(0), arg("last"))))


def pair_extent(_, args):
    a, b, start, old = args
    count = max(0, min(len(a), len(b)) - start)
    return grown(old, count, 1, 0) + (72 if start + count < len(a) else 0)


def carry_extent(name, args):
    if name == "inner":
        return grown(args[2], max(0, len(args[0]) - args[1]), 1, 0)
    items, start, last, old = args
    count = max(0, len(items) - start)
    return (24 + grown(items[-1] if count else last, len(items), 1, 0)
            + grown(old, count, 1, 0))


PROGRAMS = [
    {"entities": program(pair=pair), "functions": ("pair",), "extent": pair_extent,
     "cases": [("pair", ((1,) * a, (1,) * b, s, ())) for a in range(5) for b in range(5) for s in (0, 1)]},
    {"entities": program(inner=inner, carry=carry), "functions": ("inner", "carry"), "extent": carry_extent,
     "cases": [("carry", (items, 0, (), ())) for items in ((), ((),), ((), (1, 2)), ((), (1, 2, 3), 7), ((1,), ()))]},
    base["PROGRAMS"][-1],
]
