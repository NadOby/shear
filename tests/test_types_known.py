"""What is known about names and which stored types count, beyond the frozen acceptance of GH-298."""

import unittest
from dataclasses import FrozenInstanceError
from time import process_time

from shear import AllOf, AnyOf, EntityID, IsKind, Length, Named, OneOf, Part, State, Value
from shear.constraints import Constraint
from shear.canonical import CanonicalNode
from shear.lang import load
from shear.relations import Relation, relation_of
from shear.syntax import SourceError, parse, render, render_program
from shear.syntax.types import (Described, Field, Known, Shape, Signature, Type, named_type, read, signature_relation,
                                tag_test, type_relation, type_text)
from tests.test_types_in_text import EDGE, TREE, code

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
        lines = "fn f(r: R):\n    [r.function, r.in, r.`a b`, r.not]\n"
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
                      "    [quote(t[1]), quote(e[0]), fn(e): e[0]]\n"):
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
        lines = "fn f(x):\n    [fn(A): A(1, 2), fn(R): R(1, 2), quote(A(1, 2))]\n"
        self.assertEqual(code(parse(types + lines)), code(parse(lines)))
        self.assertEqual(render(load(parse(types + lines)), F), lines)
        self.assertEqual(code(parse(types + "fn f(x):\n    fn(A): A(1, 2)\n")), code(parse("fn f(x):\n    fn(A): A(1, 2)\n")))

    def test_else_is_a_word(self):
        with self.assertRaisesRegex(SourceError, "has no shape 'else'"):
            parse(TREE + 'fn f(t: Tree):\n    match t:\n        Leaf:\n            1\n        "else":\n            2\n')

    def test_only_the_first_part_tells_the_shape(self):
        for value in ("len(t)", "t[1]", "u[0]", "t"):
            text = TREE + f'fn f(t: Tree, u):\n    let op = {value}\n    if op == "leaf":\n        t.value\n    else:\n        0\n'
            with self.subTest(value=value), self.assertRaisesRegex(SourceError, "any shape of 'Tree'"):
                parse(text)

    def test_a_test_of_something_else_is_no_match(self):
        for test in ('t[1] == "leaf"', 't[0] == 1', 'len(t) == "leaf"', 't == "leaf"'):
            lines = f"    if {test}:\n        1\n    else:\n        raise(\"no_shape\", t)\n"
            with self.subTest(test=test):
                self.assertTrue(render(load(parse(TREE + "fn f(t: Tree):\n" + lines)), F).endswith(lines))
        zero, leaf = ("item", ("arg", "t"), ("lit", 0)), ("lit", "leaf")
        self.assertEqual(tag_test(("eq", zero, leaf)), ("t", "leaf"))
        self.assertIsNone(tag_test(("eq", ("item", ("arg", "t"), ("lit", 1)), leaf)))
        self.assertIsNone(tag_test(("eq", zero, ("lit", 1))))

    def test_what_ends_a_match(self):
        """The rest of the chain may be any expression, also one that looks like a case."""
        for other in ("[]", '[t[0] == "node", 1, 2]', "0", "t"):
            lines = f"    match t:\n        Leaf:\n            1\n        else:\n            {other}\n"
            with self.subTest(other=other):
                self.assertTrue(render(load(parse(TREE + "fn f(t: Tree):\n" + lines)), F).endswith(lines))

    def test_a_closure_that_reads_a_name_it_lacks_prints_whole(self):
        for body in ('["arg", "y"]', '["tuple", ["arg", "x"], ["arg", "y"]]'):
            lines = f'    raw(["closure", ["x"], [], {body}])\n'
            with self.subTest(body=body):
                self.assertEqual(render(load(parse("fn f(y):\n" + lines)), F), "fn f(y):\n" + lines)

    def test_what_a_node_reads(self):
        text = IsKind("str")
        many = Shape("Many", (Field("first", text), Field("rest", text, "...")), "many")
        types = {"T": named_type("variant", (many,)), "U": Type("union", (), IsKind("int"))}
        known = Known(types, lambda name: None).declare("t", Named(EntityID("T"))).narrowed("t", many)
        t, one, two = ("arg", "t"), ("lit", 1), ("lit", 2)
        self.assertEqual(known.field(("item", t, one)), many.fields[0])
        self.assertEqual(known.field(("slice", t, two, ("len", t))), many.fields[1])
        for node in (None, 7, "item", (), ("item", 7, one), ("item", t), ("item", t, one, one), ("item", t, two),
                     ("slice", t, one), ("slice", t, two, two), ("slice", t, two, ("len", ("arg", "u"))), ("other", t, one),
                     ("slice", ("tuple", t), two, ("len", ("tuple", t))), ("other", t, two, ("len", t))):
            with self.subTest(node=node):
                self.assertIsNone(known.field(node))
        self.assertIsNone(known.of_constraint(Named(EntityID("U"))))
        self.assertIsNone(known.of_constraint(Named(EntityID("missing"))))


