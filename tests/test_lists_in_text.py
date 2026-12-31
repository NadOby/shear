"""GH-306: lists in [ ], ``...``, shapes in capitals and several conditions (docs/syntax.md)."""

import random
import unittest
from pathlib import Path
from time import perf_counter

from shear import ContractRejected, EntityID, State, canonical_serialize, canonicalize
from shear.conditions import Clauses
from shear.lang import Function, function_of, load, run
from shear.reconcile import reconcile
from shear.runtime import Runtime
from shear.syntax import SourceError, parse, render, render_program
from shear.syntax.types import Signature, signature_relation, tag_of
from shear.values import Value

F = EntityID("f")
CODE = """\
type Instruction =
    EVAL(code)
    CALL(target, count: int, note?)
    TRY(kinds...)
    FILL(a, b, rest...)
    POP
    Nil

type Other =
    CALL(a)
    POP(a, b)
    Leaf(value)

record Pair(left, right)

"""


def everything(state):
    return {entity: canonical_serialize(value.content) for entity, value in state.values.items()}


def body(text, params="a, b, c", types=""):
    return function_of(parse(f"{types}fn f({params}):\n    {text}\n").values[F]).body


def printed(node, params=("a", "b", "c"), types="", more=""):
    """The body of ``f`` as text, after checking that it reads back as the same text."""
    state = parse(f"{types}{more}fn f():\n    1\n")
    state = State.create({**state.values, F: Value.create(F, Function(params, node))}, state.ownership)
    text = render_program(load(state))
    assert render_program(load(parse(text))) == text, text
    return render(load(state), F).split("\n", 1)[1].strip()


def lit(value):
    return "lit", value


A, B, C = (("arg", name) for name in "abc")


class ListTests(unittest.TestCase):
    def test_the_old_spelling_reads_the_same(self):
        for new, old in (
                ("[]", "()"), ("[a]", "(a,)"), ("[a, b]", "(a, b)"), ("[a, b,]", "(a, b,)"),
                ("[[], [[1]]]", "((), ((1,),))"), ("[(a), (a + b) * c]", "(a, (a + b) * c)"),
                ("[a, b][0]", "(a, b)[0]"), ("[a][0][1:2]", "(a,)[0][1:2]"), ("a([])", "a(())"),
                ("[1] ++ a", "(1,) ++ a"), ("raw([\"lit\", [1]])", 'raw(("lit", (1,)))'),
                ("quote([a, unquote(b)])", "quote((a, unquote(b)))"), ("fn(x): [x]", "fn(x): (x,)")):
            with self.subTest(new=new):
                self.assertEqual(body(new), body(old))
        self.assertEqual(everything(parse("cell c: tuple = [1, [2], []]\n")),
                         everything(parse("cell c: tuple = (1, (2,), ())\n")))

    def test_lists_print_in_brackets(self):
        for text in ("[]", "[a]", "[a, [b, []]]", "a([a], [])", "[a, b][0]", "[a][:1]", "[a] ++ [b]",
                     "a([c] if b else [])", "[a if b else c, a == b]", "not [a]", "quote([a, unquote(b)])"):
            with self.subTest(text=text):
                self.assertEqual(printed(body(text)), text)

    def test_mistakes(self):
        for text, message in (
                ("[,]", "unexpected ','"), ("[a,,]", "unexpected ','"), ("[a b]", "expected ']'"),
                ("[a", "never closed"), ("[a)", "'\\[' is never closed"), ("(a]", "'\\(' is never closed"), ("[...]", "unexpected ']'"),
                ("[...a]", "a list of one spread value is that value"), ("[..a]", "unexpected '..'"),
                ("...a", "unexpected '..'"), ("[.. .a]", "unexpected '..'"), ("a(...b)", "unexpected '..'"),
                ("(...a, b)", "unexpected '..'"), ("raw([...a])", "expected a data literal"),
                ("raw(+)", "expected a data literal"), ("raw(+ 1])", "expected a data literal"), ("raw(`[`)", "expected a data literal")):
            with self.subTest(text=text), self.assertRaisesRegex(SourceError, message):
                body(text)
        with self.assertRaises(SourceError) as caught:
            body("[a, [...b]]")
        self.assertEqual((caught.exception.line, caught.exception.column), (2, 9))


