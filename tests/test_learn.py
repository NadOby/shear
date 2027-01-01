"""GH-360: every call in the comments of docs/learn.sr gives what the comment says.

``# CALL -> VALUE`` is run as it stands. ``-> refused`` is a program that the contract check refuses, and
``-> fails: TEXT`` an error that starts with TEXT.
"""
import re
import unittest
from pathlib import Path

from shear import EntityID, Runtime
from shear.command import functions, plain
from shear.contracts import check_state
from shear.lang import load, run
from shear.syntax import parse
from shear.syntax.printer import _raw_text

LEARN = Path(__file__).resolve().parents[1] / "docs" / "learn.sr"
CALL = re.compile(r"^# (.+?) -> (.+)$", re.M)


def with_calls(text, calls):
    """The program with one more function for each call."""
    return load(parse(text + "".join(f"\nfn example_{at}():\n    {call}\n" for at, call in calls)))


class Learn(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = LEARN.read_text(encoding="utf-8")
        cls.calls = list(enumerate(CALL.findall(cls.text)))

    def test_every_call_gives_what_its_comment_says(self):
        runs = [(at, call, says) for at, (call, says) in self.calls if says != "refused"]
        state = with_calls(self.text, [(at, call) for at, call, _ in runs])
        self.assertEqual([], list(map(str, check_state(state))))
        for at, call, says in runs:
            with self.subTest(call):
                try:  # a new runtime, so that no call sees what another one changed
                    result = run(Runtime(state), EntityID(f"example_{at}"), may_activate=True)
                    given = _raw_text(plain(result))
                except ValueError as error:
                    given = f"fails: {error}"
                    self.assertTrue(says.startswith("fails: ") and given.startswith(says), given)
                else:
                    self.assertEqual(says, given)

    def test_what_is_refused(self):
        refused = [(at, call) for at, (call, says) in self.calls if says == "refused"]
        self.assertTrue(refused)
        for at, call in refused:
            with self.subTest(call):
                (failure,) = check_state(with_calls(self.text, [(at, call)]))
                self.assertIn(f"example_{at}", str(failure))

    def test_every_function_is_used(self):
        """Each comment with an arrow is a call, and each function is in one or is used by another."""
        self.assertEqual(self.text.count(" -> ") - len(re.findall(r"^fn .* -> ", self.text, re.M)), len(self.calls))
        for name in functions(load(parse(self.text))):
            self.assertGreater(len(re.findall(rf"\b{name}\b", self.text)), 1, name)


if __name__ == "__main__":
    unittest.main()
