"""GH-192: every program and every command in docs/guide.md does what the guide says.

A block ```` ```shear NAME ```` is a file. A block ```` ```console ```` has commands after ``$`` and what
they print. A line ``...`` there stands for any lines.
"""

import contextlib
import io
import re
import shlex
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from shear import command, explain

GUIDE = Path(__file__).resolve().parents[1] / "docs" / "guide.md"
COMMANDS = {"shear": command.main, "shear.explain": explain.main}
BLOCK = re.compile(r"^```(.*)\n((?:.*\n)*?)```$", re.M)


def blocks(text):
    return [(head.split(), body) for head, body in BLOCK.findall(text)]


def fences(text):
    """The lines that Markdown may read as the start or the end of a block, however they are written."""

    return [line for line in text.splitlines() if re.match(r"[\s>]*(```|~~~)", line)]


def commands(body):
    """Each command of a console block with what the guide says it prints."""

    found = []
    for line in body.splitlines():
        if line.startswith("$ "):
            found.append((line[2:], []))
        else:
            found[-1][1].append(line)
    return found


def fits(expected, printed):
    """Whether the lines are as expected, where ``...`` stands for any lines."""

    pattern = "".join("(?:.*\n)*" if line == "..." else re.escape(line) + "\n" for line in expected)
    return re.fullmatch(pattern, printed) is not None


def run(line):
    python, flag, module, *arguments = shlex.split(line)
    assert (python, flag) == ("python3", "-m"), line
    both = io.StringIO()
    with contextlib.redirect_stdout(both), contextlib.redirect_stderr(both):
        COMMANDS[module](arguments)
    return both.getvalue()


class Guide(unittest.TestCase):

    def test_every_command_prints_what_the_guide_says(self):
        text = GUIDE.read_text(encoding="utf-8")
        found = blocks(text)
        # Each block that Markdown shows is one that this test reads.
        self.assertEqual([part for head, _ in found for part in ("```" + " ".join(head), "```")], fences(text))
        files, used, checked = set(), set(), 0
        with TemporaryDirectory() as directory, contextlib.chdir(directory):
            for head, body in found:
                if head[:1] == ["shear"]:
                    Path(head[1]).write_text(body, encoding="utf-8")
                    self.assertIn(f"`{head[1]}`", text)  # Markdown does not show the name of the block
                    files.add(head[1])
                    continue
                self.assertEqual(["console"], head)
                for line, expected in commands(body):
                    with self.subTest(line=line):
                        printed = run(line)
                        self.assertTrue(fits(expected, printed), printed)
                        used.update(files.intersection(line.split()))
                        checked += 1
        self.assertEqual(files, used)  # a program that no command runs would go unnoticed
        self.assertEqual(len(re.findall(r"^\s*\$ ", text, re.M)), checked)

    def test_the_comparison(self):
        self.assertTrue(fits(["a", "...", "c"], "a\nb\nb\nc\n"))
        self.assertTrue(fits(["a", "...", "c"], "a\nc\n"))
        self.assertFalse(fits(["a", "c"], "a\nb\nc\n"))
        self.assertFalse(fits(["a.c"], "abc\n"))
        self.assertFalse(fits([], "a\n"))


if __name__ == "__main__":
    unittest.main()
