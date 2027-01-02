"""GH-344: ``python3 -m shear`` runs a function of a program file (docs/syntax.md section 9)."""

import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from shear import command
from shear.command import argument, main

ROOT = Path(__file__).resolve().parents[1]
BASIC = str(ROOT / "programs" / "basic.sr")
LONG = "a_parameter_with_a_long_name"

PROGRAM = f"""\
cell total: int in 0..5 = 0

fn add(n: int) -> int:
    total += n

fn same(x):
    x

fn pair(x, y):
    [x, [y, [x]]]

fn itself():
    ref(itself)

fn give_up(detail):
    raise("no_luck", detail)

fn deep(n: int in 0..):
    if n == 0:
        []
    else:
        [deep(n - 1)]

fn power(n: int in 0..) -> int:
    if n == 0:
        1
    else:
        10 * power(n - 1)

fn past_the_end():
    [1][5]

fn change():
    activate(same = fn(x): x)

fn long({LONG}_1: int in 0..100, {LONG}_2: int in 0..100, {LONG}_3: int in 0..100) -> none | int in 0..100:
    none
"""


class Command(unittest.TestCase):

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "program.sr"
        self.path.write_text(PROGRAM, encoding="utf-8")

    def run_(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*arguments])
        return status, out.getvalue(), err.getvalue()

    def mine(self, *arguments):
        status, out, err = self.run_(str(self.path), *arguments)
        return status, out, err.replace(str(self.path), "FILE")

    def test_a_result_is_printed_as_a_literal(self):
        for arguments, expected in (
            (("hello",), '"Hello, world!"\n'),
            (("factorial", "5"), "120\n"),
            (("max_of", "-3", "-7"), "-3\n"),
            (("reverse_from", '[1, [2, "x"]]', "0", "[]"), '[[2, "x"], 1]\n'),
        ):
            with self.subTest(arguments=arguments):
                self.assertEqual((0, expected, ""), self.run_(BASIC, *arguments))

    def test_values_come_back_as_they_were_written(self):
        for text in ("5", "-3", "true", "false", "none", "[]", '"a\\nb \\" é"', '[1, [2, [none, "x"]], []]'):
            with self.subTest(text=text):
                self.assertEqual((0, f"{text}\n", ""), self.mine("same", text))

        self.assertEqual((0, "[[1, [2]], [true, [[1, [2]]]]]\n", ""), self.mine("pair", "[1, [2]]", "true"))

    def test_arguments_are_plain_values(self):
        self.assertEqual((1, (2, ("x",))), argument('[1, [2, ["x"]]]'))
        self.assertIs(tuple, type(argument("[1, [2]]")[1]))

    def test_what_is_not_a_value(self):
        for text in ("five", "1 + 1", "", "[1", "same(1)", "5\nfn other():\n    1", "ref(same)"):
            with self.subTest(text=text):
                status, out, err = self.mine("same", text)
                self.assertEqual((2, ""), (status, out))
                self.assertTrue(err.startswith(f"{text} is not a value. Write 5, true"), err)

    def test_the_list_of_functions(self):
        status, out, err = self.mine()
        lines = out.splitlines()
        self.assertEqual((0, ""), (status, err))
        self.assertEqual(
            ["add", "change", "deep", "give_up", "itself", "long", "pair", "past_the_end", "power", "same"],
            [line.split("(")[0].removeprefix("fn ") for line in lines],
        )
        self.assertIn("fn add(n: int) -> int", lines)
        self.assertIn("fn same(x)", lines)
        self.assertIn(
            f"fn long({LONG}_1: int in 0..100, {LONG}_2: int in 0..100, {LONG}_3: int in 0..100)"
            " -> none | int in 0..100", lines,
        )

    def test_a_function_that_is_not_there(self):
        status, out, err = self.mine("total", "1")  # a cell
        self.assertEqual((2, ""), (status, out))
        self.assertTrue(err.startswith("FILE has no function total. It has: add, change, deep,"), err)

    def test_a_wrong_number_of_arguments(self):
        self.assertEqual((2, "", "add gets 0 argument(s). It is fn add(n: int) -> int\n"), self.mine("add"))
        self.assertEqual((2, "", "add gets 2 argument(s). It is fn add(n: int) -> int\n"), self.mine("add", "1", "2"))

    def test_files_that_cannot_be_used(self):
        self.assertEqual((2, "", "nowhere.sr: No such file or directory\n"), self.run_("nowhere.sr", "f"))
        self.path.write_text("fn f(:", encoding="utf-8")
        self.assertEqual((2, "", "FILE: line 1, column 5: '(' is never closed\n"), self.mine("f"))
        self.path.write_bytes(b"\xff")
        self.assertEqual(2, self.mine("f")[0])

        with mock.patch.object(command, "load", side_effect=RecursionError):
            self.path.write_text(PROGRAM, encoding="utf-8")
            self.assertEqual((2, "", "FILE: the program is nested too deeply\n"), self.mine("f"))

    def test_a_refused_program_does_not_run(self):
        self.path.write_text("fn f(n: int) -> str:\n    n\n\nfn g():\n    1\n", encoding="utf-8")
        for name, *rest in (("f", "1"), ("g",)):
            self.assertEqual((1, "", "FILE: line 2, column 5: f promises str and returns int\n"), self.mine(name, *rest))

    def test_a_failed_run(self):
        for arguments, expected in (
            (("add", "true"), "add failed: n of add needs int and gets true"),
            (("add", "9"), "add failed: "),  # the cell refuses it
            (("give_up", "7"), "give_up failed: give_up: no_luck 7\n"),
            (("give_up", '["x", [1]]'), 'give_up failed: give_up: no_luck ["x", [1]]\n'),
            (("past_the_end",), "past_the_end failed: past_the_end: item: index outside semantic sequence\n"),
            (("change",), "change failed: activation capability not granted\n"),
        ):
            with self.subTest(arguments=arguments):
                status, out, err = self.mine(*arguments)
                self.assertEqual((3, ""), (status, out))
                self.assertTrue(err.startswith(expected), err)

        self.assertEqual((0, "4\n", ""), self.mine("add", "4"))

    def test_results_that_cannot_be_written(self):
        status, out, err = self.mine("itself")
        self.assertEqual((0, ""), (status, err))
        self.assertTrue(out.startswith("<") and "itself" in out, out)

        digits = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, digits)
        sys.set_int_max_str_digits(640)
        self.assertEqual(0, self.mine("power", "639")[0])
        status, out, err = self.mine("power", "640")
        self.assertEqual((3, ""), (status, out))
        self.assertTrue(err.startswith("power has a result that cannot be printed: Exceeds the limit (640 digits)"), err)

        status, out, err = self.mine("deep", "3000")
        self.assertEqual((3, "", "deep failed: a value is nested too deeply\n"), (status, out, err))

    def test_a_detail_that_cannot_be_written(self):
        with mock.patch.object(command, "_raw_text", side_effect=RecursionError):
            self.assertEqual((3, "", "give_up failed: give_up: no_luck <cannot be printed>\n"), self.mine("give_up", "7"))

    def test_a_result_nested_too_deeply_to_print(self):
        with mock.patch.object(command, "_raw_text", side_effect=RecursionError("deep")):
            self.assertEqual(
                (3, "", "same has a result that cannot be printed: deep\n"), self.mine("same", "1"),
            )

    def test_stopped(self):
        for step in ("load", "Runtime", "run", "_raw_text"):  # whatever it was doing
            with self.subTest(step=step), mock.patch.object(command, step, side_effect=KeyboardInterrupt):
                self.assertEqual((130, "", "stopped\n"), self.mine("same", "1"))

    def test_arguments_that_the_host_cannot_take(self):
        deep = "[" * 3000 + "]" * 3000
        self.assertEqual((2, "", "an argument is nested too deeply\n"), self.mine("same", deep))
        status, out, err = self.mine("same", "1" * (sys.get_int_max_str_digits() + 1))
        self.assertEqual((2, ""), (status, out))
        self.assertTrue(err.startswith("an argument cannot be used: Exceeds the limit"), err)
        status, out, err = self.mine("same", '"\\ud800"')
        self.assertEqual((2, ""), (status, out))
        self.assertTrue(err.startswith("an argument cannot be used: "), err)

        self.assertIn("half of a character", err)

    def test_half_of_a_character(self):
        for text, place in (('"\\ud800"', "line 2, column 5"), ('["a", "b\\udfffc"]', "line 2, column 11"), ("`x\\ud83d`", "line 2, column 5")):
            with self.subTest(text=text):
                self.path.write_text(f"fn f():\n    {text}\n", encoding="utf-8")
                status, out, err = self.mine("f")
                self.assertEqual((2, ""), (status, out))
                self.assertIn(f"{place}: an escape from", err)

        self.path.write_text('fn `f\\ud83d\\ude00`():\n    "\\ud83d\\ude00\\ud7ff\\ue000"\n', encoding="utf-8")
        self.assertEqual((0, '"\U0001f600\ud7ff\ue000"\n', ""), self.mine("f\U0001f600"))

    def test_a_byte_order_mark(self):
        self.path.write_text("fn f():\n    1 +\n", encoding="utf-8-sig")
        self.assertIn("line 2, column", self.mine("f")[2])
        self.path.write_text("fn f():\n    1\n", encoding="utf-8-sig")
        self.assertEqual((0, "1\n", ""), self.mine("f"))

    def test_data_about_a_wrong_command_line(self):
        for arguments in ((), ("--language",), (BASIC, "other")):
            with self.subTest(arguments=arguments):
                status, out, err = self.run_("--check", "--json", *arguments)
                self.assertEqual((2, ""), (status, err))
                (problem,) = json.loads(out)
                self.assertIsNone(problem["file"])
                self.assertIn(".sr", problem["message"])

        status, out, err = self.run_("--check", BASIC, "other")
        self.assertEqual((2, ""), (status, out))
        self.assertTrue(err.startswith("other is not a file of SHEAR"), err)
        self.assertEqual((2, ""), self.run_("--other", "--json")[:2])

    def test_a_closed_pipe(self):
        self.path.write_text('fn many() -> str:\n    "' + "x" * 200_000 + '"\n', encoding="utf-8")
        for arguments in ((BASIC,), (str(self.path), "many")):  # little output and a lot of it
            read, write = os.pipe()
            os.close(read)
            with os.fdopen(write, "w") as closed:
                done = subprocess.run(
                    [sys.executable, "-B", "-m", "shear", *arguments],
                    cwd=ROOT, stdout=closed, stderr=subprocess.PIPE, text=True, timeout=60,
                )
            self.assertEqual((141, ""), (done.returncode, done.stderr))

    def shell(self, line, **env):
        """Exit status, standard output and standard error of a shell line, where S is the command."""

        line = line.replace("FILE", f"'{self.path}'").replace("S ", f"'{sys.executable}' -B -m shear ")
        done = subprocess.run(
            ["bash", "-c", line], cwd=ROOT, capture_output=True, text=True, timeout=60, env={**os.environ, **env},
        )
        return done.returncode, done.stdout, done.stderr

    def test_closed_output(self):
        self.assertEqual((0, "", ""), self.shell("S FILE same 1 >&-"))
        self.assertEqual((2, "", "nowhere.sr: No such file or directory\n"), self.shell("S nowhere.sr >&-"))
        self.assertEqual((2, "", ""), self.shell("S nowhere.sr 2>&-"))  # not on the standard output
        self.assertEqual((2, "", ""), self.shell("S --wrong 2>&-"))

    def test_nobody_reads_the_errors(self):
        read, write = os.pipe()
        os.close(read)
        with os.fdopen(write, "w") as closed:
            done = subprocess.run(
                [sys.executable, "-B", "-m", "shear", "nowhere.sr"], cwd=ROOT, stdout=closed, stderr=closed, timeout=60,
            )
        self.assertEqual(141, done.returncode)

    @unittest.skipUnless(os.path.exists("/dev/full"), "needs /dev/full")
    def test_a_full_disk(self):
        problem = "the output cannot be written: No space left on device\n"
        for arguments in ("FILE same 1", "FILE", "--help"):
            self.assertEqual((3, "", problem), self.shell(f"S {arguments} >/dev/full"))
        self.assertEqual((3, "", ""), self.shell("S FILE same 1 >/dev/full 2>/dev/full"))

    def test_an_output_that_cannot_hold_a_character(self):
        self.path.write_text('fn fé():\n    "é"\n', encoding="utf-8")
        ascii_only = {"PYTHONIOENCODING": "ascii"}
        status, out, err = self.shell("S FILE", **ascii_only)
        self.assertEqual((3, ""), (status, out))
        self.assertTrue(err.startswith("the output cannot be written: 'ascii' codec can't encode"), err)
        self.assertEqual(1, err.count("\n"), err)

    def test_names_that_would_disturb_the_terminal(self):
        self.path.write_text('fn `a\\u001b[31m\\n`():\n    [1][5]\n', encoding="utf-8")
        for arguments in ((), ("other",), ("a\x1b[31m\n", "1"), ("a\x1b[31m\n",), ("b\x1b",)):
            with self.subTest(arguments=arguments):
                _, out, err = self.mine(*arguments)
                self.assertNotIn("\x1b", out + err)
                self.assertIn("\\x1b" if err else "\\u001b", out + err)
        self.assertEqual((0, "fn `a\\u001b[31m\\n`()\n", ""), self.mine())

    def test_names_and_types_as_they_are(self):
        self.path.write_text(
            'record Pair(a: int, b: int)\n\nfn `my.sum`(p: Pair, mark: "(") -> int:\n    let é = p.a\n    é + p.b\n\n'
            'fn text():\n    "é"\n', encoding="utf-8",
        )
        self.assertEqual((0, 'fn my.sum(p: Pair, mark: "(") -> int\nfn text()\n', ""), self.mine())
        self.assertEqual((0, "3\n", ""), self.mine("my.sum", "[1, 2]", '"("'))
        self.assertEqual((0, '"é"\n', ""), self.mine("text"))

    def test_the_list_does_not_check_contracts(self):
        self.path.write_text('fn f() -> int:\n    "a"\n', encoding="utf-8")
        self.assertEqual((0, "fn f() -> int\n", ""), self.mine())

    def test_a_file_without_functions(self):
        for text in ("", "cell c: int = 0\n"):
            self.path.write_text(text, encoding="utf-8")
            for name in ((), ("f",)):
                self.assertEqual((2, "", "FILE has no functions\n"), self.mine(*name))

    def test_help(self):
        status, out, err = self.run_("--help")
        self.assertEqual((0, ""), (status, err))
        self.assertIn("python3 -m shear FILE.sr", out)
        self.assertEqual((0, out, ""), self.run_("-h"))
        self.assertEqual((2, "", out), self.run_())
        self.assertEqual((2, "", out), self.run_("--wrong", "x"))

    def test_from_the_shell(self):
        for arguments, status, out in (((BASIC, "factorial", "5"), 0, "120\n"), ((BASIC, "factorial", "-5"), 3, "")):
            done = subprocess.run(
                [sys.executable, "-B", "-m", "shear", *arguments], cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual((status, out), (done.returncode, done.stdout), done.stderr)


if __name__ == "__main__":
    unittest.main()
