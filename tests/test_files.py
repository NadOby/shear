"""GH-356: one program from several files (docs/syntax.md section 9)."""
import contextlib
import io
import itertools
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from shear import EntityID, Runtime, command, explain
from shear.canonical import canonicalize
from shear.lang import load, run
from shear.problems import of_error
from shear.syntax import SourceError, parse, parse_files
from shear.syntax.parser import _Parser
from shear.syntax.files import split_files

ROOT = Path(__file__).resolve().parents[1]

TYPES = "# Shared.\nrecord Pair(left: int, right: int)\n\ncell total: int = 0\n"
ADD = "fn add(pair: Pair) -> int:\n    pair.left + pair.right\n"
MAIN = "fn main(n: int) -> int:\n    total += add(Pair(n, 1))\n    total"  # no newline at the end
FILES = (("types.sr", TYPES), ("add.sr", ADD), ("main.sr", MAIN))


class ParseFiles(unittest.TestCase):

    def refused(self, *files):
        with self.assertRaises(SourceError) as caught:
            parse_files(files)
        return caught.exception

    def test_it_is_the_program_of_one_text_in_any_order(self):
        for files in itertools.permutations(FILES):
            with self.subTest([name for name, _ in files]):
                found = load(parse_files(files))
                expected = load(parse("\n".join(text for _, text in files)))
                self.assertEqual(expected, found)
                self.assertEqual(canonicalize(6), canonicalize(run(Runtime(found), EntityID("main"), 5)))

    def test_functions_can_call_each_other_across_files(self):
        even = "fn even(n: int in 0..) -> bool:\n    true if n == 0 else odd(n - 1)\n"
        odd = "fn odd(n: int in 0..) -> bool:\n    false if n == 0 else even(n - 1)\n"
        runtime = Runtime(load(parse_files([("even.sr", even), ("odd.sr", odd)])))
        self.assertIs(True, run(runtime, EntityID("even"), 6))

    def test_a_local_name_that_another_file_declares(self):
        both = ("a.sr", "\nfn f(size):\n    size\n"), ("b.sr", "# The size.\n\ncell size: int = 1\n")
        for files in (both, both[::-1]):
            error = self.refused(*files)
            self.assertEqual(("a.sr", 2, 6), (error.file, error.line, error.column))
            self.assertEqual("'size' is both a local and a global name, declared in b.sr, line 3", error.message)
        error = self.refused(("a.sr", "fn f(size):\n    size\n\ncell size: int = 1\n"))
        self.assertEqual("'size' is both a local and a global name", error.message)

    def test_the_files_are_read_in_the_order_given(self):
        bad = ("z.sr", "fn f(:"), ("a.sr", "fn g(:")
        self.assertEqual("z.sr", self.refused(*bad).file)
        self.assertEqual("a.sr", self.refused(*reversed(bad)).file)

    def test_a_program_too_deep_to_load_has_no_place(self):
        with mock.patch.object(_Parser, "run", autospec=True) as patched:
            def run_to_the_end(parser, _base):
                parser.pos = len(parser.tokens)
                raise RecursionError
            patched.side_effect = run_to_the_end
            with self.assertRaises(RecursionError):
                parse_files(FILES)

    def test_files_without_declarations(self):
        empty = ("empty.sr", ""), ("comment.sr", "# nothing"), ("lines.sr", "\n\n")
        self.assertEqual(parse(TYPES), parse_files([empty[0], ("types.sr", TYPES), *empty[1:]]))
        self.assertEqual(parse(""), parse_files(empty))
        self.assertEqual(parse(""), parse_files([]))

    def test_an_error_names_the_file_and_its_own_line(self):
        for bad, message, line, column in (
            ("fn f():\n    @\n", "unexpected character '@'", 2, 5),
            ("fn f():\n    nowhere\n", "nowhere", 2, 5),
            ("fn f(x: Nothing):\n    x\n", "Nothing", 1, 9),
            ("fn f(\n", "'(' is never closed", 1, 5),
            ("fn f():", "expected an indented block", 1, 1),
        ):
            for place in range(3):
                files = [("types.sr", TYPES), ("add.sr", ADD)]
                files.insert(place, ("bad.sr", bad))
                with self.subTest(bad, place=place):
                    error = self.refused(*files)
                    self.assertEqual(("bad.sr", line, column), (error.file, error.line, error.column))
                    self.assertTrue(str(error).startswith(f"bad.sr: line {line}, column {column}: "), error)
                    self.assertIn(message, str(error))

    def test_a_declaration_does_not_continue_in_the_next_file(self):
        error = self.refused(("one.sr", "fn f():"), ("two.sr", "    1\n"))
        self.assertEqual("one.sr", error.file)

    def test_a_name_has_one_declaration(self):
        error = self.refused(("types.sr", TYPES), ("more.sr", "\nfn total():\n    1\n"))
        self.assertEqual("more.sr: line 2, column 4: 'total' is already declared in types.sr, line 4", str(error))
        error = self.refused(("types.sr", TYPES), ("types.sr", TYPES))
        self.assertEqual("types.sr: line 2, column 8: 'Pair' is already declared in types.sr, line 2", str(error))

    def test_one_text_has_no_file(self):
        with self.assertRaises(SourceError) as caught:
            parse(TYPES + TYPES)
        self.assertIsNone(caught.exception.file)
        self.assertTrue(str(caught.exception).startswith("line "))
        self.assertTrue(str(caught.exception).endswith("is already declared"))

    def test_a_limit_of_the_host_names_the_file(self):
        long = f"fn f():\n    {'9' * 5000}\n"
        with self.assertRaisesRegex(ValueError, "^long.sr: "):
            parse_files([("types.sr", TYPES), ("long.sr", long)])


