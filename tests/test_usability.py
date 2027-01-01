"""GH-373: the tasks of the usability trial can be solved, and its script tells a right program from a wrong one."""

import unittest
import unittest.mock
from pathlib import Path
from tempfile import TemporaryDirectory

from shear.command import argument
from shear.lang import LanguageError, load, run
from shear import EntityID, Runtime
from shear.command import plain
from shear.syntax import parse
from shear.syntax.printer import _raw_text
from tools.usability import tasks, trial

ROOT = Path(__file__).resolve().parents[1]


def answers(*texts):
    left = [*texts]
    asked = []

    def answer(text):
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
        shown = [ROOT / "shear/language.sr", *(ROOT / "docs").rglob("*.md"), ROOT / "docs/learn.sr", *(ROOT / "programs").rglob("*.sr")]
        for path in shown:
            text = path.read_text(encoding="utf-8")
            for task in tasks.TASKS.values():
                self.assertNotIn(f"fn {task.function}(", text, path)


class Trial(unittest.TestCase):

    def setUp(self):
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
            f"<think>```\nno\n```</think>```shear\n{good}```",
            "never asked")
        found = trial.trial(self.clamp, 9, self.out, answer, "THE LANGUAGE")
        self.assertEqual(["text", "contract", "case", "case", "right"], [one["reached"] for one in found])
        self.assertIn("hint: SHEAR has no return", asked[1])
        self.assertIn("clamp_1.sr: line 2, column 5", asked[1])
        self.assertIn("promises str and returns int", asked[2])
        self.assertIn("clamp(5, 1, 3) should give 3, but it gives: 5", asked[3])
        self.assertIn("for other arguments the result is wrong", asked[4])
        self.assertNotIn(str(self.out), "".join(asked))
        for text in asked:
            self.assertTrue(text.startswith("THE LANGUAGE"))
        self.assertNotIn("# What is wrong", asked[0])
        self.assertEqual(good, (self.out / "clamp_5.sr").read_text())
        said = trial.table("some:model", [found])
        self.assertIn("| clamp | 5 | text → contract → case → case → right |", said)
        self.assertIn("1 of 1 right, 0 of them at the first attempt.", said)

    def test_an_answer_without_a_block(self):
        self.assertEqual("fn f():\n    1\n", trial.program_in("fn f():\n    1"))
        self.assertEqual("fn f():\n    1\n", trial.program_in("```\nfn f():\n    1"))  # it was cut
        answer, _ = answers("", "")
        found = trial.trial(self.clamp, 2, self.out, answer, "")
        self.assertEqual(["case", "case"], [one["reached"] for one in found])
        self.assertEqual([False, True], [one["same_program"] for one in found])

    def test_no_answer_is_said_plainly(self):
        with self.assertRaises(SystemExit) as caught:
            trial.ask("some:model", "", "http://localhost:1", 5)
        self.assertIn("ollama at http://localhost:1 gave no answer: ", str(caught.exception))

    def test_a_call_that_must_fail(self):
        task = tasks.TASKS["bosses"]
        solution = (ROOT / "tools/usability/solutions.sr")
        self.assertEqual(("right", ""), trial.judge(task, solution))
        path = self.out / "a.sr"
        path.write_text("fn chain(b, p):\n    if p == 2:\n        [2, 1, 0]\n    else:\n        [0]\n")
        self.assertEqual("case", trial.judge(task, path)[0])

    def test_a_program_that_never_ends(self):
        path = self.out / "a.sr"
        path.write_text("fn clamp(n, low, high):\n    clamp(n, low, high)\n")
        with unittest.mock.patch.object(trial, "SECONDS", 2):
            self.assertEqual(("case", "clamp(5, 1, 3) should give 3, but it gives: it did not end within 2 seconds"),
                             trial.judge(self.clamp, path))


if __name__ == "__main__":
    unittest.main()