class SpreadTests(unittest.TestCase):
    def test_what_it_means(self):
        for new, old in (
                ("[a, ...b]", "[a] ++ b"), ("[...a, b]", "a ++ [b]"), ("[...a, ...b]", "a ++ b"),
                ("[1, 2, ...a, 3, ...b, ...c, 4]", "[1, 2] ++ a ++ [3] ++ b ++ c ++ [4]"),
                ("[a, ...[b, ...c]]", "[a] ++ ([b] ++ c)"), ("[a, ...b if c else a]", "[a] ++ (b if c else a)"),
                ("[a, ...b ++ c]", "[a] ++ (b ++ c)"), ("[...a, [...b, c]]", "a ++ [b ++ [c]]"),
                ("[a, ...b,]", "[a] ++ b"), ("[...[], a]", "[] ++ [a]")):
            with self.subTest(new=new):
                self.assertEqual(body(new), body(old))

    def test_it_runs_as_the_list(self):
        runtime = Runtime(load(parse("fn f(a, b):\n    [1, ...a, a, ...b, ...a, 2]\n")))
        self.assertEqual(canonicalize(run(runtime, F, (3, 4), ())), canonicalize((1, 3, 4, (3, 4), 3, 4, 2)))

    def test_when_it_prints(self):
        """Only if a list is written out, and never where the text would give other code."""
        for old, text in (
                ("[a] ++ b", "[a, ...b]"), ("a ++ [b]", "[...a, b]"), ("a ++ b", "a ++ b"), ("a ++ b ++ c", "a ++ b ++ c"),
                ("a ++ b ++ [1, 2] ++ c", "[...a, ...b, 1, 2, ...c]"), ("[a] ++ (b ++ c)", "[a, ...(b ++ c)]"),
                ("[a] ++ ([b] ++ c)", "[a, ...[b, ...c]]"), ("[a] ++ [b]", "[a] ++ [b]"), ("[] ++ a", "[] ++ a"),
                ("a ++ []", "a ++ []"), ("[a] ++ [b] ++ c", "[a] ++ [b] ++ c"), ("[a] ++ b ++ []", "[a] ++ b ++ []"),
                ("[a] ++ (b if c else a)", "[a, ...(b if c else a)]"), ("([a] ++ b)[0]", "[a, ...b][0]"),
                ("a + b ++ c", "a + b ++ c"), ("[a if b else c] ++ a", "[a if b else c, ...a]"),
                ("[a] ++ a(1) ++ b[1]", "[a, ...a(1), ...b[1]]"), ("a + ([a] ++ b)", "a + [a, ...b]"),
                ("quote([a] ++ b)", "quote([a, ...b])"), ("a ++ (b ++ [c])", "a ++ [...b, c]")):
            with self.subTest(old=old):
                self.assertEqual(printed(body(old)), text)
                self.assertEqual(body(text), body(old))

    def test_a_literal_list_prints_like_a_written_one(self):
        self.assertEqual(printed(("concat", lit((1, (2,))), A)), "[1, [2], ...a]")
        self.assertEqual(printed(("concat", lit((1,)), lit((2,)))), "[1] ++ [2]")
        self.assertEqual(printed(("concat", lit(()), A)), "[] ++ a")
        # This literal is code, which prints as a quote.
        self.assertEqual(printed(("concat", lit(("arg", "x")), A)), "quote(x) ++ a")
        self.assertEqual(printed(("concat", ("tuple", A), lit(("arg", "x")))), "[a, ...quote(x)]")

    def test_deep_and_long_joins(self):
        deep, long, data = A, A, "1"
        for at in range(100):
            deep = "concat", ("tuple", B), deep
            data = f"[{data}]"
        self.assertEqual("".join(printed(deep).split()).replace(",]", "]"), "[b,..." * 100 + "a" + "]" * 100)
        self.assertEqual("".join(printed(body(data)).split()).replace(",]", "]"), data)
        code = lit(("add", *[("arg", "x")] * 2))
        start = perf_counter()
        for at in range(200):
            long = "concat", long, code if at % 2 else B
        self.assertEqual(" ".join(printed(long).split()).replace("( ", "(").replace(" )", ")"), "a" + " ++ b ++ quote(x + x)" * 100)
        parts = ["1"] * 20_000
        self.assertEqual(len(body(f"[{', '.join(parts)}]")), 20_001)
        self.assertLess(perf_counter() - start, 10)

    def test_a_literal_in_a_quote_is_not_a_list(self):
        self.assertEqual(printed(("quote", ("concat", A, lit((1, 2))))),
                         'raw(["quote", ["concat", ["arg", "a"], ["lit", [1, 2]]]])')

    def test_a_broken_join_prints_as_raw(self):
        self.assertEqual(printed(("concat", ("tuple", A))), 'raw(["concat", ["tuple", ["arg", "a"]]])')
        self.assertEqual(printed(("concat", ("tuple", A), ("concat", B))),
                         '[a, ...raw(["concat", ["arg", "b"]])]')


