"""What is known about names and which stored types count, beyond the frozen acceptance of GH-298."""

import unittest
from time import perf_counter

from shear import AnyOf, EntityID, IsKind, Named, OneOf, State, Value
from shear.canonical import CanonicalNode
from shear.lang import load
from shear.relations import relation_of
from shear.syntax import SourceError, parse, render, render_program
from tests.test_types_in_text import EDGE, NOTE, TREE, code

F = EntityID("f")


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

    def test_a_name_loses_what_was_known(self):
        """These print with numbers: a field name here would be wrong."""
        for lines in ('    let op = t[0]\n    let t = u\n    if op == "leaf":\n        t[1]\n    else:\n        0\n',
                      "    closure(t) captures(): t[1]\n",
                      "    let r = closure(e) captures(): e[0]\n    e.to\n",
                      '    let op = t[0]\n    closure(t) captures(op): 0 if op == "leaf" and t[1] == 1 else 1\n',
                      '    let op = t[0]\n    closure(op) captures(t): 0 if op == "leaf" and t[1] == 1 else 1\n',
                      "    match t:\n        Leaf:\n            let t = u\n            t[1]\n        else:\n            0\n",
                      "    (quote(t[1]), quote(e[0]), fn(e): e[0])\n"):
            text = TREE + EDGE + "fn f(t: Tree, u: Tree, e: Edge):\n" + lines
            with self.subTest(lines=lines):
                self.assertTrue(render(load(parse(text)), F).endswith("e: Edge):\n" + lines))

    def test_only_its_own_failure_ends_a_match(self):
        cases = "".join(f"        {name}:\n            1\n" for name in ("Leaf", "Node", "Many", "Note", "Empty"))
        for failure in ('raise("no_shape", u)', 'raise("no_shapes", t)', 'raise("no_shape", t[0])'):
            lines = f"    match t:\n{cases}        else:\n            {failure}\n"
            with self.subTest(failure=failure):
                state = load(parse(TREE + "fn f(t: Tree, u):\n" + lines))
                self.assertTrue(render(state, F).endswith(lines))

    def test_a_shape_never_changes_code_as_data(self):
        """In a quote or an ``fn`` body the name is a parameter, with or without the type."""
        types = "record R(a)\ntype T =\n    A(x)\n"
        lines = "fn f(x):\n    (fn(A): A(1, 2), fn(R): R(1, 2), quote(A(1, 2)))\n"
        self.assertEqual(code(parse(types + lines)), code(parse(lines)))
        self.assertEqual(render(load(parse(types + lines)), F), lines)
        self.assertEqual(code(parse(types + "fn f(A):\n    A(1, 2)\n")), code(parse("fn f(A):\n    A(1, 2)\n")))

    def test_else_is_a_word(self):
        with self.assertRaisesRegex(SourceError, "has no shape 'else'"):
            parse(TREE + 'fn f(t: Tree):\n    match t:\n        Leaf:\n            1\n        "else":\n            2\n')


class StoredTests(unittest.TestCase):
    """What a state must hold for its names to be used."""

    TEXT = EDGE + "fn f(e: Edge):\n    e.to\n"

    def names(self, state, kind="type"):
        return [entity for entity, value in state.values.items() if (found := relation_of(value)) and found.kind == kind]

    def test_a_signature_belongs_to_its_parameters(self):
        state, other = parse(self.TEXT), parse(EDGE + "fn f(x):\n    x[0]\n")
        [signature] = self.names(state, "signature")
        mixed = State.create({**other.values, signature: state.values[signature]})
        self.assertEqual(render(load(mixed), F), "fn f(x):\n    x[0]\n")

    def test_two_descriptions_of_a_type_are_none(self):
        state = parse(self.TEXT)
        [names] = self.names(state)
        twin = EntityID("twin")
        mixed = State.create({**state.values, twin: Value.create(twin, relation_of(state.values[names]))})
        self.assertTrue(render(load(mixed), F).endswith("    e[0]\n"))

    def test_a_declaration_replaces_the_one_in_the_base(self):
        base = parse(self.TEXT + "fn g() -> Edge:\n    ()\n")
        renamed = parse("record Edge(target: str, tier: int in 0.., score: int)\n", base)
        self.assertEqual(len(self.names(renamed)), 1)
        self.assertEqual(render(load(renamed), F), NOTE + "\nfn f(e: Edge):\n    e.target\n")
        plain = parse("fn f(e):\n    e[0]\n", base)
        self.assertEqual(render(load(plain), F), "fn f(e):\n    e[0]\n")
        self.assertEqual(len(self.names(plain, "signature")), 1)  # that of g
        self.assertEqual(code(parse("fn h():\n    g().tier\n", base))[EntityID("h")].body, ("item", ("call", "g"), ("lit", 1)))
        with self.assertRaisesRegex(SourceError, "is not known here"):
            parse("fn g():\n    ()\nfn h():\n    g().tier\n", base)

    def test_a_malformed_constraint_does_not_stop_printing(self):
        state = load(parse(self.TEXT))
        for payload in (("is_kind", "zork"), ("zork", 1), (), ("named",), ("all_of", 1), ("part", 0)):
            bad = EntityID("bad")
            mixed = State.create({**state.values, bad: Value.create(bad, CanonicalNode(("node", "constraint", payload)))},
                                 state.ownership)
            with self.subTest(payload=payload):
                self.assertEqual(render(mixed, F), render(state, F))
                self.assertEqual(render_program(mixed), render_program(state))

    def test_a_long_chain_that_cannot_be_written_is_fast(self):
        names = [EntityID(f"t{index}") for index in range(300)]
        chain = {name: AnyOf(Named(after), OneOf(0)) for name, after in zip(names, names[1:])} | {names[-1]: IsKind("map")}
        state = State.create({name: Value.create(name, constraint) for name, constraint in chain.items()})
        start = perf_counter()
        self.assertEqual(render_program(state).count("not expressible"), 300)
        self.assertLess(perf_counter() - start, 4)


if __name__ == "__main__":
    unittest.main()
