"""What `and` and `if` prove about a shape, beyond the frozen acceptance of GH-298."""

import unittest

from shear import EntityID
from shear.lang import load
from shear.syntax import SourceError, parse, render, render_program
from tests.test_types_in_text import TREE, code


class KnownTests(unittest.TestCase):
    def test_and_knows_the_shape_on_its_right(self):
        for lines in ('    t[0] == "leaf" and t.value == 1\n',
                      '    t[0] == "leaf" and t.value == 1 and t.value < 2\n',
                      '    let op = t[0]\n    op == "leaf" and t.value == 1 or op == "node" and t.left == 1\n',
                      '    if t[0] == "leaf" and t.value == 1:\n        t.value\n    else:\n        t[1]\n'):
            text = TREE + "fn f(t: Tree):\n" + lines
            with self.subTest(lines=lines):
                self.assertTrue(render(load(parse(text)), EntityID("f")).endswith("fn f(t: Tree):\n" + lines))
                self.assertEqual(code(parse(text)), code(parse("fn f(t):\n" + lines.replace(".value", "[1]").replace(
                    ".left", "[1]"))))

    def test_a_field_may_have_a_reserved_name(self):
        text = "record R(function: int, in, `a b`?, not?)\n\n"
        lines = "fn f(r: R):\n    (r.function, r.in, r.`a b`, r.not)\n"
        state = load(parse(text + lines))
        self.assertTrue(render_program(state).startswith(text))
        self.assertTrue(render_program(state).endswith(lines))

    def test_nothing_else_does(self):
        for line in ('t[0] == "leaf" or t.value == 1', 't[0] != "leaf" and t.value == 1',
                     't[0] == "leaf" and 1 == 1 or t.value == 1', 't.value == 1 and t[0] == "leaf"',
                     '(t[0] == "leaf" and 1 == 1, t.value)', 'not t[0] == "leaf" and t.value == 1'):
            with self.subTest(line=line), self.assertRaisesRegex(SourceError, "any shape of 'Tree'"):
                parse(TREE + f"fn f(t: Tree):\n    {line}\n")


if __name__ == "__main__":
    unittest.main()