class CapitalTests(unittest.TestCase):
    def test_the_first_part(self):
        for name, tag in (("EVAL", "EVAL"), ("Eval", "eval"), ("QUOTE", "QUOTE"), ("eVAL", "eVAL"), ("A", "a"),
                          ("AB", "AB"), ("A1", "a1"), ("A_", "a_"), ("LOOP_END", "LOOP_END"), ("X2Y", "X2Y"),
                          ("aB", "aB"), ("Ab", "ab"), ("ÄÖ", "ÄÖ"), ("ABc", "aBc"), ("x", "x")):
            with self.subTest(name=name):
                self.assertEqual(tag_of(name), tag)

    def test_shapes_of_both_kinds_are_apart(self):
        types = "type T =\n    QUOTE(a)\n    Quote(a)\n"
        self.assertEqual(body("[QUOTE(1), Quote(1)]", types=types), body('[["QUOTE", 1], ["quote", 1]]'))
        text = types + "\nfn f(t: T):\n    match t:\n        QUOTE:\n            t.a\n        Quote:\n            1\n"
        self.assertEqual(render_program(load(parse(text))), text)

    def test_a_shape_without_parts(self):
        self.assertEqual(body("[POP, POP(), Nil, Nil()]", types=CODE), body('[["POP"], ["POP"], ["nil"], ["nil"]]'))
        self.assertEqual(everything(parse("type T =\n    POP()\n    A(x)\n")), everything(parse("type T =\n    POP\n    A(x)\n")))
        for text, message in (("EVAL", "'EVAL' takes 1 part in parentheses"), ("TRY", "'TRY' takes any number of parts in parentheses"),
                              ("Pair", "'Pair' takes 2 parts"), ("POP(1)", "'POP' takes no parts or 2 parts$"), ("CALL()", "'CALL' takes 2 to 3 parts or 1 part$"), ("EVLA(1)", "unknown name 'EVLA'"),
                              ("PUP", "unknown name 'PUP'"), ("FILL(1)", "takes at least 2 parts$")):
            with self.subTest(text=text), self.assertRaisesRegex(SourceError, message):
                body(text, types=CODE)

    def test_a_list_prints_as_its_shape(self):
        for old, text in (
                ('["EVAL", a]', "EVAL(a)"), ('["POP"]', "POP"), ('["nil"]', "Nil"), ('["leaf", 1]', "Leaf(1)"),
                ('["TRY"]', "TRY()"), ('["TRY", 1, 2, 3]', "TRY(1, 2, 3)"), ('["CALL", 1]', "CALL(1)"),
                ('["CALL", 1, 2, 3]', "CALL(1, 2, 3)"), ('["POP", 1, 2]', "POP(1, 2)"),
                ('["EVAL"]', '["EVAL"]'), ('["EVAL", 1, 2]', '["EVAL", 1, 2]'), ('["POP", 1]', '["POP", 1]'),
                ('["eval", 1]', '["eval", 1]'), ("[a, 1]", "[a, 1]"), ("[1, 1]", "[1, 1]"), ("[]", "[]"),
                ('[["EVAL", ["POP"]]] ++ a', "[EVAL(POP), ...a]"), ('["EVAL", a][0]', "EVAL(a)[0]"),
                ('quote(["EVAL", a])', 'quote(["EVAL", a])'), ('quote(unquote(["EVAL", a]))', "quote(unquote(EVAL(a)))"),
                ('fn(a): ["POP"]', 'fn(a): ["POP"]'), ('["EVAL"] ++ a', '["EVAL", ...a]'), ("[a, b]", "[a, b]")):
            with self.subTest(old=old):
                self.assertEqual(printed(body(old), types=CODE), text)
                self.assertEqual(body(text, types=CODE), body(old))
        self.assertEqual(printed(lit((("POP",), ("EVAL", 1)))), '[["POP"], ["EVAL", 1]]')
        self.assertEqual(printed(lit((("POP",), ("EVAL", 1))), types=CODE), "[POP, EVAL(1)]")

    def test_shapes_with_unusual_names(self):
        types = "type T =\n    `a b`(x)\n    `if`\n\ntype U =\n    TRY(a)\n    `F`\n    B(x?)\n\ntype V =\n    TRY\n    f\n    b\n\n"
        for old, text in (('["a b", 1]', "`a b`(1)"), ('["if"]', "`if`"), ('["TRY"]', "TRY"), ('["TRY", 1]', "TRY(1)"),
                          ('["f"]', "F"), ('["b"]', "B()"), ('["b", 1]', "B(1)")):
            with self.subTest(old=old):
                self.assertEqual(printed(body(old), types=types), text)
                self.assertEqual(body(text, types=types), body(old))

    def test_data_keeps_its_lists(self):
        text = CODE.replace("record", 'record') + 'cell c: tuple = ["POP"]\n'
        self.assertIn('cell c: tuple = ["POP"]\n', render_program(load(parse(text))))

    def test_a_name_with_two_meanings(self):
        cell, function = "cell POP: int = 1\n", "fn POP():\n    1\n"
        for params, more, text, other in (
                ("POP", "", "POP", "a local name"), ("POP", "", "POP()", "a local name"), ("EVAL", "", "EVAL(1)", "a local name"),
                ("Pair", "", "Pair", "a local name"), ("a", cell, "POP", "a cell"), ("a", function, "POP()", "a function")):
            with self.subTest(text=text, other=other), self.assertRaisesRegex(
                    SourceError, f"is both a shape and {other}; rename one of them"):
                body(text, params, CODE + more)
        # Where only one of them can be meant, there is no mistake.
        self.assertEqual(body("POP = 2", types=CODE + cell), ("write", "POP", lit(2)))
        self.assertEqual(body("ref(POP)", types=CODE + function), ("ref", "POP"))
        self.assertEqual(body("quote(POP)", types=CODE + function.replace("POP", "g")), ("quote", ("arg", "POP")))

    def test_a_name_with_two_meanings_still_prints(self):
        local = ("arg", "POP")
        self.assertEqual(printed(local, ("POP",), CODE), 'raw(["arg", "POP"])')
        self.assertEqual(printed(("apply", local, lit(1)), ("POP",), CODE), 'apply(raw(["arg", "POP"]), [1])')
        self.assertEqual(printed(("tuple", lit("POP")), ("POP",), CODE), '["POP"]')
        self.assertEqual(printed(("tuple", lit("nil")), ("POP",), CODE), "Nil")
        self.assertEqual(printed(("tuple", lit("nil"), lit("POP")), ("POP",), CODE), '["nil", "POP"]')

    def test_a_record_with_the_name_of_a_shape(self):
        """The name builds the record, so the shape prints as a list."""
        types = "type U = int\n\ntype T =\n    Both(x)\n    U\n\nrecord Both(y)\n\n"
        self.assertEqual(body("Both(1)", types=types), body("[1]"))
        self.assertEqual(printed(("tuple", lit("both"), lit(1)), types=types), '["both", 1]')
        self.assertEqual(printed(("arg", "Both"), ("Both",), types), 'raw(["arg", "Both"])')
        self.assertEqual(printed(("tuple", lit("u")), types=types), "U")
        self.assertEqual(printed(("tuple", lit("u")), types="type T =\n    U\n\nrecord U(y)\n\n"), '["u"]')
        # The name of a union means nothing in code.
        union = types.replace("    U\n", "")
        self.assertEqual(printed(("arg", "U"), ("U",), union), "U")

    def test_a_cell_or_function_with_the_name_of_a_shape_still_prints(self):
        for more, use, text in (("cell POP: int = 1\n", ("read", "POP"), 'raw(["read", "POP"])'),
                                ("fn POP():\n    1\n", ("call", "POP"), 'raw(["call", "POP"])'),
                                ("fn POP():\n    1\n", ("ref", "POP"), "ref(POP)")):
            with self.subTest(use=use):
                state = parse(f"{more}fn f():\n    {'ref(POP)' if 'fn' in more else 'POP'}\n")
                values = {**state.values, **parse(CODE).values}
                values[F] = Value.create(F, Function((), ("tuple", use, ("tuple", lit("POP")))))
                graph = load(State.create(values, state.ownership))
                self.assertEqual(render(graph, F), f'fn f():\n    [{text}, ["POP"]]\n')
                self.assertEqual(render_program(load(parse(render_program(graph)))), render_program(graph))

    def test_an_edit_of_the_text(self):
        text = CODE + "fn f(a):\n    [EVAL(a), POP]\n"
        graph = load(parse(text))
        self.assertEqual(render_program(graph), text)
        edited = reconcile(graph, text.replace("POP]", "...a, POP]")).destination
        self.assertEqual(render(edited, F), "fn f(a):\n    [EVAL(a), ...a, POP]\n")


