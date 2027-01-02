"""GH-373: the tasks of the usability trial can be solved, and its script tells a right program from a wrong one."""

import io
import json
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from shear import command
from shear.command import argument
from shear.lang import LanguageError, load, run
from shear import EntityID, Runtime
from shear.command import plain
from shear.syntax import parse
from shear.syntax.printer import _raw_text
from tools.usability import tasks, trial

ROOT = Path(__file__).resolve().parents[1]
SHEAR = trial.shear  # the command in a process of its own, with its limits


def answers(*texts):
    left = [*texts]
    asked = []

    def answer(text, time, attempt):
        asked.append(text)
        return {"response": left.pop(0)}

    return answer, asked


class Tasks(unittest.TestCase):

    def test_each_task_has_a_right_answer(self):
        runtime = Runtime(load(parse((ROOT / "tools/usability/solutions.sr").read_text(encoding="utf-8"))))
        for task in tasks.TASKS.values():
            for arguments, wanted in task.cases:
                with self.subTest(task=task.name, arguments=arguments):
                    try:
                        given = _raw_text(plain(run(runtime, EntityID(task.function), *map(argument, arguments))))
                    except LanguageError:
                        given = tasks.FAILS
                    self.assertEqual(wanted, given)

    def test_no_answer_is_in_the_help_or_in_the_corpus(self):
        shown = [ROOT / "shear/language.sr", ROOT / "tools/usability/examples.sr", *(ROOT / "docs").rglob("*.md"), ROOT / "docs/learn.sr", *(ROOT / "programs").rglob("*.sr")]
        for path in shown:
            text = path.read_text(encoding="utf-8")
            for task in tasks.TASKS.values():
                self.assertNotIn(f"fn {task.function}(", text, path)


def in_process(*arguments):
    """What ``trial.shear`` gives, without the start of another Python, which takes most of the time."""

    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = command.main([*arguments])
    return status, (out.getvalue() + err.getvalue()).strip()


