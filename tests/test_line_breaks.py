"""GH-300: line breaks inside parentheses (docs/experimental/GH-300-plan.md), and in lists (GH-306)."""

import random
import re
import unittest
from pathlib import Path
from time import perf_counter

from shear import EntityID, canonical_serialize
from shear.examples import EXAMPLES
from shear.lang import load
from shear.syntax import SourceError, parse, render, render_program
from tests.test_types_in_text import EDGE, TREE, Writer, code

LIMIT, SMALL, DEEP = 100, 8, 76


def everything(state):
    return {entity: canonical_serialize(value.content) for entity, value in state.values.items()}


def spread(text):
    """``text`` with a break after every bracket and comma inside brackets."""
    out, depth, string, quoted = [], 0, False, False
    for at, char in enumerate(text):
        escaped = at and text[at - 1] == "\\"
        if char == '"' and not quoted and not (string and escaped):
            string = not string
        elif char == "`" and not string and not (quoted and escaped):
            quoted = not quoted
        if string or quoted or char in '"`':
            out.append(char)
            continue
        depth += (char in "([") - (char in ")]")
        out.append("\n" + char if char in ")]" else char)
        if depth and char in "([,":
            out.append("  # a comment (\n\n" + " " * (at % 7))
    return "".join(out)


class ReadTests(unittest.TestCase):
    def test_a_break_changes_nothing(self):
        text = (TREE + EDGE + "cell c: int = 0\ncell d: tuple = (1, (2, 3), ())\n"
                "fn g(x, y: int) -> tuple:\n    (x, y)\n"
                'fn f(t: Tree, e: Edge, h):\n    let a = (1 + 2) * 3\n    c = g(a, 1)[0]\n    match t:\n'
                "        Leaf:\n            Leaf(t.value)\n        else:\n            c\n"
                "    if (a == 1 and e.to == \"(\"):\n        h(1, 2)\n    else:\n        apply(h, (1, 2))\n"
                "    (catch(g(1, 2), \"a\", \"b\"), quote(g(1, unquote(a))), fn(x, y): (x, y))\n"
                "    (closure(x, y) captures(a, e): (x, e.to), ref(g), len(()), (a,), raise(\"a\", (1, 2)))\n"
                "    (trial(g(1, 2), g = ref(g), g = (1, 2)), raw((\"lit\", 1)), label(x, (1, 2)))\n"
                "    activate(g = ref(g), f = 1)\n")
        self.assertEqual(everything(parse(spread(text))), everything(parse(text)))
        self.assertGreater(spread(text).count("\n"), 100)

    def test_any_indentation_inside(self):
        text = "fn f(a,\n b\n):\n    let x = (a,\nb)\n    (\n            x\n  + 1\n    )\nfn g():\n    1\n"
        self.assertEqual(everything(parse(text)),
                         everything(parse("fn f(a, b):\n    let x = (a, b)\n    x + 1\nfn g():\n    1\n")))

    def test_a_comma_may_end_a_list(self):
        for with_comma, without in (
                ("record R(a: int, b?,)\n", "record R(a: int, b?)\n"),
                ("type T =\n    A(x...,)\n", "type T =\n    A(x...)\n"),
                ("fn f(a, b,):\n    f(a, b,)\n", "fn f(a, b):\n    f(a, b)\n"),
                ("fn f(a):\n    a(1,)\n", "fn f(a):\n    a(1)\n"),
                ("fn f(a):\n    closure(x,) captures(a,): 1\n", "fn f(a):\n    closure(x) captures(a): 1\n"),
                ("fn f():\n    len((1,),)\n", "fn f():\n    len((1,))\n"),
                ("fn f(a):\n    (catch(a,), catch(a, \"k\",), label(m, a,))\n",
                 "fn f(a):\n    (catch(a), catch(a, \"k\"), label(m, a))\n"),
                ("fn f(a):\n    (quote(f(1, unquote(a,)),), quote(literal(a,),), raw((\"lit\", 1),))\n",
                 "fn f(a):\n    (quote(f(1, unquote(a))), quote(literal(a)), raw((\"lit\", 1)))\n"),
                ("fn f(a):\n    (ref(f,), code(f,), linksof(f,), trial(f(1), f = 1,), trial(f(1), f = 1, f = 2,))\n",
                 "fn f(a):\n    (ref(f), code(f), linksof(f), trial(f(1), f = 1), trial(f(1), f = 1, f = 2))\n"),
                ("fn f():\n    activate(f = ref(f),)\n", "fn f():\n    activate(f = ref(f))\n")):
            with self.subTest(text=with_comma):
                self.assertEqual(everything(parse(with_comma)), everything(parse(without)))
        for text in ("fn f(,):\n    1\n", "fn f():\n    f(,)\n", "fn f():\n    f(1,,)\n", "record R(,)\n",
                     "fn f():\n    activate(,)\n", "fn f():\n    ref(f,,)\n", "fn f():\n    catch(1,,)\n",
                     "fn f():\n    catch(,)\n", "fn f():\n    trial(f(),,)\n"):
            with self.subTest(text=text), self.assertRaises(SourceError):
                parse(text)

    def assertError(self, text, message, line, column):
        with self.assertRaisesRegex(SourceError, message) as caught:
            parse(text)
        self.assertEqual((caught.exception.line, caught.exception.column), (line, column))

    def test_errors_say_where(self):
        self.assertError("fn f():\n    (1,\n     g(2))\n", "", 3, 6)
        self.assertError("fn f():\n    (1,\n\t2)\n", "tabs are not allowed", 3, 1)
        self.assertError("fn f():\n    f(1, (2, 3)\nfn g():\n    1\n", "never closed", 2, 6)
        self.assertError("fn f(a):\n    a +\n    1\n", "newline", 2, 8)
        self.assertError("fn f(\n", "never closed", 1, 5)
        self.assertError("fn f():\n    1)\n    2\n", "unexpected", 2, 6)

    def test_only_brackets_continue_a_line(self):
        for text in ("fn f(a):\n    a +\n    1\n", "fn f(a):\n    a \\\n    + 1\n"):
            with self.subTest(text=text), self.assertRaises(SourceError):
                parse(text)

    def test_an_index_may_break(self):
        self.assertEqual(everything(parse("fn f(a):\n    a[\n1\n  ][0:\n1]\n")),
                         everything(parse("fn f(a):\n    a[1][0:1]\n")))

    def test_three_dots_stay_together(self):
        with self.assertRaises(SourceError):
            parse("record R(a..\n          .)\n")