class ConditionTests(unittest.TestCase):
    TYPES = "type T =\n    Leaf(value: int)\n    Node(left: int, right: int)\n\n"

    def program(self, *lines, params="a: int, b: int"):
        return parse(self.TYPES + f"fn f({params}):\n    with {{\n" + "".join(f"        {line},\n" for line in lines)
                     + "    }\n    1\n")

    def test_lines_are_joined(self):
        for several, one in (
                (("requires: a < b", "requires: b < 5"), ("requires: a < b and b < 5",)),
                (("requires: a < b", "requires: b < 5", "requires: a == 1 or b == 1"),
                 ("requires: a < b and (b < 5 and (a == 1 or b == 1))",)),
                (("requires: a < b", "guarantees: result == 1", "requires: b < 5", "guarantees: a < result"),
                 ("requires: a < b and b < 5", "guarantees: result == 1 and a < result"))):
            with self.subTest(several=several):
                self.assertEqual(self.program(*several), self.program(*one))
        self.assertNotEqual(self.program("requires: a < b", "requires: b < 5"),
                            self.program("requires: b < 5", "requires: a < b"))

    def test_each_part_prints_on_its_own_line(self):
        for lines in (("requires: a < b",), ("requires: a < b", "requires: b < 5", "requires: a == 1 or b == 1"),
                      ("requires: a < b", "requires: a", "requires: b"),
                      ("requires: true", "requires: a < b", "guarantees: result == 1", "guarantees: a < b",
                       "on_unknown: check")):
            with self.subTest(lines=lines):
                state = self.program(*lines)
                text = render_program(load(state))
                self.assertIn("".join(f"        {line},\n" for line in lines), text)
                self.assertEqual(everything(parse(text)), everything(state))

    def test_a_group_on_the_left_stays_together(self):
        state = self.program("requires: (a < b and b < 5) and a == 1")
        text = render_program(load(state))
        self.assertIn("        requires: a < b and b < 5,\n        requires: a == 1,\n", text)
        self.assertEqual(everything(parse(text)), everything(state))

    def test_a_line_may_rely_on_those_before(self):
        lines = 'requires: t[0] == "node"', "requires: t.left < t.right", "guarantees: result == 1"
        state = self.program(*lines, params="t: T")
        self.assertIn("        requires: t.left < t.right,\n", render_program(load(state)))
        self.assertEqual(everything(parse(render_program(load(state)))), everything(state))
        for wrong in (("requires: t.left < 1", 'requires: t[0] == "node"'),
                      ('requires: t[0] == "node"', "guarantees: t.left < 1")):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(SourceError, "may have any shape"):
                self.program(*wrong, params="t: T")

    def test_a_condition_with_code_as_data(self):
        """``quote`` is not part of conditions, so the literal prints as a list."""
        state = self.program("requires: a == 1", params="a")
        name = EntityID("f.signature")
        made = signature_relation(F, Signature((("a", None),), None, Clauses(("eq", ("arg", "a"), lit(("lit", 1))))))
        state = State.create({**state.values, name: Value.create(name, made)}, state.ownership)
        text = render_program(load(state))
        self.assertIn('requires: a == ["lit", 1],', text)
        self.assertEqual(render_program(load(parse(text))), text)

    def test_mistakes(self):
        for lines, message in ((("requires: a < b", "requires: f(1, 2)"), "cannot call a function"),
                               (("requires: a < b", "requires: result == 1"), "result"),
                               (("on_unknown: check", "requires: a < b", "on_unknown: refuse"), "already written")):
            with self.subTest(lines=lines), self.assertRaisesRegex(SourceError, message):
                self.program(*lines)