class DescriptionTests(unittest.TestCase):
    def test_descriptions_do_not_change(self):
        shape = Shape("A", ())
        for one, name in ((Field("a"), "name"), (shape, "tag"), (Type("record", (shape,), OneOf(1)), "form"),
                          (Signature((), None), "result"), (Described({}, {}, frozenset()), "types"),
                          (Known({}, lambda name: None), "types")):
            with self.subTest(one=one), self.assertRaises(FrozenInstanceError):
                setattr(one, name, None)

    def test_every_type_prints(self):
        for text in ('none', 'true', 'false', '0', '1', '-3', '"x"', '"é \\" b"', 'int', 'int in -2..', 'int in ..3',
                     'true | -3 | none | "x" | bool | entity'):
            program = f"type T = {text}\n"
            with self.subTest(text=text):
                self.assertEqual(render_program(parse(program)), program)

    def test_a_function_may_have_the_name_of_a_built_in_type(self):
        text = "fn int(a: int):\n    a\n"
        self.assertEqual(render_program(load(parse(text))), text)

    def test_a_name_must_follow_the_word(self):
        for text in ("type = 3\n", "record (a)\n"):
            with self.subTest(text=text), self.assertRaises(SourceError) as caught:
                parse(text)
            self.assertEqual((caught.exception.line, caught.exception.column), (1, text.index(" ") + 2))

    def test_a_type_without_text(self):
        both = OneOf(1, 2)
        for constraint in (both, AnyOf(IsKind("int")), AnyOf(AnyOf(OneOf(1), OneOf(2)), OneOf(3)), AnyOf(both, OneOf(3)),
                           OneOf(b"x"), IsKind("map"), Named(EntityID("missing"))):
            with self.subTest(constraint=constraint):
                self.assertIsNone(type_text(constraint, {}, str))

    def test_the_constraint_behind_a_shape(self):
        state = parse("record R(a: int, b?)\nrecord S(a: int)\n")
        content = {name: Constraint.from_content(state.values[EntityID(name)].content) for name in "RS"}
        head, number = IsKind("tuple"), Part(0, IsKind("int"))
        self.assertEqual(content["S"], AllOf(head, Length(1, 1), number))
        self.assertEqual(content["R"], AllOf(head, Length(1, 2), number))

    def test_messages(self):
        for text, message in ((TREE + "fn f():\n    Many()\n", "'Many' takes at least 1 part$"),
                              (TREE + "fn f():\n    Note()\n", "'Note' takes 1 to 2 parts"),
                              (TREE + "fn f():\n    Leaf()\n", "'Leaf' takes 1 part$"),
                              ("type int = str\n", "'int' is a built-in type"),
                              ("record str(a)\n", "'str' is a built-in type"),
                              ("type T = +3\n", "expected a type"), ("type T = `-`\n", "unknown type '-'"),
                              (TREE + "fn f(t: Tree):\n    match t:\n        Leaf:\n            1\n        else:\n"
                               "            2\n        Node:\n            3\n", "'else' must be the last case"),
                              ("record R(a..., b)\n", "'b' follows a rest field: rest fields must come last"),
                              ("record R(a?, b)\n", "'b' follows a optional field: optional fields must come last")):
            with self.subTest(text=text), self.assertRaisesRegex(SourceError, message):
                parse(text)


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
        self.assertEqual(render(load(renamed), F), "fn f(e: Edge):\n    e.target\n")
        plain = parse("fn f(e):\n    e[0]\n", base)
        self.assertEqual(render(load(plain), F), "fn f(e):\n    e[0]\n")
        self.assertEqual(len(self.names(plain, "signature")), 1)  # that of g
        self.assertEqual(code(parse("fn h():\n    g().tier\n", base))[EntityID("h")].body, ("item", ("call", "g"), ("lit", 1)))
        with self.assertRaisesRegex(SourceError, "is not known here"):
            parse("fn g():\n    ()\nfn h():\n    g().tier\n", base)

    def with_relation(self, state, relation, name="extra"):
        extra = EntityID(name)
        return State.create({**state.values, extra: Value.create(extra, relation)})

    def test_names_must_describe_the_type(self):
        entity, anything = EntityID("T"), OneOf(1)
        a, b = Shape("A", (Field("x"),), "a"), Shape("a", (Field("x"),), "a")
        twice = Type("variant", (a, b), AnyOf(*named_type("variant", (a,)).constraint.parts * 2))
        good = named_type("variant", (a,))
        payloads = [
            (good.constraint, type_relation(entity, good).payload, True),
            (anything, ("union",), True),
            (anything, ("union", 1), False),
            (anything, ("record",), False),
            (anything, ("variant",), False),
            (anything, ("variant", ()), False),
            (anything, ("zork", ()), False),
            (anything, (), False),
            (twice.constraint, type_relation(entity, twice).payload, False),
        ]
        for fields in ((("x", None, "+"),), (("", None, ""),), ((7, None, ""),), (("x", None, ""), ("x", None, "")),
                       (("x", None, "..."), ("y", None, ""))):
            made = tuple(Field(*one) for one in fields)
            payloads.append((named_type("record", (Shape("", made),)).constraint, ("record", fields), False))
        for name in ("", 7):
            fits = Type("variant", (), AnyOf(AllOf(IsKind("tuple"), Part(0, OneOf(name)), Length(1, 1))))
            payloads.append((fits.constraint, ("variant", ((name, ()),)), False))
        for constraint, payload, kept in payloads:
            with self.subTest(payload=payload):
                state = State.create({entity: Value.create(entity, constraint)})
                found = read(self.with_relation(state, Relation("type", {"type": entity}, payload)))
                self.assertEqual("T" in found.types, kept)
                self.assertEqual(found.stored, {"T"})
                self.assertEqual(read(state).stored, frozenset())

    def test_other_relations_say_nothing(self):
        state = parse(self.TEXT)
        want = read(state)
        for relation in (Relation("zork", {"type": EntityID("Edge")}, 1), Relation("type", {"zork": EntityID("Edge")}, 1),
                         Relation("signature", {"type": EntityID("Edge")}, 1), Relation("zork", {"function": F}, 1),
                         signature_relation(EntityID("Edge"), Signature((), IsKind("int")))):
            with self.subTest(relation=relation):
                self.assertEqual(read(self.with_relation(state, relation)), want)

    def test_two_signatures_of_a_function_are_none(self):
        state = parse(self.TEXT)
        again = signature_relation(F, Signature((("e", None),), IsKind("int")))
        self.assertEqual(read(self.with_relation(state, again)).signatures, {})

    def test_a_type_that_only_reaches_a_cycle_or_nothing(self):
        a, b, c, d, e = map(EntityID, "abcde")
        types = {a: AnyOf(Named(b), OneOf(0)), b: AnyOf(Named(a), OneOf(0)), c: AnyOf(Named(a), OneOf(0)),
                 d: AnyOf(Named(EntityID("missing")), OneOf(0)), e: OneOf(0)}
        state = State.create({name: Value.create(name, constraint) for name, constraint in types.items()})
        self.assertEqual(set(read(state).types), {"e"})

    def test_what_a_name_of_the_base_becomes(self):
        base = parse(self.TEXT)
        again = parse(EDGE + "fn g(e: Edge):\n    e.score\n", base)
        self.assertEqual(code(again)[EntityID("g")].body, ("item", ("arg", "e"), ("lit", 2)))
        for line in ("fn Edge():\n    1\n", "cell Edge: int = 1\n"):
            with self.subTest(line=line), self.assertRaisesRegex(SourceError, "unknown type 'Edge'"):
                parse(line + "fn g(e: Edge):\n    1\n", base)

    def test_other_types_of_the_base_keep_their_names(self):
        base = parse(self.TEXT + "record Other(a, b)\nfn g(o: Other):\n    o.b\n")
        again = load(parse("record Edge(x)\n", base))
        self.assertTrue(render(again, EntityID("g")).endswith("fn g(o: Other):\n    o.b\n"))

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
        start = process_time()
        self.assertEqual(render_program(state).count("not expressible"), 300)
        self.assertLess(process_time() - start, 4)


if __name__ == "__main__":
    unittest.main()
