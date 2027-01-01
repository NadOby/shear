"""GH-352: what the command says about first mistakes, and where (docs/syntax.md section 9)."""

import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from shear import EntityID
from shear.command import main
from shear.lang import load
from shear.problems import of_program
from shear.relations import relation_of
from shear.syntax import SourceError, hints, parse
from shear.syntax.parser import parse_source

EVENT = "type Event =\n    Add(n: int)\n    Stop\n\n"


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
            ("print", "(a)", "SHEAR has no print"), ("match", " [a]:\n        1", "match takes one name"),
            ("None", "", "write 'none'"), ("str", "(a)", "into a text"),
        ):
            self.assertSays(f"fn f(a):\n    {word}{rest}\n", 2, 5, f"unknown name {word!r}", hint)
        self.assertSays("def f(a):\n    a\n", 1, 1,
                        "expected a 'type', 'record', 'cell' or 'fn' declaration, found 'def'", "fn NAME(PARAMETERS):")
        self.assertSays("import numbers\n", 1, 1,
                        "expected a 'type', 'record', 'cell' or 'fn' declaration, found 'import'", "command line")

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
        for text, column, hint in (("a / 2", 7, "no division"), ("a % 2", 7, "no division"), ("a && a", 7, "'and'"),
                                   ("!a", 5, "'not'"), ("'x'", 5, "double quotes"), ("a; a", 6, "own line")):
            self.assertSays(f"fn f(a):\n    {text}\n", 2, column, f"unexpected character {text[column - 5]!r}", hint)

    def test_types_of_other_languages(self):
        for name, hint in (("list", "the type of a list is 'tuple'"), ("string", "'str'"), ("float", "whole numbers"),
                           ("any", "leave the type out"), ("Event", "a program declares its own types"),
                           ("`list`", "a program declares its own types")):
            self.assertSays(f"fn f(a: {name}):\n    a\n", 1, 9, f"unknown type {name.strip('`')!r}", hint)
        for name in ("list[int]", "tuple[int]"):
            self.assertIn("record NAME(items: TYPE...)", refused(f"fn f(a: {name}):\n    a\n")[0][3])

    def test_match(self):
        case = EVENT + "fn f(e: Event):\n    match e:\n        Add(n):\n            n\n        Stop:\n            0\n"
        self.assertSays(case, 7, 12, "expected ':'", "'Add:'. Use the fields of e, such as e.n")
        self.assertSays(case.replace("Add(n):", "Add:").replace("   n\n", "   1\n").replace("Stop:", "Stop():"), 9, 13, "expected ':'",
                        "a case is only the name, 'Stop:'. Use the fields of e")
        self.assertSays(case.replace("e: Event", "e"), 6, 11, "match needs a variant", "'e: TYPE'")

    def test_names(self):
        self.assertSays("fn f(a):\n    let b = 3\n    closure(x) captures(): x + b\n", 3, 32, "unknown name 'b'",
                        "Add b to its captures")
        self.assertSays("fn f(a):\n    closure(x) captures(a): closure(y) captures(): a\n", 2, 52, "unknown name 'a'",
                        "Add a to its captures")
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

    def test_equal_parts_have_their_own_places(self):
        source = parse_source([("one.sr", "fn g(x):\n    x\n\nfn f(a):\n    [g(a), g(a),\n     [], g([])]\n")])
        state, f = load(source.state), EntityID("f")
        tokens = [source.token(f, node) for node in state.owned_children(f)]
        self.assertEqual([(5, 5), (5, 6), (5, 8), (5, 12), (5, 14), (6, 6), (6, 10), (6, 12)],
                         [(one.line, one.column) for one in tokens])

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

    def test_what_is_wrong_and_what_is_not_proven(self):
        unsure = self.run_("--check", a="fn f(n: int in 0..) -> int:\n    n\n\nfn g(a: int) -> int:\n    f(a)\n")[2]
        self.assertIn("    hint: this is not proven, but it may still be true.", unsure)
        promised = self.run_("--check", a="fn g(a: int) -> int in 0..:\n    a\n")[2]
        self.assertIn("    hint: this is not proven", promised)
        self.assertNotIn("hint", self.run_("--check", a="fn g() -> int in 0..:\n    0 - 1\n")[2])

    def test_which_item_breaks_the_type(self):
        head = "record Run(value: str, count: int in 1..)\nrecord Runs(items: Run...)\n\nfn f(a: int) -> Runs:\n    "
        place = "a.sr: line 5, column 5: f promises Runs and returns tuple; "
        for body, says in (
            ('[["a", 1], ["b", 0]]', 'item [1] is ("b", ...), not Run; item [1] is 0, not int in 1..'),
            ('[["a", 1], 3, 4]', "item [1] is 3, not Run"),
            ('[["a", a]]', 'item [0] is ("a", ...), not Run; item [1] is int, not int in 1..'),
        ):
            self.assertSays(head + body + "\n", place + says)
        # The entrance knows the value, so it says the same.
        status, _, err = self.run_("g", '[["a", 1], ["b", 0]]', a=head.replace("f(a: int) -> Runs", "g(a: Runs)") + "a\n")
        self.assertEqual(3, status)
        self.assertIn('gets tuple; item [1] is tuple, not Run; item [1] is 0, not int in 1..', err)

    def test_a_wrong_number_of_arguments_without_types(self):
        text = "fn scan(items, i, total):\n    total\n\nfn none_of():\n    1\n\nfn f(a):\n    scan(a, [], scan(a, 1)) + none_of(2)\n"
        wrong = (
            "a.sr: line 8, column 17: scan takes 3 argument(s) and gets 2 in f\n"
            "    hint: its parameters are items, i, total\n"
            "a.sr: line 8, column 31: none_of takes 0 argument(s) and gets 1 in f\n"
            "    hint: it has no parameters\n")
        self.assertEqual((1, "", wrong), self.run_("--check", a=text))
        # The program is not refused: it may never get there.
        self.assertEqual((0, "1\n", wrong), self.run_("none_of", a=text))
        self.assertEqual((0, "fn f(a)\nfn none_of()\nfn scan(items, i, total)\n", wrong), self.run_(a=text))

    def test_a_wrong_number_of_arguments_with_types_is_said_once(self):
        text = "fn f(n: int) -> int:\n    n\n\nfn g() -> int:\n    f(1, 2)\n"
        _, _, err = self.run_("--check", a=text)
        self.assertEqual(1, err.count("argument(s)"), err)
        self.assertIn("hint: its parameters are n", err)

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
        for arguments in (["--check"], ["--check", "--json"], ["--json", "a.sr"], ["--check", "-h"]):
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