class InstructionTests(unittest.TestCase):
    """The compiler functions in ``experiments/lower_op.shear`` return lists of instructions."""

    def test_a_wrong_instruction_is_refused(self):
        text = (Path(__file__).parents[1] / "experiments/lower_op.shear").read_text()
        Runtime(load(parse(text)))
        for right, wrong in (("CALL(e.target, len(e.args)), END", '["CALLED", e.target, len(e.args)], END'),
                             ("CALL(e.target, len(e.args)), END", '["CALL", e.target], END'),
                             ("CALL(e.target, len(e.args)), END", "CALL(e.target, e), END"),
                             ("[RAISE(problem), END]", "[RAISE(problem), 1]"),
                             ("[GOTO(child(e[i], mode))]", "GOTO(child(e[i], mode))"), ("REFCHECK,", '["REFCHEK"],')):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ContractRejected, "promises Instructions"):
                self.assertIn(right, text)
                Runtime(load(parse(text.replace(right, wrong))))


class GeneratedTests(unittest.TestCase):
    TAGS = "EVAL", "CALL", "TRY", "POP", "nil", "leaf", "x"

    def node(self, rng, depth):
        roll = rng.random()
        if depth <= 0 or roll < .15:
            return rng.choice((A, B, C, ("arg", "POP"), lit(1), lit(()), lit((1, 2)), lit(("POP",)), lit(("lit", 1)),
                               lit((("EVAL", 1), ("add", 1))), ("tuple",)))
        parts = [self.node(rng, depth - 1) for _ in range(rng.randrange(4))]
        if roll < .3:
            return ("tuple", *parts)
        if roll < .5:
            return ("tuple", lit(rng.choice(self.TAGS)), *parts)
        if roll < .85:
            return "concat", self.node(rng, depth - 1), self.node(rng, depth - 1)
        return rng.choice((("if", A, self.node(rng, depth - 1), self.node(rng, depth - 1)), ("item", self.node(rng, depth - 1), lit(0)),
                           ("quote", ("concat", ("tuple", lit("POP")), ("unquote", self.node(rng, depth - 1)))), ("apply", A, *parts)))

    def plain(self, node):
        """``node`` with each literal list as the code that builds it, unless that is code itself."""
        if not isinstance(node, tuple):
            return node
        if node == ("quote", lit(1)):
            return lit(lit(1))
        if node[0] == "apply":  # prints as a call of a name, or with its arguments in a list
            return "applyv", self.plain(node[1]), self.plain(("tuple", *node[2:]))
        if node[0] == "lit":
            return ("tuple", *(self.plain(lit(part)) for part in node[1])) if isinstance(node[1], tuple) and node[1] != ("lit", 1) \
                else node
        return tuple(self.plain(part) for part in node)

    def test_random_lists(self):
        rng, params = random.Random(306), ("a", "b", "c", "POP")
        seen = dict.fromkeys(("...", "POP", "EVAL(", '["EVAL"', " ++ ", "raw("), 0)
        for types in ("", CODE, CODE.replace("POP", "PUSH")):
            state = parse(types + "fn f():\n    1\n")
            nodes = {EntityID(f"f{at}"): self.node(rng, 4) for at in range(400)}
            state = State.create({**state.values, **{
                name: Value.create(name, Function(params, node)) for name, node in nodes.items()}}, state.ownership)
            text = render_program(load(state))
            again = parse(text)
            self.assertEqual(render_program(load(again)), text)
            for name, node in nodes.items():
                with self.subTest(name=name.value, types=types):
                    self.assertEqual(self.plain(function_of(again.values[name]).body), self.plain(node))
            for part in seen:
                seen[part] += text.count(part)
        self.assertGreater(min(seen.values()), 100, seen)


if __name__ == "__main__":
    unittest.main()