class PrintTests(unittest.TestCase):
    def assertPrints(self, text):
        self.assertEqual(render_program(load(parse(text))), text)

    def test_the_limit(self):
        for size, broken in ((LIMIT, False), (LIMIT + 1, True)):
            word = "x" * (size - len('    ["", 1]'))
            line = f'    [\n        "{word}",\n        1,\n    ]' if broken else f'    ["{word}", 1]'
            with self.subTest(size=size):
                state = parse(f'fn f():\n    ["{word}", 1]\n')
                self.assertEqual(render(load(state), EntityID("f")), f"fn f():\n{line}\n")
                self.assertPrints(f"fn f():\n{line}\n")

    def test_one_part_for_each_line(self):
        a, b = "a" * 60, "b" * 60
        self.assertPrints(f'fn f(x):\n    [\n        "{a}",\n        [x, 1],\n        "{b}",\n    ]\n')
        self.assertPrints(f'fn f(x):\n    f(\n        "{a}",\n        "{b}"\n    )\n')
        self.assertPrints(f'fn f(x):\n    let y = f(1) + [\n        "{a}",\n        "{b}",\n    ] + [1, 2]\n    y\n')
        self.assertPrints(f'fn f(x):\n    [\n        f(\n            "{a}",\n            "{b}"\n        ),\n        1,\n    ]\n')

    def test_a_group_and_a_tuple_of_one(self):
        a = "a" * 92
        self.assertPrints(f'fn f(x):\n    (\n        x == "{a[:80]}"\n    ) == (1 == 2)\n')
        self.assertPrints(f'fn f(x):\n    [\n        "{a}a",\n    ]\n')
        self.assertPrints(f'fn f(x):\n    [\n        [\n            "{a[:84]}",\n            12345,\n        ],\n    ]\n')

    def test_declarations(self):
        names = [f"parameter_{at}" for at in range(8)]
        types = [f"{name}: int" for name in names]
        lines = ",\n    ".join(types)
        self.assertPrints(f"record R(\n    {lines}\n)\n")
        self.assertPrints(f"type T =\n    A(\n        {lines.replace(chr(10), chr(10) + '    ')}\n    )\n    B(x)\n")
        self.assertPrints(f"fn f(\n    {lines}\n) -> int:\n    1\n")
        values = ",\n    ".join(f'"{name * 2}"' for name in names)
        self.assertPrints(f"cell c: tuple = [\n    {values},\n]\n")

    def test_a_line_with_nothing_to_open(self):
        a = "a" * 120
        self.assertPrints(f'fn f():\n    "{a}"\n')
        self.assertPrints(f'fn f(x):\n    x == "{a}"\n')
        self.assertPrints(f'fn f(x):\n    if [] == "{a}":\n        1\n    else:\n        2\n')

    def test_wide_and_long_lines_are_fast(self):
        start = perf_counter()
        for text in ("[" + ", ".join(f"[a, {at}]" for at in range(5000)) + "]", " ++ ".join(["[a, b]"] * 90)):
            self.assertPrints(render_program(load(parse(f"fn f(a, b):\n    {text}\n"))))
        self.assertLess(perf_counter() - start, 20)

    def test_parts_on_one_line(self):
        """They stay together as long as they fit."""
        for size, broken in ((LIMIT, False), (LIMIT + 1, True)):
            word = "x" * (size - 8 - len('"", 1'))
            inside = f'"{word}",\n        1' if broken else f'"{word}", 1'
            with self.subTest(size=size):
                self.assertPrints(f"fn f(x):\n    x[1] == f(\n        {inside}\n    )\n")

    def test_a_list_has_a_line_for_each_part(self):
        """Also where all parts would fit on one line, unlike the parts of a call."""
        a = "a" * 80
        self.assertPrints(f'fn f(x):\n    x[1] == [\n        "{a}",\n        1,\n        ...x,\n    ]\n')
        self.assertPrints(f'fn f(x):\n    x[1] == x(\n        "{a}", 1, x\n    )\n')

    def test_an_index_never_opens(self):
        for value in ("x", "x[1]", "f(1)", "`x y`", "x_", "x1", '"b"'):
            line = f'    {value}["{"a" * 100}"]\n'
            with self.subTest(value=value):
                self.assertPrints(f"fn f(x, x_, x1, `x y`):\n{line}")

    def test_a_part_with_its_comma_at_the_limit(self):
        for size, opens in ((LIMIT, False), (LIMIT + 1, True)):
            word = "x" * (size - 8 - len('["", 12345],'))
            part = f'[\n            "{word}",\n            12345,\n        ],' if opens else f'["{word}", 12345],'
            with self.subTest(size=size):
                self.assertPrints(f"fn f(x):\n    [\n        x,\n        {part}\n        x,\n    ]\n")

    def test_the_longest_group_opens(self):
        a, b = "a" * 60, "b" * 20
        self.assertPrints(f'fn f(x):\n    [\n        "{a}",\n        1,\n    ] ++ ["{b}", 2] ++ ["{b}", 3]\n')
        self.assertPrints(f'fn f(x):\n    ["{b}", 2] ++ [\n        "{a}",\n        1,\n    ] ++ ["{b}", 3]\n')

    def test_every_kind_of_call_has_no_last_comma(self):
        a, b = "a" * 60, "b" * 60
        for name in ("f", "f_", "`f(`", "f1", "ff"):
            with self.subTest(name=name):
                self.assertPrints(f'fn {name}(x):\n    {name}(\n        "{a}",\n        "{b}"\n    )\n')
        self.assertPrints(f'fn f(x):\n    x == [\n        "{a}",\n        "{b}",\n    ]\n')

    def test_a_small_group_stays_closed(self):
        a = "a" * 100
        for inside, opens in (("1234567", False), ("12345678", True)):
            text = f"(\n        {inside}\n    )" if opens else f"({inside})"
            with self.subTest(inside=inside):
                self.assertPrints(f'fn f(x):\n    "{a}" ++ x{text}\n')

    def test_deep_data_grows_no_faster_than_its_depth(self):
        for depth in (18, 19, 30, 100):
            text = "1" + "2" * 100
            for _ in range(depth):
                text = f"[{text}]"
            printed = render_program(load(parse(f"cell c: tuple = {text}\n")))
            with self.subTest(depth=depth):
                self.assertEqual(printed.count("[\n"), min(depth, 20))
                self.assertEqual(render_program(load(parse(printed))), printed)

    def test_text_that_looks_like_parentheses(self):
        self.assertPrints(f'fn f():\n    [\n        "{"(,)" * 20}",\n        "{"a" * 40}",\n    ]\n')
        self.assertPrints(f'fn f(`{"(,)" * 20}`):\n    [\n        `{"(,)" * 20}`,\n        "{"a" * 40}",\n    ]\n')