class Commands(unittest.TestCase):

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.paths = [self.write(name, text) for name, text in FILES]

    def write(self, name, text):
        path = self.directory / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run_(self, main, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*arguments])
        return status, out.getvalue(), err.getvalue().replace(f"{self.directory}/", "")

    def test_the_files_come_first(self):
        self.assertEqual((["a.sr", "b.sr"], ["f", "c.sr"]), split_files(["a.sr", "b.sr", "f", "c.sr"]))
        self.assertEqual((["program"], ["f"]), split_files(["program", "f"]))
        self.assertEqual((["program", "b.sr"], ['"a.sr"']), split_files(["program", "b.sr", '"a.sr"']))
        self.assertEqual((["a.sr"], []), split_files(["a.sr"]))
        self.assertEqual((["a.sr"], ["usr"]), split_files(["a.sr", "usr"]))

    def test_run(self):
        for paths in itertools.permutations(self.paths):
            self.assertEqual((0, "6\n", ""), self.run_(command.main, *paths, "main", "5"))
        status, out, err = self.run_(command.main, *self.paths)
        self.assertEqual((0, ""), (status, err))
        self.assertIn("add(", out)
        self.assertIn("main(", out)

    def test_explain(self):
        status, out, err = self.run_(explain.main, *self.paths)
        self.assertEqual((0, ""), (status, err))
        self.assertIn("The program is accepted.", out)
        status, out, _ = self.run_(explain.main, *self.paths, "add")
        self.assertEqual(["add"], [line[3:].partition("(")[0] for line in out.splitlines() if line.startswith("fn ")])

    def test_the_file_with_the_problem_is_named_once(self):
        types, add, _ = self.paths
        digits = self.write("digits.sr", f"fn f():\n    {'9' * 5000}\n")
        bad = self.write("bad.sr", "fn f(:")
        deep = self.write("deep.sr", f"fn f():\n    {'(' * 6000}1{')' * 6000}\n")
        binary = self.directory / "binary.sr"
        binary.write_bytes(b"\xff")
        for main in (command.main, explain.main):
            for path, start in (
                (bad, "bad.sr: line 1, column 5: "), (digits, "digits.sr: Exceeds the limit"),
                (str(binary), "binary.sr: 'utf-8' codec can't decode"),
                (str(self.directory / "missing.sr"), "missing.sr: No such file or directory\n"),
                (deep, "deep.sr: line 2, column "),
            ):
                with self.subTest(path, main=main):
                    status, out, err = self.run_(main, types, path, add)
                    self.assertEqual((2, ""), (status, out))
                    self.assertTrue(err.startswith(start), err)
                    self.assertNotIn("types.sr", err)

    def test_a_problem_of_the_whole_program_names_all_files(self):
        types, add, _ = self.paths
        for module in (command, explain):
            for error, message in ((RecursionError(), "the program is nested too deeply"), (ValueError("odd"), "odd")):
                with mock.patch.object(module, "load", side_effect=error):
                    self.assertEqual((2, "", f"types.sr + add.sr: {message}\n"), self.run_(module.main, types, add))

    def test_a_message_that_only_looks_like_a_file(self):
        error = ValueError("types.sr is odd")
        (one,) = of_error(["types.sr", "add.sr"], error)
        self.assertEqual("types.sr + add.sr: types.sr is odd", str(one))

    def test_a_file_that_cannot_be_read_to_the_end(self):
        with mock.patch.object(Path, "read_text", side_effect=OSError(5, "Input/output error")):
            for main in (command.main, explain.main):
                self.assertEqual((2, "", "types.sr: Input/output error\n"), self.run_(main, *self.paths))

    def test_a_file_that_needs_another(self):
        status, _, err = self.run_(command.main, self.paths[1], "add", "[1, 2]")
        self.assertEqual(2, status)
        self.assertTrue(err.startswith("add.sr: line 1, column 14: "), err)
        self.assertIn("Pair", err)

    def test_the_programs_from_the_shell(self):
        done = subprocess.run(
            [sys.executable, "-B", "-m", "shear", "programs/shared/graphs.sr", "programs/graph.sr", "reachable",
             "[[1], [2], []]", "0", "1", "5"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual((0, "[0, 1]\n"), (done.returncode, done.stdout), done.stderr)


if __name__ == "__main__":
    unittest.main()
