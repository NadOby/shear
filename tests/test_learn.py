"""GH-360, GH-373: every call in the comments of docs/learn.sr and shear/language.sr gives what the comment says.

``# CALL -> VALUE`` is run as it stands. ``-> refused`` is a program that the contract check refuses, and
``-> fails: TEXT`` an error that starts with TEXT.
"""
import io
import re
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from shear import EntityID, Runtime
from shear.command import functions, main, plain
from shear.contracts import check_state
from shear.lang import load, run
from shear.syntax import parse
from shear.syntax.printer import _raw_text

ROOT = Path(__file__).resolve().parents[1]
CALL = re.compile(r"^# (.+?) -> (.+)$", re.M)
FUNCTION = re.compile(r"^fn (\w+)(.*\n(?:(?: .*)?\n)*)", re.M)


def with_calls(text, calls):
    """The program with one more function for each call."""
    return load(parse(text + "".join(f"\nfn example_{at}():\n    {call}\n" for at, call in calls)))


class Learn(unittest.TestCase):
    path = ROOT / "docs" / "learn.sr"

    @classmethod
    def setUpClass(cls):
        cls.text = cls.path.read_text(encoding="utf-8")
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
        for at, call in refused:
            with self.subTest(call):
                (failure,) = check_state(with_calls(self.text, [(at, call)]))
                self.assertIn(f"example_{at}", str(failure))

    def test_every_function_is_used(self):
        """Each comment with an arrow is a call, and the calls reach every function."""
        self.assertEqual(self.text.count("->") - len(re.findall(r"^fn .* -> ", self.text, re.M)), len(self.calls))

        def names(code):  # without texts, fields and comments
            return set(re.findall(r"\w+", re.sub(r'"[^"]*"|(?<!\.)\.[a-z]\w*|#.*', "", code)))

        bodies = {name: names(body) for name, body in FUNCTION.findall(self.text)}
        self.assertEqual(set(functions(load(parse(self.text)))), set(bodies))
        left, reached = [names(call) for _, (call, _) in self.calls], set()
        while left:
            new = left.pop() & set(bodies) - reached
            reached |= new
            left += [bodies[name] for name in new]
        self.assertEqual(set(bodies), reached)


class Language(Learn):
    """What ``python3 -m shear --language`` prints."""

    path = ROOT / "shear" / "language.sr"

    def test_the_command_prints_it(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(0, main(["--language"]))
        self.assertEqual(self.text, out.getvalue())

    def test_it_stays_short(self):
        # Models with a small context get it with every question: about 1,500 tokens.
        self.assertLess(len(self.text), 4500)


class Examples(Learn):
    """What a model of the usability trial can get after the page."""

    path = ROOT / "tools" / "usability" / "examples.sr"


if __name__ == "__main__":
    unittest.main()