class GeneratedTests(unittest.TestCase):
    def expression(self, rng, size):
        if size < 2:
            return rng.choice(("x", "y", "1", "()", '"),("', "`a(,b`", f'"{"w" * rng.randint(1, 30)}"', "(1,)"))
        parts = [self.expression(rng, size // 3) for _ in range(rng.randint(1, 5))]
        return rng.choice((
            f"({', '.join(parts)},)", f"({', '.join(parts)},)", f"f({', '.join(parts)})", f"y({', '.join(parts)})",
            f"({parts[0]} ++ {parts[-1]})", f"({parts[0]} == {parts[-1]} and x)", f"len({parts[0]})",
            f"({parts[0]} if x else {parts[-1]})", f"({parts[0]})[1]", f'(fn(a, b): (a, "{"w" * size}", b))',
            f"(closure(a) captures(x, y, `a(,b`): {parts[0]})", f"catch({parts[0]}, \"a\")", f'quote(f(1, "{"w" * size}", unquote(x)))'))

    def program(self, rng):
        lines = []
        for _ in range(3):
            value, size = self.expression(rng, rng.choice((3, 9, 27, 81))), rng.random()
            lines.append(f"let z = {value}" if size < .4 else f"c = {value}" if size < .7 else value)
        return "cell c: int = 0\nfn f(x, y, `a(,b`):\n" + "".join(f"    {line}\n" for line in lines) + "    1\n"

    def check(self, state):
        """Printing is a fixed point, breaks mean nothing, and a long line has no group left to open."""
        text = render_program(state)
        again = parse(text)
        self.assertEqual(render_program(load(again)), text)
        self.assertEqual(everything(parse(spread(text))), everything(again))
        for line in text.splitlines():
            if len(line) > LIMIT and not line.startswith("#"):
                bare = re.sub(r'"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`', "_", line)
                found = [] if len(line) - len(line.lstrip()) > DEEP else re.findall(r"\(([^()\[\]]*)\)", bare)
                found += [] if found else re.findall(r"(?:^|[ (\[.])\[([^()\[\]]*)\]", bare)
                self.assertLess(max(map(len, found), default=0), SMALL, line)
        return text.count("(\n") + text.count("[\n")

    def test_generated_programs(self):
        opened = 0
        for seed in range(300):
            with self.subTest(seed=seed):
                text = self.program(random.Random(seed))
                self.assertEqual(code(parse(render_program(load(parse(text))))), code(parse(text)))
                opened += self.check(load(parse(text)))
        self.assertGreater(opened, 400)

    def test_typed_programs(self):
        rng = random.Random(300)
        for _ in range(30):
            text = Writer(rng).program()[0]
            state = parse(text)
            self.assertEqual(everything(parse(spread(text))), everything(state))
            self.check(load(state))

    def test_the_corpus(self):
        for example in EXAMPLES:
            with self.subTest(example=example.name):
                state = load(example.program)
                text = render_program(state)
                program = parse(text, base=example.program)
                self.assertEqual(render_program(load(program)), text)
                self.assertEqual(everything(parse(spread(text), base=example.program)), everything(program))

    def test_the_compiler_function(self):
        text = (Path(__file__).parents[1] / "experiments/lower_op.shear").read_text()
        self.assertLessEqual(max(map(len, text.splitlines())), LIMIT)
        self.assertGreater(self.check(load(parse(text))), 5)


if __name__ == "__main__":
    unittest.main()
