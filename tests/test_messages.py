"""GH-352: what the command says about first mistakes, and where (docs/syntax.md section 9)."""

import contextlib
import io
import json
import re
import sys
import time
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from shear import ContractRejected, EntityID, Runtime, contracts, facts
from shear.command import main
from shear.constraints import IsKind, Named, Rest
from shear.lang import LanguageError, load, run
from shear.problems import Problem, certain_failures, of_error, of_program
from shear.relations import relation_of
from shear.syntax import SourceError, hints, parse, parser
from shear.syntax.lexer import tokenize
from shear.syntax.parser import _Parser, parse_source

EVENT = "type Event =\n    Add(n: int)\n    Stop\n\n"

MOST = {"(": 6, "[": 6, "f(": 7, "a[": 5}  # frames of the host for each level
DOTTED = """\
record Pair(left: int, rest: int...)
fn g(x):
    x
fn `a.b.c`(p: Pair, n):
    let a = p.left + g(n) * p[1] - 2
    if a == n and not (
            g(a) != 3):
        p.rest[
            g(4)]
    elif n < 1:
        g(5) if a else g(
            6 + n)
    else:
        label(here, [a, ...n,
                     closure(x) captures(n): x < n])
"""
LATER = """\
type T =
    A(x: int)
    B
fn g(x):
    x
fn f(t: T, y: int):
    let c = y == 1 and 3 < y + 2
    let d = y
    match t:
        A:
            1 + t.x
        B:
            g(0)
"""
PLACES = (
    "let 5:5, sub 5:13, add 5:13, item 5:13, arg 5:13, lit 5:13, mul 5:22, call 5:22, arg 5:24, item 5:29, "
    "arg 5:29, lit 5:31, lit 5:36, if 6:5, if 6:8, eq 6:8, arg 6:8, arg 6:13, if 6:8, if 7:13, eq 7:13, call "
    "7:13, arg 7:15, lit 7:21, lit 7:13, lit 7:13, lit 6:8, lit 6:8, lit 6:8, item 8:9, slice 8:9, arg 8:9, "
    "lit 8:9, len 8:9, arg 8:9, call 9:13, lit 9:15, if 6:5, lt 10:10, arg 10:10, lit 10:14, if 11:9, arg "
    "11:17, call 11:9, lit 11:11, call 11:24, add 12:13, lit 12:13, arg 12:17, concat 14:21, concat 14:21, "
    "tuple 14:21, arg 14:22, arg 14:28, tuple 14:21, closure 15:22, lt 15:46, arg 15:46, arg 15:50")


def refused(text):
    """The place, the message and the hint of every error in a text."""
    try:
        parse(text)
    except SourceError as error:
        return [(one.line, one.column, one.message, one.hint) for one in (error, *error.others)]
    return []