class Trial(unittest.TestCase):

    def setUp(self):
        patch = unittest.mock.patch.object(trial, "shear", in_process)
        patch.start()
        self.addCleanup(patch.stop)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name)
        self.clamp = tasks.TASKS["clamp"]

    def test_from_a_wrong_text_to_a_right_program(self):
        good = "fn clamp(n, low, high):\n    low if n < low else high if high < n else n\n"
        answer, asked = answers(
            "Here it is:\n```python\nfn clamp(n, low, high):\n    return n\n```\nGood luck",
            "```\nfn clamp(n: int, low: int, high: int) -> str:\n    n\n```",
            "```\nfn clamp(n, low, high):\n    n\n```",
            "```\nfn clamp(n, low, high):\n    3\n```",
            f"<think>\n```\nno\n```\n</think>\n```shear\n{good}```",
            "never asked")
        found = trial.trial(self.clamp, 9, self.out, answer, "THE LANGUAGE")
        self.assertEqual(["text", "contract", "case", "case", "right"], [one["reached"] for one in found])
        self.assertIn("hint: SHEAR has no return", asked[1])
        self.assertIn("program.sr: line 2, column 5", asked[1])
        self.assertIn("promises str and returns int", asked[2])
        self.assertIn("clamp(5, 1, 3) should give 3, but it gives: 5", asked[3])
        self.assertIn("for other arguments the result is wrong", asked[4])
        self.assertNotIn(str(self.out), "".join(asked))
        for text in asked:
            self.assertTrue(text.startswith("THE LANGUAGE"))
        self.assertNotIn("# What is wrong", asked[0])
        self.assertEqual(good, (self.out / "clamp_1_5.sr").read_text())
        said = trial.table("some:model", [found])
        self.assertIn("| clamp | 5 | text → contract → case → case → right |", said)
        self.assertIn("1 of 1 right, 0 of them at the first attempt.", said)

    def judged(self, task, text):
        path = self.out / "a.sr"
        path.write_text(text, encoding="utf-8")
        return trial.judge(tasks.TASKS[task], path)

    def test_the_program_in_an_answer(self):
        one, two = "fn f():\n    1\n", "fn g():\n    f() + 1\n"
        for answer, program in (
            (one, one),
            (f"```\n{one}", one),  # it was cut
            (f"Between ``` and ```, here it is:\n```\n{one}```", one),
            (f"```\n{one}```\nand\n```\n{two}```\nTry it:\n```\nf()\n```", f"{one}\n{two}"),
            (f"```\n{one}```\nor better\n```\n{one}\n{two}```", f"{one}\n{two}"),
            (f"```\n{two}```\n</think>\n```\n{one}```", one),
            ("```\nfn f():\n    1```\nGood luck", one),
            ("1. Write:\n\n   ```\n   fn f():\n       1\n   ```", one),
            ("def f():\n    return 1", "def f():\n    return 1\n"),
            ("I cannot do that.", ""),
            (f"<think>\n```\n{one}```", ""),
            ("", ""),
        ):
            with self.subTest(answer):
                self.assertEqual(program, trial.program_in(answer))

    def test_an_answer_without_a_program_or_cut_off(self):
        good = "```\nfn clamp(n, low, high):\n    low if n < low else high if high < n else n\n```"
        replies = [{"response": "", "thinking": "hm"}, {"response": "```\nfn clamp(n, lo", "done_reason": "length"},
                   {"response": good, "done_reason": "length"}]
        asked = []
        found = trial.trial(self.clamp, 4, self.out, lambda text, time, attempt: asked.append(text) or replies[len(asked) - 1], "")
        self.assertEqual(["none", "cut", "right"], [one["reached"] for one in found])
        self.assertEqual([2, 0, 0], [one["thinking"] for one in found])
        self.assertIn("holds no program", asked[1])
        self.assertIn("was cut off", asked[2])

    def test_the_same_message(self):
        wrong = "```\n{}fn clamp(n, low, high):\n    return n\n```"
        answer, _ = answers(wrong.format(""), wrong.format(""), wrong.format("# moved\n"), "```\nfn clamp(n, low, high):\n    n\n```")
        found = trial.trial(self.clamp, 4, self.out, answer, "")
        self.assertEqual([False, True, True, False], [one["same_message"] for one in found])
        self.assertEqual([False, True, False, False], [one["same_program"] for one in found])

    def test_a_hidden_case_stays_hidden(self):
        for task, text, how in (
            ("clamp", "fn clamp(n, low, high):\n    3\n", "the result is wrong"),
            ("clamp", "fn clamp(n: int in 0.., low: int, high: int):\n    low if n < low else high if high < n else n\n", "the call fails"),
            ("triangle", "fn triangle(n):\n    10 if n == 4 else raise(\"bad\", n)\n", "the call fails"),
            ("bosses", "fn chain(b, p):\n    [2, 1, 0] if p == 2 else [0]\n", "the result is wrong"),
        ):
            with self.subTest(text):
                reached, said, full = self.judged(task, text)
                self.assertEqual("case", reached)
                self.assertEqual(f"The example is right, but for other arguments {how}. Read the task again.", said)
                self.assertIn(" should give ", full)

    def test_a_hidden_case_that_never_ends(self):
        def shear(*arguments):
            return (None, "it did not end") if arguments[-1] == "0" else in_process(*arguments)

        with unittest.mock.patch.object(trial, "shear", shear):
            reached, said, _ = self.judged("triangle", "fn triangle(n):\n    10 if n == 4 else triangle(n)\n")
        self.assertEqual("case", reached)
        self.assertEqual("The example is right, but for other arguments the call does not end. Read the task again.", said)

    def test_all_cases_right(self):
        solution = ROOT / "tools/usability/solutions.sr"
        self.assertEqual(("right", "", ""), trial.judge(tasks.TASKS["bosses"], solution))

    def test_a_program_that_never_ends(self):
        with unittest.mock.patch.object(trial, "shear", SHEAR), unittest.mock.patch.object(trial, "SECONDS", 6):
            reached, said, _ = self.judged("clamp", "fn clamp(n, low, high):\n    clamp(n, low, high)\n")
        self.assertEqual(("slow", "clamp(5, 1, 3) should give 3, but it gives: it did not end within 6 seconds"), (reached, said))

    def test_a_program_that_fills_the_memory(self):
        text = "fn clamp(n, low, high):\n    grow([n])\n\nfn grow(items):\n    grow([...items, ...items])\n"
        with unittest.mock.patch.object(trial, "shear", SHEAR), unittest.mock.patch.object(trial, "MEMORY", 400 << 20):
            reached, said, _ = self.judged("clamp", text)
        self.assertEqual(("crash", "clamp(5, 1, 3): The command broke, or the program needs too much memory."), (reached, said))

    def test_a_long_message_is_cut(self):
        text = "".join(f"fn f{n}():\n    unknown_name_{n}\n\n" for n in range(99))
        reached, said, full = self.judged("clamp", text)
        self.assertEqual("text", reached)
        self.assertEqual(trial.OUTPUT, len(said))
        self.assertEqual(said, full[:trial.OUTPUT])
        self.assertLess(len(said), len(full))

    def run_main(self, ask, *arguments):
        facts = {"model": "some:model", "digest": "abc", "ollama": "1.2"}
        out, err = io.StringIO(), io.StringIO()
        with unittest.mock.patch.object(trial, "ask", ask), unittest.mock.patch.object(trial, "about", lambda *_: facts), \
                redirect_stdout(out), redirect_stderr(err):
            status = trial.main(["--model", "some:model", "--out", str(self.out), *arguments])
        (log,) = self.out.glob("some_model/*/attempts.jsonl")
        return status, out.getvalue(), [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def test_what_is_written_survives_a_model_that_stops(self):
        def ask(model, text, time, attempt, host, seconds):
            self.assertIn("# The SHEAR language in one page", text)
            if "# What is wrong" in text:
                raise trial.NoAnswer("timed out")
            return {"response": "```\nfn clamp(n, low, high):\n    n\n```", "eval_count": 7}

        status, out, log = self.run_main(ask, "--task", "clamp", "triangle")
        self.assertEqual(1, status)
        self.assertEqual([("clamp", "case"), ("clamp", "no answer"), ("triangle", "case"), ("triangle", "no answer")],
                         [(one["task"], one["reached"]) for one in log])
        self.assertEqual(("abc", "1.2", 7), (log[0]["digest"], log[0]["ollama"], log[0]["tokens_out"]))
        self.assertIn("| clamp | 2 | case → no answer |", out)

    def test_more_after_the_page(self):
        asked = []
        more = self.out / "more.sr"
        more.write_text("# MORE\n", encoding="utf-8")
        self.run_main(lambda model, text, *_: asked.append(text) or {"response": ""}, "--task", "clamp", "--attempts", "1",
                      "--more", str(more))
        self.assertLess(asked[0].index("# The SHEAR language in one page"), asked[0].index("# MORE"))
        self.assertLess(asked[0].index("# MORE"), asked[0].index("# Task"))

    def test_a_whole_run(self):
        solutions = (ROOT / "tools/usability/solutions.sr").read_text(encoding="utf-8")
        with unittest.mock.patch.object(trial, "shear", SHEAR):
            status, out, log = self.run_main(lambda *_: {"response": solutions}, "--task", "clamp")
        self.assertEqual(0, status)
        self.assertEqual(["right"], [one["reached"] for one in log])
        self.assertIn("1 of 1 right, 1 of them at the first attempt.", out)

    def test_each_answer_has_its_own_chance(self):
        sent = []
        with unittest.mock.patch.object(trial, "fetch", lambda url, seconds, body: sent.append(body["options"])):
            for which in ((1, 1), (1, 2), (2, 1), (2, 2), (1, 1)):
                trial.ask("some:model", "", *which, "", 5)
        self.assertEqual(sent[0], sent[4])
        self.assertEqual(4, len({one["seed"] for one in sent}))

    def test_each_task_several_times(self):
        asked = []

        def ask(model, text, time, attempt, host, seconds):
            asked.append((time, attempt))
            return {"response": "```\nfn clamp(n, low, high):\n    n\n```"}

        _, out, log = self.run_main(ask, "--task", "clamp", "triangle", "--times", "2", "--attempts", "2")
        self.assertEqual([(1, 1), (1, 2)] * 2 + [(2, 1), (2, 2)] * 2, asked)
        self.assertEqual(["clamp", "triangle"] * 2, [one["task"] for one in log if one["attempt"] == 1])
        self.assertEqual(8, len([*self.out.glob("some_model/*/*.sr")]))
        self.assertIn("0 of 4 right, 0 of them at the first attempt. 4 of 4 later answers were copies.", out)

    def test_ollama_cannot_be_reached(self):
        with self.assertRaisesRegex(trial.NoAnswer, "ollama at http://localhost:1/api/generate gave no answer: "):
            trial.ask("some:model", "", 1, 1, "http://localhost:1", 5)
        err = io.StringIO()
        with unittest.mock.patch.dict("os.environ", OLLAMA_HOST="localhost:1"), redirect_stderr(err):
            self.assertEqual(1, trial.main(["--model", "some:model", "--out", str(self.out)]))
        self.assertIn("gave no answer", err.getvalue())


if __name__ == "__main__":
    unittest.main()