class Hints(unittest.TestCase):

    def assertSays(self, text, line, column, message, hint):
        with self.subTest(text=text):
            found = refused(text)
            self.assertEqual([(line, column, message)], [one[:3] for one in found])
            self.assertIn(hint, found[0][3] or "")

    def test_words_of_other_languages(self):
        for word, rest, hint in (
            ("return", " a", "The last line of a block is its result"),
            ("for", " x in a:\n        x", "no loops"), ("while", " a:\n        1", "no loops"),
            ("print", "(a)", "SHEAR has no print"), ("match", " [a]:\n        1", "It takes one name"),
            ("None", "", "write 'none'"), ("str", "(a)", "into a text"),
        ):
            self.assertSays(f"fn f(a):\n    {word}{rest}\n", 2, 5, f"unknown name {word!r}", hint)
        self.assertSays("def f(a):\n    a\n", 1, 1,
                        "expected a 'type', 'record', 'cell' or 'fn' declaration, found 'def'", "fn NAME(PARAMETERS):")
        self.assertSays("import numbers\n", 1, 1,
                        "expected a 'type', 'record', 'cell' or 'fn' declaration, found 'import'", "command line")

    def test_a_call_of_a_result(self):
        for line, column, message in (
            ("mk(3)(2)", 10, "unexpected '('"), ("[mk(3)(2)]", 11, "expected ']'"), ("mk(mk(3)(2))", 13, "expected ')'"),
            ("[ref(mk)][0](2)", 17, "unexpected '('"), ("(ref(mk))(2)", 14, "unexpected '('"),
        ):
            self.assertSays(f"fn mk(n):\n    fn(x): x\n\nfn f():\n    {line}\n", 5, column, message, "'let f = VALUE'")
        for line in ("[1 (a)]", "1 (a)", '"x" (a)'):
            self.assertEqual(None, refused(f"fn f(a):\n    {line}\n")[0][3])
        self.assertSays("fn f(a, b):\n    [a[0](b)]\n", 2, 10, "expected ']'", "'let f = VALUE'")
        self.assertSays("fn f(a)(b):\n    a\n", 1, 8, "expected ':'", "one list of parameters")
        self.assertSays("fn f():\n    fn(a)(b): a\n", 2, 10, "expected ':'", "one list of parameters")
        for text in (hints.PARAMETERS, hints.NAMES["lambda"]):  # what the hint shows can be called
            shown = re.search("'(closure.*?)'", text)[1]
            line = shown.replace("PARAMETERS", "x").replace("NAMES", "a").replace("EXPRESSION", "x + a")
            state = load(parse(f"fn f(a):\n    {line}\n\nfn g():\n    let f2 = f(2)\n    f2(3)\n"))
            self.assertEqual(5, run(Runtime(state), EntityID("g")))

        for text in ("record P(a: int)(b: int)\n", "type T =\n    A(a: int)(b: int)\n", "cell c: int = (1) (2)\n"):
            self.assertNotIn("let f", refused(text)[0][3] or "")

    def test_outside_functions(self):
        for word in ("let", "const"):
            self.assertSays(f"{word} limit = 10\n", 1, 1,
                            f"expected a 'type', 'record', 'cell' or 'fn' declaration, found {word!r}", "'fn NAME(): VALUE'")

    def test_signs_and_statements_of_other_languages(self):
        for text, line, column, message, hint in (
            ("fn f(a) {\n    a\n}\n", 1, 9, "expected ':'", "without '{' and '}'"),
            ("fn f(a, b=2):\n    a\n", 1, 10, "expected ')'", "no default value"),
            ("fn f(a):\n    a || a\n", 2, 7, "unexpected '|'", "'or'"),
            ("fn f(a):\n    a[0] = 2\n", 2, 10, "unexpected '='", "A list with another item is a new one"),
            ("fn f(a):\n    let b: int = a\n    b\n", 2, 10, "expected '='", "a let has no type"),
            ("fn f(a):\n    if a = 1:\n        1\n    else:\n        2\n", 2, 10, "expected ':'", "'=='"),
            ("fn f(a):\n    if a:\n        1\n    else if a:\n        2\n", 4, 10, "expected ':'", "'elif'"),
            ("fn f(a):\n    1 if a\n", 2, 11, "expected 'else'", "A if CONDITION else B"),
            ("fn f(a):\n    let b = match a:\n        1\n", 2, 13, "unknown name 'match'", "not after '='"),
            ("fn f(a):\n    a.append(1)\n", 2, 7, "the type of 'a' is not known here", "[...LIST, ITEM]"),
            ("fn f(a):\n    a.length\n", 2, 7, "the type of 'a' is not known here",
             "give it a type where it comes from, such as a record in the line of a cell or on the function line. The length of"),
            ("fn f(a):\n    a.count + 1\n", 2, 7, "the type of 'a' is not known here", "give it a type"),
            ("fn f(a, b):\n    f(a, b=1)\n", 2, 11, "expected ')'", "go by their order"),
            ("fn f(a):\n    a.sorted()\n", 2, 7, "the type of 'a' is not known here", "no methods"),
            ("record R(x)\nfn f(a: R):\n    a.len()\n", 3, 7, "'R' has no field 'len'", "len(VALUE)"),
            ("record R(x)\nfn f(a: R):\n    a.y\n", 3, 7, "'R' has no field 'y'", ""),
        ):
            self.assertSays(text, line, column, message, hint)
        for text in ("cell c = 1\n", "fn f(a) = a\n", "cell c: int: 5\n", "record P(x: int = 1)\n",
                     "fn f(a):\n    with { requires = 1 }\n    a\n", "fn f(a):\n    closure(x) captures() = x\n",
                     "type T =\n    A(x)\nfn f(a: T):\n    match a:\n        A = 1\n"):
            with self.subTest(text=text):  # no hint is better than a wrong one
                self.assertIsNone(refused(text)[0][3])
        self.assertIsNone(refused("record R(x)\nfn f(a: R):\n    a.y\n")[0][3])
        self.assertIsNone(refused("fn f(a):\n    a b\n")[0][3])

    def test_every_word_has_its_hint(self):
        for word in set(hints.NAMES) - {"function"}:  # which is a word of SHEAR, with another error
            with self.subTest(word=word):
                found = refused(f"fn f(a):\n    {word}\n")
                self.assertEqual((f"unknown name {word!r}", hints.NAMES[word]), found[0][2:])

    def test_a_name_that_is_only_written_wrong_has_no_hint(self):
        self.assertEqual([(2, 5, "unknown name 'b'", None)], refused("fn f(a):\n    b\n"))
        self.assertEqual([(2, 5, "unknown name 'return'", None)], refused("fn f(a):\n    `return`\n"))
        self.assertEqual([], refused("fn f(print):\n    print\n"))

    def test_characters_of_other_languages(self):
        for text, column, hint in (("a / 2", 7, "no division"), ("a % 2", 7, "'a if a < b else remainder(a - b, b)'"), ("a && a", 7, "'and'"),
                                   ("!a", 5, "'not'"), ("'x'", 5, "double quotes"), ("a; a", 6, "own line")):
            self.assertSays(f"fn f(a):\n    {text}\n", 2, column, f"unexpected character {text[column - 5]!r}", hint)

    def test_a_wrong_character_hides_no_other_problem(self):
        percent = "unexpected character '%'"
        for text, wanted in (
            # What comes before it in the same function, and what other functions have.
            ("fn f(a: No):\n    a % 2\n\nfn g(a):\n    b\n", [(1, 9, "unknown type 'No'"), (2, 7, percent), (5, 5, "unknown name 'b'")]),
            # What comes after it may only follow from it.
            ("fn f(a):\n    let b = a % 2\n    b + c\n\nfn g(a):\n    a\n", [(2, 15, percent)]),
            # One for each line, and the line may open or close anything.
            ("fn f(a):\n    f(a % 2 % 3)\n    f([a,\n       a % 2])\n\nfn g(a):\n    b\n",
             [(2, 9, percent), (4, 10, percent), (7, 5, "unknown name 'b'")]),
            ("fn f(a):\n    f(a % 2)\n\nfn g(a):\n    b\n", [(2, 9, percent), (5, 5, "unknown name 'b'")]),
            ("type T =\n    % A\n\nfn g(a):\n    b\n", [(2, 5, percent)]),
            ("% a\nfn g(a):\n    b\n", [(1, 1, percent), (3, 5, "unknown name 'b'")]),
            ("fn g(a):\n    b\n%", [(2, 5, "unknown name 'b'"), (3, 1, percent)]),
            # A bracket that stays open hides no later declaration, and a name of a line that is left out is not unknown.
            ("fn f(n):\n    g([\n        'a',\n        'b'], n)\n\nfn g(a, n):\n    n\n\nfn h(a):\n    b\n",
             [(3, 9, "unexpected character \"'\""), (4, 9, "unexpected character \"'\""), (10, 5, "unknown name 'b'")]),
            ("fn f(a):\n    f([\n        a\n    ]) % 2\n    a\n\nfn g(a):\n    b\n", [(4, 8, percent), (8, 5, "unknown name 'b'")]),
            ("fn g(a):\n    f(a) + b\n\nfn %f(a):\n    a\n", [(4, 4, percent)]),
            ("fn g(a):\n    f(a)\n\n%fn f(a):\n    a\n\nfn h(a):\n    b\n", [(4, 1, percent), (8, 5, "unknown name 'b'")]),
            ("fn g(a: T):\n    a\n\ntype %T =\n    A\n", [(4, 6, percent)]),
            ("fn g(a):\n    c = a\n\ncell %c: int = 0\n", [(4, 6, percent)]),
            ("fn g(a):\n    foo(a)\n\nfn fo%o(a):\n    a\n", [(4, 6, percent)]),
            # What the line closed stays closed, also if it opened as much again.
            ("fn f(a):\n    f([a,\n       a]) + f([a % 2\n\ndef g(a):\n    a\n",
             [(3, 19, percent), (5, 1, "expected a 'type', 'record', 'cell' or 'fn' declaration, found 'def'")]),
            ("% a\nfn g(a):\n", [(1, 1, percent), (3, 1, "expected an indented block")]),
            # A name that the character touches belongs to it.
            ("fn f(a):\n    f'x'\n", [(2, 6, "unexpected character \"'\"")]),
            ("fn f(a):\n    b % 2\n", [(2, 5, "unknown name 'b'"), (2, 7, percent)]),
            # A bracket at the left edge may close one that was left out, and nothing else there does.
            ("fn f(a):\n    f(['x', [\n        1\n]])\n\nfn g(a):\n    b\n", [(2, 8, "unexpected character \"'\""), (7, 5, "unknown name 'b'")]),
            ("fn f(a):\n    a % {\n        a\n}\n\nfn g(a):\n    b\n", [(2, 7, percent), (7, 5, "unknown name 'b'")]),
            ("fn f(a):\n    f('x', (\n        1\n))\n", [(2, 7, "unexpected character \"'\"")]),
            ("fn f(a):\n    a % 2\n(a)\n", [(2, 7, percent), (3, 1, "expected a 'type', 'record', 'cell' or 'fn' declaration, found '('")]),
            ("fn f(a):\n    a % 2\n\"]\"\n", [(2, 7, percent), (3, 1, "expected a 'type', 'record', 'cell' or 'fn' declaration, found ']'")]),
            ("fn f(a):\n    a % 2\n\nfn g(a):\n    a\n]\n",
             [(2, 7, percent), (6, 1, "expected a 'type', 'record', 'cell' or 'fn' declaration, found ']'")]),
            # A bracket that is open in a later declaration.
            ("fn f(a):\n    a % 2\n\nfn g(a):\n    f((a\n\nfn h(a):\n    b\n",
             [(2, 7, percent), (7, 1, "expected ')'"), (8, 5, "unknown name 'b'")]),
            # Another error of a token ends the reading, with what was found before.
            ("fn f(a):\n    a % 2\n\nfn g(a):\n    \"x\n", [(2, 7, percent), (5, 5, "unterminated or invalid string")]),
        ):
            with self.subTest(text):
                self.assertEqual(wanted, [one[:3] for one in refused(text)])

    def test_a_wrong_character_in_one_of_several_files(self):
        with self.assertRaises(SourceError) as caught:
            parse_source([("one.sr", "fn f(a):\n    b\n"), ("two.sr", "fn g(a):\n    a % 2\n"), ("three.sr", "fn h(a):\n    c\n")])
        self.assertEqual([("one.sr", 2), ("two.sr", 2), ("three.sr", 2)],
                         [(one.file, one.line) for one in (caught.exception, *caught.exception.others)])
        for last, line in (("5\n", 1), ("]\n", 1), ("fn g(a):\n    \"\n", 2)):  # a file begins anew, also after an error that ends the reading
            with self.subTest(last), self.assertRaises(SourceError) as caught:
                parse_source([("one.sr", "fn f(a):\n    a % 2"), ("two.sr", last)])
            self.assertEqual([("one.sr", 2), ("two.sr", line)],
                             [(one.file, one.line) for one in (caught.exception, *caught.exception.others)])
        with self.assertRaises(SourceError) as caught:
            parse_source([("one.sr", "fn f(a):\n    a % 2\n    \"\n")])
        self.assertEqual([2, 3], [one.line for one in (caught.exception, *caught.exception.others)])

    def test_a_wrong_character_and_deep_nesting(self):
        percent, deep = "fn f(a):\n    a % 2\n", f"fn g(a):\n    {'(' * 6000}1{')' * 6000}\n"
        for text, line in ((percent + deep, 2), (deep + percent, 4)):
            self.assertEqual([(line, 7, "unexpected character '%'")], [one[:3] for one in refused(text)])

    def test_a_bracket_that_is_never_closed(self):
        self.assertEqual([(2, 6, "'(' is never closed")], [one[:3] for one in refused("fn f(a):\n    f(a,\nfn g(a):\n    a\n")])

    def test_many_open_brackets_take_little_time(self):
        began = time.process_time()
        with self.assertRaisesRegex(SourceError, "is never closed"):
            tokenize("fn f(a):\n    " + "[\n" * 40000)
        self.assertLess(time.process_time() - began, 5)  # it took 14 s when each line copied what is open

    def test_a_function_inside_a_function(self):
        for text, column, sign in (("fn g(b):\n        b", 8, "'('"), ("let g(b) = b", 10, "'='"), ("let rec g(b) = b", 13, "'='")):
            self.assertSays(f"fn f(a):\n    {text}\n    a\n", 2, column, f"expected {sign}", "Move it below this function")
        for text in ("let g 1", "let mut g = 1"):
            self.assertIsNone(refused(f"fn f(a):\n    {text}\n    a\n")[0][3])
        self.assertIsNone(refused("fn f(a):\n    fn[a]\n")[0][3])
        for hint in ("'closure(PARAMETERS) captures(NAMES): EXPRESSION'", "'fn(PARAMETERS): EXPRESSION' is code for activate"):
            self.assertSays("fn f(a):\n    let g = fn x: x\n    g(a)\n", 2, 16, "expected '('", hint)

    def test_a_function_value_with_a_block(self):
        self.assertSays("fn f(a):\n    let g = fn(b):\n        b\n    g(a)\n", 2, 19, "unexpected newline", "Move it below this function")

    def test_a_list_as_a_parameter(self):
        self.assertSays("fn f(a: int...) -> int:\n    1\n", 1, 12, "expected ')'", "record NAME(items: TYPE...)")
        self.assertSays("fn f(a: int..5) -> int:\n    1\n", 1, 12, "expected ')'", "'int in 0..5'")

    def test_a_let_at_the_end_of_a_block(self):
        self.assertSays("fn f(a):\n    if a:\n        let b = 1\n    else:\n        2\n", 3, 9, "a let must be followed by a statement",
                        "'let NAME = A if CONDITION else B'")

    def test_if_with_then(self):
        self.assertSays("fn f(a):\n    let b = if a then 1 else 2\n    b\n", 2, 13, "unexpected 'if'", "'A if CONDITION else B'")
        self.assertSays("fn f(a):\n    if a then 1 else 2\n", 2, 10, "expected ':'", "'A if CONDITION else B'")
        self.assertIsNone(refused("fn f(a):\n    (else)\n")[0][3])

    def test_the_functions_that_hints_show(self):
        text = ""
        for hint in (hints.CHARACTERS["%"], hints.CHARACTERS["/"], hints.NAMES["for"]):
            head, line = re.search(r"'(fn .*?:)' with the line '(.*?)'", hint).groups()
            text += f"{head}\n    {line}\n\n"
        runtime = Runtime(load(parse(text)))
        self.assertEqual(9, run(runtime, EntityID("add_all"), (2, 3, 4), 0, 0))
        for a in range(8):
            for b in (1, 2, 5):
                self.assertEqual((a % b, a // b), tuple(run(runtime, EntityID(name), a, b) for name in ("remainder", "divided")))

    def test_types_of_other_languages(self):
        for name, hint in (("list", "the type of a list is 'tuple'"), ("string", "'str'"), ("float", "whole numbers"),
                           ("u32", "'int in 0..255'"), ("Option", "TYPE | none"), ("dict", "list of pairs"), ("any", "leave the type out"), ("Event", "a program declares its own types"),
                           ("`list`", "a program declares its own types")):
            self.assertSays(f"fn f(a: {name}):\n    a\n", 1, 9, f"unknown type {name.strip('`')!r}", hint)
        for name in ("list[int]", "tuple[int]"):
            self.assertIn("record NAME(items: TYPE...)", refused(f"fn f(a: {name}):\n    a\n")[0][3])

    def test_match(self):
        case = EVENT + "fn f(e: Event):\n    match e:\n        Add(n):\n            n\n        Stop:\n            0\n"
        self.assertSays(case, 7, 12, "expected ':'", "'Add:'. Use the fields of e, such as e.n")
        self.assertSays(case.replace("Add(n):", "Add:").replace("   n\n", "   1\n").replace("Stop:", "Stop():"), 9, 13, "expected ':'",
                        "a case is only the name, 'Stop:'. Use the fields of e")
        for word, hint in (("case", "a case is only the name"), ("_", "'else:'")):
            self.assertSays(case.replace("Add(n)", word), 7, 9, f"'Event' has no shape {word!r}", hint)
        self.assertSays(case.replace("e: Event", "e"), 6, 11, "match needs a variant", "'e: TYPE'")

    def test_names(self):
        self.assertSays("fn f(a):\n    let b = 3\n    closure(x) captures(): x + b\n", 3, 32, "unknown name 'b'",
                        "Add b to its captures")
        self.assertSays("fn f(a):\n    closure(x) captures(a): closure(y) captures(): a\n", 2, 52, "unknown name 'a'",
                        "Add a to its captures")
        self.assertSays("fn f(a):\n    closure(x) captures(): closure(y) captures(): a\n", 2, 51, "unknown name 'a'",
                        "Add a to its captures")
        # A name that is gone when the closure ends was never one to capture.
        self.assertEqual([(7, 5, "unknown name 'd'", None)], refused(
            "fn f(a):\n    if a:\n        let d = 1\n        closure(x) captures(): x\n    else:\n        0\n    d\n"))
        self.assertSays("fn f(a):\n    let g = closure(x) captures(): x\n    c\n", 3, 5, "unknown name 'c'", "")
        self.assertSays("fn f(a):\n    closure(x): x + a\n", 2, 15, "expected 'captures' after closure parameters",
                        "captures(a)")
        self.assertSays("fn f(a):\n    a = 2\n", 2, 5, "cannot assign to 'a': only global cells can be assigned", "'let'")
        self.assertSays("fn f(a):\n    b = 2\n", 2, 5, "cannot assign to 'b': it is not a cell", "'let b = VALUE'")
        self.assertSays("fn f(a):\n    a.x\n", 2, 7, "the type of 'a' is not known here", "where it comes from")
        self.assertSays("fn f(a):\n    a < 1 < 2\n", 2, 11, "comparisons cannot be chained", "'and'")
        self.assertSays("fn f(a):\n    if a:\n        1\n", 2, 5, "an if needs an else part", "both ways")


class AllAtOnce(unittest.TestCase):

    def test_one_error_for_each_declaration(self):
        text = ("fn f(a):\n    return a\n    return a\n\ncell c: int = x\n\nfn good(a):\n    a\n\n"
                "fn g(a):\n    quote(nowhere(unquote(b)))\n\nwhat\n\nfn h(a):\n    f(a)\n    d\n")
        self.assertEqual([(2, 5), (5, 15), (11, 27), (13, 1), (17, 5)], [one[:2] for one in refused(text)])

    def test_later_errors_do_not_come_from_earlier_ones(self):
        for first in ("    closure(x) captures(): x + a\n", "    with { requires: b }\n    a\n",
                      "    activate(f = fn(x): quote(1))\n", "    quote(unquote(b))\n", "    (1, [a b])\n"):
            with self.subTest(first=first):
                found = refused(f"fn f(a):\n{first}\nfn g(a):\n    f(a)\n\nfn h(x):\n    a\n")
                self.assertEqual([2, 7 + first.count("\n")], [one[0] for one in found])

    def test_a_wrong_result_type_hides_no_other_error(self):
        text = "fn f(a):\n    return a\n\nfn g(a) -> list:\n    return a\n\nfn h(a):\n    g(a) + b\n"
        self.assertEqual([(2, 5), (4, 12), (8, 12)], [one[:2] for one in refused(text)])

    def test_many_errors_take_no_longer_than_many_functions(self):
        # The place to go on was searched from the start of the text each time: 8 seconds for 10,000.
        begun = time.process_time()
        self.assertEqual(4000, len(refused("fn f(a):\n    return a\n" * 4000)))
        self.assertLess(time.process_time() - begun, 20)

    def test_the_places_cost_no_depth(self):
        # Each level of nesting needs several frames of the host. One more frame refused programs that were accepted.
        frames = []

        class Deep(Exception):
            pass

        def depth(parser):
            frame, count = sys._getframe(), 0
            while frame is not None:
                frame, count = frame.f_back, count + 1
            frames.append(count)
            raise Deep

        for opened in ("(", "[", "f(", "a["):
            with self.subTest(opened=opened):
                frames.clear()
                for levels in (1, 11):
                    with mock.patch.object(_Parser, "builtin", lambda parser, token: depth(parser)):
                        with self.assertRaises(Deep):
                            parse(f"fn f(a):\n    {opened * levels}none{(']' if opened[-1] == '[' else ')') * levels}\n")
                self.assertEqual(MOST[opened], (frames[1] - frames[0]) // 10)

    def test_what_is_nested_too_deeply_hides_no_earlier_error(self):
        text = f"fn f(a):\n    b\n\nfn g(a):\n    {'(' * 6000}1{')' * 6000}\n"
        self.assertEqual([(2, 5, "unknown name 'b'", None)], refused(text))


class Places(unittest.TestCase):

    def test_every_node_has_the_place_of_its_text(self):
        text = (
            "cell c: int = 1\n\nfn g(x, y):\n    x\n\n"
            "fn f(a, b):\n"
            "    let d = g(a, [])\n"
            "    c = 7 + a * g(1, [])\n"
            "    let e = [a, ...b, c]\n"
            "    if a == 1 and b != 2:\n"
            "        quote(h(unquote(g(3, 4))))\n"
            "    else:\n"
            "        a[g(5, 6)] if not b else closure(x) captures(a): g(x, a)\n")
        source = parse_source([("one.sr", text)])
        state = load(source.state)
        f, lines = EntityID("f"), text.splitlines()
        starts = {"call": "g(", "read": "c", "quote": "quote(", "closure": "closure(", "let": "let ", "write": "c = "}
        seen = []
        for node in state.owned_children(f):
            relation, token = relation_of(state.values[node]), source.token(f, node)
            self.assertEqual("one.sr", token.file)
            kind = relation.kind if relation.kind in starts else None
            if kind is not None:
                seen.append(kind)
                self.assertTrue(lines[token.line - 1][token.column - 1:].startswith(starts[kind]), (kind, token))
        self.assertLessEqual(5, seen.count("call"))
        self.assertEqual(set(starts), set(seen))

    def test_the_place_of_each_node(self):
        """The kind, line and column of every node, in order. Read by hand against the text."""
        source = parse_source([("one.sr", DOTTED)])
        state, lines, f = load(source.state), DOTTED.splitlines(), EntityID("a.b.c")
        found = []
        for node in sorted(state.owned_children(f), key=lambda one: int(one.value.rpartition(".")[2])):
            token = source.token(f, node)
            found.append(f"{relation_of(state.values[node]).kind} {token.line}:{token.column}")
        self.assertEqual(PLACES.split(", "), found)

    def test_a_part_that_starts_later_than_what_it_is_in(self):
        source = parse_source([("one.sr", LATER)])
        state, f, found = load(source.state), EntityID("f"), {}
        for node in state.owned_children(f):
            token, relation = source.token(f, node), relation_of(state.values[node])
            found.setdefault((token.line, token.column), set()).add(relation.kind)
        for place, kind in {(7, 5): "let", (7, 24): "lt", (7, 28): "add", (8, 5): "let", (9, 5): "if",
                            (11, 13): "add", (11, 17): "item", (13, 13): "call"}.items():
            self.assertIn(kind, found.get(place, ()), place)

    def test_problems_come_in_the_order_of_the_text(self):
        text = "fn z(n: int) -> str:\n    n\n\nfn a(n: int) -> str:\n    n\n"
        source = parse_source([("a.sr", text + "\nfn y(n):\n    z()\n\nfn b(n):\n    a()\n")])
        self.assertEqual([2, 5, 8, 11], [one.line for one in of_program(["a.sr"], source, load(source.state))])
        files = [("b.sr", "fn b(n):\n    a()\n"), ("a.sr", "fn z(n):\n    n\nfn a(n):\n    z()\n")]
        source = parse_source(files)
        self.assertEqual([("a.sr", 4), ("b.sr", 2)], [
            (one.file, one.line) for one in of_program(["b.sr", "a.sr"], source, load(source.state))])
        source = parse_source([("a.sr", text + "\nfn y(n):\n    z()\n\nfn b(n):\n    a()\n")])
        self.assertEqual([8, 11], [one.line for one in certain_failures(["a.sr"], source, load(source.state))])

    def test_many_problems_in_one_function(self):
        # The places of a function are found once, and not for each problem: 19 seconds for 800.
        text = "fn g(x):\n    x\n\nfn f(a):\n" + "    g()\n" * 800
        source = parse_source([("a.sr", text)])
        state, begun = load(source.state), time.process_time()
        with mock.patch.object(parser, "_Walk", wraps=parser._Walk) as walks:
            found = certain_failures(["a.sr"], source, state)
        self.assertEqual([*range(5, 805)], [one.line for one in found])
        self.assertEqual(1, walks.call_count)

    def test_equal_parts_have_their_own_places(self):
        source = parse_source([("one.sr", "fn g(x):\n    x\n\nfn f(a):\n    [g(a), g(a),\n     [], g([])]\n")])
        state, f = load(source.state), EntityID("f")
        tokens = [source.token(f, node) for node in state.owned_children(f)]
        self.assertEqual([(5, 5), (5, 6), (5, 8), (5, 12), (5, 14), (6, 6), (6, 10), (6, 12)],
                         [(one.line, one.column) for one in tokens])

    def test_a_refusal_without_a_place(self):
        source = parse_source([("one.sr", "fn f() -> str:\n    1\n")])
        with self.assertRaises(ContractRejected) as caught:
            Runtime(load(source.state))
        says = "f promises str and returns 1"
        for other, text in ((source, f"one.sr: line 2, column 5: {says}"), (None, f"a.sr + b.sr: {says} (at f/0.0)"),
                            (parse_source([("one.sr", "")]), f"a.sr + b.sr: {says}")):
            self.assertEqual([text], [*map(str, of_error(["a.sr", "b.sr"], caught.exception, other))])

    def test_what_is_known_about_a_text_does_not_change(self):
        for one, name in ((parse_source([("one.sr", "")]), "state"), (Problem("odd"), "message"),
                          (contracts.WrongItem("; item [0] is missing"), "text")):
            with self.assertRaises(FrozenInstanceError):
                setattr(one, name, None)

    def test_too_deep_for_a_place(self):
        source = parse_source([("one.sr", "fn f():\n    1\n")])
        with mock.patch.object(parser._Walk, "expr", side_effect=RecursionError):
            self.assertEqual(1, source.token(EntityID("f"), EntityID("f/0.0")).line)

    def test_an_item_that_the_search_gives_up_on(self):
        state = parse("record Numbers(items: int...)\n")
        failing = Rest(0, IsKind("int"))  # the search gave up on the whole, and then finds nothing wrong in the items
        with (mock.patch.object(facts, "judge", return_value=facts.SATISFIED),
              mock.patch.object(facts, "failing", return_value=failing)):
            self.assertIsNone(contracts._wrong_item(
                facts.value(("a",)), Named(EntityID("Numbers")), facts.Types(state)))

    def test_how_many_parts_are_looked_at(self):
        for value, count in ((7, 1), ((1, (2, 3)), 5)):
            self.assertEqual([count, count, count - 1, 0], [contracts._parts(value, most) for most in (99, count, count - 1, 0)])

    def test_what_has_no_place(self):
        source = parse_source([("one.sr", "fn f(a):\n    a\n")])
        self.assertIsNone(source.token(EntityID("g")))
        f = EntityID("f")
        for node in (None, EntityID("f/0.9"), EntityID("other")):
            self.assertEqual((1, 4), (source.token(f, node).line, source.token(f, node).column))


class Check(unittest.TestCase):

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def run_(self, *arguments, **texts):
        for name, text in texts.items():
            (self.directory / f"{name}.sr").write_text(text, encoding="utf-8")
        paths = [str(self.directory / f"{name}.sr") for name in texts]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([arguments[0], *arguments[1:2], *paths] if arguments[:1] == ("--check",) else [*paths, *arguments])
        return status, *(one.getvalue().replace(f"{self.directory}/", "") for one in (out, err))

    def assertSays(self, text, *lines, status=1):
        with self.subTest(text=text):
            got, out, err = self.run_("--check", a=text)
            self.assertEqual((status, ""), (got, out))
            self.assertEqual([*lines], [line for line in err.splitlines() if not line.startswith("    hint: ")])

    def test_a_program_without_problems(self):
        self.assertEqual((0, "a.sr: no problems\n", ""), self.run_("--check", a="fn f(a: int) -> int:\n    a\n"))
        self.assertEqual((0, "[]\n", ""), self.run_("--check", "--json", a="fn f(a: int) -> int:\n    a\n"))
        self.assertEqual((0, "a.sr + b.sr: no problems\n", ""), self.run_("--check", a="", b=""))

    def test_refused_contracts_name_file_line_and_column(self):
        self.assertSays(
            "fn take(n: int in 0..) -> int:\n    n\n\nfn f(a: int) -> str:\n    take(a)\n\nfn g() -> int:\n    take(-1)\n",
            "a.sr: line 5, column 5: f promises str and returns int",
            "a.sr: line 5, column 10: n of take needs int in 0.. and gets int",
            "a.sr: line 8, column 10: n of take needs int in 0.. and gets -1")
        status, _, err = self.run_("--check", b="fn g(a) -> int:\n    f(a)\n", a="fn f(n: int) -> int:\n    n\n")
        self.assertEqual(1, status)
        self.assertTrue(err.startswith("b.sr: line 2, column 7: n of f needs int and gets anything\n    hint: nothing says"), err)

    def test_a_refusal_before_a_run_is_in_the_order_of_the_text(self):
        text = "fn z(n: int) -> str:\n    n\n\nfn a(n: int) -> str:\n    n\n"
        self.assertEqual((1, "", "a.sr: line 2, column 5: z promises str and returns int\n"
                          "a.sr: line 5, column 5: a promises str and returns int\n"), self.run_("a", "1", a=text))

    def test_what_is_wrong_and_what_is_not_proven(self):
        unsure = self.run_("--check", a="fn f(n: int in 0..) -> int:\n    n\n\nfn g(a: int) -> int:\n    f(a)\n")[2]
        self.assertIn("    hint: this is not proven, but it may still be true.", unsure)
        promised = self.run_("--check", a="fn g(a: int) -> int in 0..:\n    a\n")[2]
        self.assertIn("    hint: this is not proven", promised)
        self.assertNotIn("hint", self.run_("--check", a="fn g() -> int in 0..:\n    0 - 1\n")[2])

    def test_an_if_inside_an_argument(self):
        text = ("fn g(n: int in 0..) -> int:\n    n\n\nfn f(a: int in 0.., b: int in 0..) -> int:\n"
                "    g(a - b if b <= a else 0)\n")
        self.assertIn("it can help to put it around the whole call", self.run_("--check", a=text)[2])
        self.assertIn("it can help to put it around the whole call", self.run_("f", "1", "2", a=text)[2])
        text = text.replace("n: int in 0..", "n: true").replace("-> int:\n    n", "-> bool:\n    n").replace("-> int:", "-> bool:")
        for other in ("a != b", "a >= b", "not a < b", "a < b and b < 3", "a < b or b < 3"):  # are an if in the graph
            _, _, err = self.run_("--check", a=text.replace("a - b if b <= a else 0", other))
            self.assertIn("n of g needs true and gets ", err)
            self.assertIn("this is not proven, but", err)
            self.assertNotIn("around the whole call", err)

    def test_which_item_breaks_the_type(self):
        head = "record Run(value: str, count: int in 1..)\nrecord Runs(items: Run...)\n\nfn f(a: int) -> Runs:\n    "
        place = "a.sr: line 5, column 5: f promises Runs and returns tuple; "
        for body, says in (
            ('[["a", 1], ["b", 0]]', 'item [1] is ("b", ...), not Run; item [1][1] is 0, not int in 1..'),
            ('[["a", 1], 3, 4]', "item [1] is 3, not Run"),
            ('[["a", 1], ["b"]]', 'item [1] is ("b",), not Run; item [1][1] is missing'),
            ('[["a", a]]', 'item [0] needs Run and gets ("a", ...); item [0][1] needs int in 1.. and gets int'),
        ):
            self.assertSays(head + body + "\n", place + says)
        self.assertSays("record Numbers(items: int...)\n\nfn f(a: Numbers) -> Numbers:\n    [...a, \"x\"]\n",
                        'a.sr: line 4, column 5: f promises Numbers and returns tuple; an item needs int and gets "x" | int')
        two = head.partition("fn f")[0] + "fn g(r: Runs) -> int:\n    1\n\n"
        for other in ("int | Runs", "Runs | int"):  # the checker cannot say which of them it is
            _, _, err = self.run_("--check", a=two + f"fn f(a: {other}) -> int:\n    g(a)\n")
            self.assertIn("r of g needs Runs and gets", err)
            self.assertNotIn("item [", err)
        # Two lists are possible, and each breaks the type in its own way.
        _, _, err = self.run_("--check", a=two + 'fn f(c: bool) -> int:\n    let t = ["x"] if c else [["a", 1]]\n    g(t)\n')
        self.assertIn("r of g needs Runs and gets", err)
        self.assertNotIn("item [", err)
        # The entrance knows the value, so it says the same.
        status, _, err = self.run_("g", '[["a", 1], ["b", 0]]', a=head.replace("f(a: int) -> Runs", "g(a: Runs)") + "a\n")
        self.assertEqual(3, status)
        self.assertIn('gets tuple; item [1] is tuple, not Run; item [1][1] is 0, not int in 1..', err)

    def test_which_item_breaks_a_shape(self):
        head = ("type Event =\n    In(n: int in 0..)\n    Out(who: str, n?: int)\n    Stop\n\ntype Other = Event | int\n\n"
                "record Events(items: Event...)\n\n")
        for given, says in (
            ('[["in", -1]]', "item [0] is tuple, not Event; item [0][1] is -1, not int in 0.."),
            ('[["in", 1], ["in"]]', "item [1] is tuple, not Event; item [1][1] is missing"),
            ('[["in", 1, 2]]', "item [0] is tuple, not Event; item [0][2] is too much"),
            ('[["out", "x", "y"]]', 'item [0] is tuple, not Event; item [0][2] is "y", not int'),
            ('[["out", 1]]', "item [0] is tuple, not Event; item [0][1] is 1, not str"),
            ('[["out", 1, 2]]', "item [0] is tuple, not Event; item [0][1] is 1, not str"),
            ('[["out", "x", 1, 2]]', "item [0] is tuple, not Event; item [0][3] is too much"),
            ('[["stop", 1]]', "item [0] is tuple, not Event; item [0][1] is too much"),
            ('[["other", 1]]', 'item [0] is tuple, not Event; item [0][0] is "other", not "in" | "out" | "stop"'),
            ("[[]]", "item [0] is tuple, not Event"),
            ("[7]", "item [0] is 7, not Event"),
        ):
            with self.subTest(given):
                status, _, err = self.run_("f", given, a=head + "fn f(events: Events):\n    events\n")
                self.assertEqual((3, f"f failed: events of f needs Events and gets tuple; {says} (at f/0.0)\n"), (status, err))
        for given, says in (('["in", -3]', "; item [1] is -3, not int in 0.."),
                            ('["In", 3]', '; item [0] is "In", not "in" | "out" | "stop"'), ("[]", "")):
            _, _, err = self.run_("f", given, a=head + "fn f(other: Other):\n    other\n")
            self.assertEqual(f"f failed: other of f needs Other and gets tuple{says} (at f/0.0)\n", err)
        # A record beside the shapes allows any first item, so nothing is said about names.
        _, _, err = self.run_("f", '["a", "b"]', a=head + "record Two(a: int, b: int)\n\nfn f(x: Event | Two):\n    x\n")
        self.assertIn("needs Two | Event and gets tuple (at", err)
        _, _, err = self.run_("--check", a=head + "fn f(n: int) -> Event:\n    In(n)\n")
        self.assertIn('f promises Event and returns ("in", ...); item [1] needs int in 0.. and gets int\n', err)

    def test_which_shape_is_meant(self):
        """Nothing is said about an item that another shape would allow."""
        head = ("type S =\n    In(n: int)\n\ntype Q =\n    In(n: str, m: int)\n\nrecord P(a: int, kind: true)\n\n"
                "record R(kind: true, a: int, b: int)\n\nrecord T(a: str, b: str)\n\nrecord N(a: int, b: str)\n\n")
        for wanted, given, says in (
            ("S | Q", '["in", true]', ""), ("S | Q", '["in", 1, 2, 3]', ""),  # two shapes with one name
            ("S | int", '["in", true]', "; item [1] is true, not int"),  # written at the parameter
            ("P | none", '[1, 2]', "; item [1] is 2, not true"),  # only one of them is a list
            ("P | R", '[1, 2]', ""), ("P | R", '[3, true, 5]', ""),  # the name of a shape stands first
            ("P | R | S", '[true, "x", 1]', '; item [1] is "x", not int'),
            ("S | T", '["in", true]', ""), ("S | T", '["in", 1, 2]', ""),  # a list without a name fits as well
            ("S | N", '["in", true]', "; item [1] is true, not int"),  # this one does not
            ("tuple | R | int", "none", ""), ("int | bool", "[1]", ""),
        ):
            with self.subTest(wanted=wanted, given=given):
                status, _, err = self.run_("f", given, a=head + f"fn f(a: {wanted}) -> int:\n    1\n")
                self.assertEqual(3, status, err)
                self.assertTrue(err.endswith(f"and gets {'none' if given == 'none' else 'tuple'}{says} (at f/0.0)\n"), err)
        # The first item may name a shape, or not.
        _, _, err = self.run_("--check", a=head + "fn f(c: str) -> S | R:\n    [c, 1]\n")
        self.assertIn(" and returns tuple\n", err)
        _, _, err = self.run_("--check", a=head + 'fn f(c: bool | str) -> S | T:\n    ["in", c]\n')
        self.assertNotIn("inspect", err)  # an int would not be right here, and it cannot be one

    def test_three_lists_inside_each_other(self):
        head = "record One(n: int)\nrecord Two(a: One)\nrecord Three(a: Two)\nrecord Four(a: Three)\n\n"
        step = "; item [0] is tuple, not {}"
        for name, given, says in (
            ("Three", '[[["x"]]]', step.format("Two") + '; item [0][0][0] is "x", not int'),
            ("Four", '[[[["x"]]]]', step.format("Three") + '; item [0][0][0][0] is "x", not int'),
        ):
            _, _, err = self.run_("f", given, a=f"{head}fn f(a: {name}):\n    a\n")
            self.assertEqual(f"f failed: a of f needs {name} and gets tuple{says} (at f/0.0)\n", err)

    def test_a_mistake_far_inside(self):
        head = "type Links =\n    End\n    Link(value: int, rest: Links)\n\n"
        given = '["link", "x", ["end"]]'
        for depth, place in (
            (0, ""), (1, "; item [2] is tuple, not Links"), (2, "; item [2] is tuple, not Links"),
            (7, "; item [2] is tuple, not Links"), (8, "; item [2] is tuple, not Links"),
        ):
            value = given
            for _ in range(depth):
                value = f'["link", 1, {value}]'
            where = "[2]" * depth + "[1]" if depth < 8 else "[2][2][2]...[2][2][1], 9 lists deep,"
            _, _, err = self.run_("f", value, a=head + "fn f(a: Links):\n    a\n")
            self.assertEqual(f'f failed: a of f needs Links and gets tuple{place}; item {where} is "x", not int (at f/0.0)\n', err)
        # Each step looks at all that is inside. So in large data it ends after three steps, and says no more.
        value, judged = ("link", "x", ("end",)), []
        for _ in range(1000):
            value = "link", 1, value
        state = load(parse(head + "fn f(a: Links):\n    a\n"))
        with mock.patch.object(facts, "failing", side_effect=lambda *args, real=facts.failing: judged.append(1) or real(*args)):
            with self.assertRaisesRegex(LanguageError, r"; item \[2\]\[2\]\[2\] is tuple, not Links \(at"):
                run(Runtime(state), EntityID("f"), value)
        self.assertLess(len(judged), 10)

    def test_where_an_item_stands(self):
        for path, says in (
            ((1,), "item [1]"), ((1, 0), "item [1][0]"), ((None,), "an item"), ((None, 2), "item [2] of an item"),
            ((0, None), "an item of item [0]"), ((None, None), "an item of an item"),
            ((3, None, 1, 2), "item [1][2] of an item of item [3]"),
        ):
            self.assertEqual(says, contracts._place_text(path))

    def test_what_is_for_people_makes_no_failure_different(self):
        f = EntityID("f")
        one = contracts.Failure("requires", f, (f, f), facts.VIOLATED, "caller", item=contracts.WrongItem("; item [0] is missing"))
        self.assertEqual(one, contracts.Failure("requires", f, (f, f), facts.VIOLATED, "caller"))

    def test_an_item_of_several_kinds(self):
        head = "record L(a: int, b: int)\nrecord Ls(items: L...)\nrecord Ns(items: int...)\n\n"
        for line, body, hint in (
            ("c: int | str) -> L", "L(1, c)", "the item may also be str. Ask before this place: 'if inspect(c)[0] == \"int\":'\n"),
            ("c: int | none) -> Ls", "[[1, 2], [c, 1]]", "the item may also be none. Ask before this place: 'if c == none:', and"),
            ("c: int | str) -> L", "let t = [1, c]\n    t",
             "the item may also be str. Ask before this place: 'if inspect(NAME)[0] == \"int\":'. Give the list and the item names with"
             " 'let' first\n"),
            ("c: int | str) -> L", "[1, c if c == 1 else c]", "'if inspect(NAME)[0] == \"int\":'. Give it a name with 'let' first\n"),
            ("c: int | str, n: int in 0..1) -> Ls", "[[c, 1]][0:n]", "this is not proven"),
            ("c: int | str) -> Ls", "let t = [[1, 2], [c, 1]]\n    t", "the item may also be str. Ask before this place: 'if inspect(NAME)"),
            ("t: tuple, c: int) -> Ns", "[c, ...t]", "this is not proven"),  # one test says nothing about the other items
        ):
            with self.subTest(body):
                _, _, err = self.run_("--check", a=f"{head}fn f({line}:\n    {body}\n")
                self.assertIn("    hint: ", err)
                self.assertIn(hint, err.partition("    hint: ")[2])

    def test_a_value_of_several_kinds(self):
        text = "fn g(n: {}) -> int:\n    1\n\nfn h(a: int) -> {}:\n    1\n\nfn f(c: {}) -> int:\n    g({})\n"
        for wanted, given, says in (
            ("int", "int | str", "str. Ask before this place: 'if inspect(c)[0] == \"int\":'"),
            ("int in 0..", "int in 0.. | str | none", "none or str. Ask before this place: 'if inspect(c)[0] == \"int\":'"),
            ("str", "int | str", "int. Ask before this place: 'if inspect(c)[0] == \"str\":'"),
            ("int", "int | none", "none. Ask before this place: 'if c == none:', and use it after 'else:'"),
        ):
            with self.subTest(given):
                program = text.format(wanted, given, given, "c")
                self.assertIn(f"    hint: this value may also be {says}\n", self.run_("--check", a=program)[2])
                test = says.split("'")[1]  # following the hint is enough
                one, other = ("1", "g(c)") if "none:" in test else ("g(c)", "1")
                self.assertEqual((0, ""), self.run_("--check", a=program[:program.rindex("    g(c)")]
                                                    + f"    {test}\n        {one}\n    else:\n        {other}\n")[::2])
        quoted = text.replace("c: {}", "`a b`: {}").format("int", "int", "int | none", "`a b`")
        self.assertIn("'if `a b` == none:'", self.run_("--check", a=quoted)[2])
        unknown = "fn g(n: int) -> int:\n    1\n\nfn f(a) -> int:\n    if a == none:\n        0\n    else:\n        g(a)\n"
        self.assertIn("this value may also be something else. Ask", self.run_("--check", a=unknown)[2])
        err = self.run_("--check", a=text.format("int", "int | str", "int", "h(c)"))[2]
        self.assertIn("'if inspect(NAME)[0] == \"int\":'. Give it a name with 'let' first\n", err)
        self.assertIn("returns none | int\n    hint: this value may also be none.", self.run_(
            "--check", a="fn f(c: int | none) -> int:\n    c\n")[2])
        for wanted, given in (("int | bool", "int | bool | str"), ("int in 0..", "int")):  # no single test decides it
            self.assertIn("hint: this is not proven", self.run_("--check", a=text.format(wanted, given, given, "c"))[2])

    def test_a_called_function_without_a_result_type(self):
        text = "record R(items: int...)\n\nfn f(a: R) -> R:\n    g(a, [])\n\nfn g(a, b){}:\n    b\n"
        _, _, err = self.run_("--check", a=text.format(""))
        self.assertIn("a.sr: line 4, column 5: f promises R and returns anything\n    hint: g does not say what it gives. ", err)
        # Following the hint is enough.
        self.assertEqual((0, ""), self.run_("--check", a=text.replace("g(a, b)", "g(a: R, b: R)").format(" -> R"))[::2])
        self.assertIn("Leave out '-> TYPE' here too, or write it where g is declared", err)
        self.assertEqual((0, ""), self.run_("--check", a=text.format("").replace(" -> R", ""))[::2])
        # An argument has no type here that could be left out.
        _, _, err = self.run_("--check", a="fn h(n: int) -> int:\n    n\n\nfn g(a):\n    a\n\nfn f(a):\n    h(g(a))\n")
        self.assertIn("hint: g does not say what it gives. ", err)
        self.assertIn("Write '-> TYPE' where g is declared", err)
        # It is not about a result that comes from elsewhere.
        _, _, err = self.run_("--check", a="fn f(a) -> int:\n    a\n")
        self.assertIn("hint: nothing says what this value is", err)

    def test_lists_with_plus(self):
        for sides in ("[a] + f(a)", "f(a) + [a]", "a + [1]", "[...a, 1] + a", "[] + a"):
            with self.subTest(sides):
                status, _, err = self.run_("--check", a=f"fn f(a):\n    {sides}\n")
                self.assertEqual(1, status)
                self.assertEqual("a.sr: line 2, column 5: '+' gets a list in f\n"
                                 "    hint: '+' is for numbers. Write [x, y, ...REST] instead of [x, y] + REST\n", err)
        for fine in ("len([a]) + 1", "a - 1", "[a + 1]", "a + 1"):
            self.assertEqual((0, ""), self.run_("--check", a=f"fn f(a):\n    {fine}\n")[::2])

    def test_a_wrong_number_of_arguments_without_types(self):
        text = "fn scan(items, i, total):\n    total\n\nfn none_of():\n    1\n\nfn f(a):\n    scan(a, [], scan(a, 1)) + none_of(2)\n"
        wrong = (
            "a.sr: line 8, column 17: scan takes 3 argument(s) and gets 2 in f\n"
            "    hint: its parameters are items, i, total. This fails if it runs, unless the program replaces scan before\n"
            "a.sr: line 8, column 31: none_of takes 0 argument(s) and gets 1 in f\n"
            "    hint: it has no parameters. This fails if it runs, unless the program replaces none_of before\n")
        self.assertEqual((1, "", wrong), self.run_("--check", a=text))
        # The program is not refused: it may never get there.
        self.assertEqual((0, "1\n", wrong), self.run_("none_of", a=text))
        self.assertEqual((0, "fn f(a)\nfn none_of()\nfn scan(items, i, total)\n", wrong), self.run_(a=text))

    def test_a_wrong_number_of_arguments_with_types_is_said_once(self):
        text = "fn f(n: int) -> int:\n    n\n\nfn g() -> int:\n    f(1, 2)\n"
        _, _, err = self.run_("--check", a=text)
        self.assertEqual(1, err.count("argument(s)"), err)
        self.assertIn("hint: its parameters are n", err)
        status, _, said = self.run_("g", a=text)
        self.assertEqual((1, err), (status, said))

    def test_a_let_name_that_is_taken(self):
        again = "let name 'a' is already in scope"
        self.assertSays("fn f():\n    let a = 1\n    let a = 2\n    a\n", f"a.sr: line 3, column 9: {again}")
        self.assertSays("fn f(a):\n    let a = 2\n    a\n", f"a.sr: line 2, column 9: {again}")
        self.assertSays("fn f(c):\n    let a = 1\n    if c:\n        let a = 2\n        a\n    else:\n        a\n",
                        f"a.sr: line 4, column 13: {again}")
        for text in ("fn f(c):\n    if c:\n        let a = 1\n        a\n    else:\n        let a = 2\n        a\n",
                     "fn f(c):\n    if c:\n        let a = 1\n        a\n    else:\n        0\n    let a = 2\n    a\n",
                     "fn f(c):\n    let a = 1\n    a\n\nfn g(c):\n    let a = 1\n    a\n"):
            with self.subTest(text=text):
                self.assertEqual((0, "a.sr: no problems\n", ""), self.run_("--check", a=text))
                self.assertEqual(0, self.run_("f", "true", a=text)[0])
        self.assertEqual(3, self.run_("f", "1", a="fn f(a):\n    let a = 2\n    a\n")[0])

    def test_all_problems_as_data(self):
        status, out, err = self.run_("--check", "--json", a="fn f(a):\n    return a\n", b="fn g(x: No):\n    y\n")
        self.assertTrue(out.startswith('[\n  {\n    "file": '), out)
        self.assertEqual((2, ""), (status, err))
        found = json.loads(out)
        self.assertEqual([{"file", "line", "column", "message", "hint"}] * len(found), [{*one} for one in found])
        self.assertEqual([("a.sr", 2, 5), ("b.sr", 1, 9)],
                         [(one["file"].rpartition("/")[2], one["line"], one["column"]) for one in found])
        status, out, _ = self.run_("--check", "--json", a="fn f() -> str:\n    1\n")
        (one,) = json.loads(out)
        self.assertEqual((1, 2, "f promises str and returns 1", None), (status, one["line"], one["message"], one["hint"]))

    def test_files_that_cannot_be_read(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(2, main(["--check", "--json", "nowhere.sr"]))
        self.assertEqual([{"file": "nowhere.sr", "line": None, "column": None, "message": "No such file or directory",
                           "hint": None}], json.loads(out.getvalue()))

    def test_wrong_use(self):
        for arguments in (["--check"], ["--json", "a.sr"], ["--check", "-h"]):
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(arguments=arguments), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual((2, ""), (main(arguments), out.getvalue()))
        status, out, err = self.run_("--check", a="fn f():\n    1\n")
        self.assertEqual(0, status)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(2, main(["--check", str(self.directory / "a.sr"), "f"]))
        self.assertIn("f is not a file", err.getvalue())

    def test_the_checker_runs_nothing(self):
        source = parse_source([("a.sr", "fn f() -> int:\n    raise(\"never\", 1)\n")])
        self.assertEqual([], of_program(["a.sr"], source, load(source.state)))


if __name__ == "__main__":
    unittest.main()
