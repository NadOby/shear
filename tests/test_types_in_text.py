"""GH-298: types, fields and match in program text (docs/experimental/GH-298-plan.md)."""

import random
import unittest

from shear import (CellContentRejected, ConstraintResult, EntityID, Runtime, State, canonical_serialize,
                   canonicalize)
from shear.constraints import Constraint
from shear.lang import LanguageError, function_at, function_of, load, run
from shear.reconcile import reconcile
from shear.syntax import SourceError, parse, render, render_program

SAT, VIO = ConstraintResult.SATISFIED, ConstraintResult.VIOLATED
TREE = """\
type Tree =
    Leaf(value: int)
    Node(left: Tree, right: Tree)
    Many(first: Tree, rest: Tree...)
    Note(text: str, by?: str)
    Empty
"""
EDGE = "record Edge(to: str, tier: int in 0.., score: int)\n"


def code(state):
    """The functions of an input-format state."""
    found = {entity: function_of(value) for entity, value in state.values.items()}
    return {entity: function for entity, function in found.items() if function is not None}


def graph_code(state):
    return {entity: function_at(state, entity) for entity in state.values if function_at(state, entity) is not None}


def everything(state):
    return {entity: canonical_serialize(value.content) for entity, value in state.values.items()}


def body(text, name="f"):
    return code(parse(text))[EntityID(name)].body


class Case(unittest.TestCase):
    def assertSameCode(self, typed, plain):
        self.assertEqual(code(parse(typed)), code(parse(plain)))

    def assertPrints(self, text):
        """``text`` is what a program prints as, and printing it loses nothing."""
        state = parse(text)
        self.assertEqual(render_program(load(state)), text)

    def holds(self, text, name, value):
        state = parse(text)
        return Constraint.from_content(state.values[EntityID(name)].content).evaluate(value, None, state)


class TypeTests(Case):
    def test_a_variant_accepts_exactly_its_shapes(self):
        leaf = "leaf", 1
        for value, expected in (
                (leaf, SAT), (("leaf", "x"), VIO), (("leaf",), VIO), (("leaf", 1, 2), VIO), (("node", leaf, leaf), SAT),
                (("node", leaf, ("leaf", "x")), VIO), (("many", leaf), SAT), (("many", leaf, leaf, ("empty",)), SAT),
                (("many",), VIO), (("many", leaf, leaf, 3), VIO), (("note", "a"), SAT), (("note", "a", "b"), SAT),
                (("note", "a", 1), VIO), (("note", "a", "b", "c"), VIO), (("empty",), SAT), (("Leaf", 1), VIO),
                ((), VIO), ("leaf", VIO), (1, VIO), (["leaf", 1], VIO)):
            with self.subTest(value=value):
                self.assertIs(self.holds(TREE, "Tree", value), expected)

    def test_a_record_has_no_first_word(self):
        for value, expected in ((("a", 0, -1), SAT), (("a", -1, 0), VIO), (("a", 0), VIO), (("edge", "a", 0, 1), VIO)):
            with self.subTest(value=value):
                self.assertIs(self.holds(EDGE, "Edge", value), expected)

    def test_a_union_accepts_each_part(self):
        text = "type T = none | true | 5 | -3 | \"x\" | int in 10..12 | bool | entity | Edge\n" + EDGE
        for value, expected in ((None, SAT), (True, SAT), (False, SAT), (5, SAT), (-3, SAT), (6, VIO), ("x", SAT),
                                ("y", VIO), (11, SAT), (EntityID("e"), SAT), (("a", 0, 1), SAT), (("a",), VIO)):
            with self.subTest(value=value):
                self.assertIs(self.holds(text, "T", value), expected)
        self.assertIs(self.holds("type T = 1\n", "T", True), VIO)

    def test_types_may_use_each_other_in_any_order(self):
        text = "type Expr =\n    Lit(value: int)\n    Neg(of: Child)\ntype Child = entity | Expr\n"
        self.assertIs(self.holds(text, "Expr", ("neg", ("neg", ("lit", 1)))), SAT)
        self.assertIs(self.holds(text, "Expr", ("neg", ("neg", 1))), VIO)
        self.assertIs(self.holds(text, "Child", EntityID("e")), SAT)

    def test_a_cell_is_held_to_its_type(self):
        state = load(parse(EDGE + 'cell best: Edge | none = none\nfn put(e):\n    best = e\n'))
        runtime = Runtime(state)
        run(runtime, EntityID("put"), ("a", 0, 1))
        for bad in (("a", -1, 1), 5, ("a", 0)):
            with self.subTest(bad=bad), self.assertRaises((LanguageError, CellContentRejected)):
                run(runtime, EntityID("put"), bad)
        self.assertEqual(runtime.read(EntityID("best")), canonicalize(("a", 0, 1)))
        with self.assertRaises(CellContentRejected):
            Runtime(load(parse(EDGE + 'cell best: Edge = ("a",)\n')))


class CodeTests(Case):
    """The code of a typed program is the code written with numbers."""

    def test_match_and_fields(self):
        typed = TREE + """\
fn size(t: Tree) -> int:
    match t:
        Leaf:
            t.value
        Node:
            size(t.left) + size(t.right)
        Many:
            size(t.first) + len(t.rest)
        Note:
            0
        Empty:
            0
"""
        plain = """\
fn size(t):
    if t[0] == "leaf":
        t[1]
    elif t[0] == "node":
        size(t[1]) + size(t[2])
    elif t[0] == "many":
        size(t[1]) + len(t[2:])
    elif t[0] == "note":
        0
    elif t[0] == "empty":
        0
    else:
        raise("no_shape", t)
"""
        self.assertSameCode(typed, plain)
        runtime = Runtime(load(parse(typed)))
        self.assertEqual(run(runtime, EntityID("size"), ("node", ("leaf", 2), ("many", ("leaf", 3), ("leaf", 0), ("leaf", 0)))), 7)
        with self.assertRaises(LanguageError) as caught:
            run(runtime, EntityID("size"), ("other", 1))
        self.assertIn("t of size needs Tree", str(caught.exception))

    def test_else_covers_the_rest(self):
        self.assertSameCode(TREE + "fn f(t: Tree):\n    match t:\n        Leaf:\n            t.value\n        else:\n"
                                   "            t[0]\n",
                            'fn f(t):\n    if t[0] == "leaf":\n        t[1]\n    else:\n        t[0]\n')

    def test_a_record_has_fields_everywhere(self):
        self.assertSameCode(EDGE + "fn f(a: Edge, b: Edge):\n    b.score < a.score if a.tier == b.tier else a.to\n",
                            "fn f(a, b):\n    b[2] < a[2] if a[1] == b[1] else a[0]\n")

    def test_what_a_let_knows(self):
        types = EDGE + "record Pair(one: Edge, two: Edge)\nfn pair() -> Pair:\n    ()\n"
        self.assertSameCode(types + "fn f(p: Pair):\n    let q = p\n    let e = q.one\n    let r = pair()\n"
                                    "    (e.to, r.two.score, pair().one)\n",
                            "fn pair():\n    ()\nfn f(p):\n    let q = p\n    let e = q[0]\n    let r = pair()\n"
                            "    (e[0], r[1][2], pair()[0])\n")

    def test_an_item_of_a_rest_field_has_its_type(self):
        types = EDGE + TREE + ("record Edges(all: Edge...)\nrecord Rows(rows: Edges...)\n"
                               "record Path(start: str, steps: Edge...)\ntype Way =\n    Go(by: str, steps: Edge...)\n")
        for params, typed, plain in (
                ("l: Edges, i", "l[i].to", "l[i][0]"),
                ("l: Edges, i", "l[i + 1].score", "l[i + 1][2]"),
                ("l: Edges", "l[0].tier", "l[0][1]"),
                ("l: Edges, i", "l.all[i].tier", "l[0:][i][1]"),
                ("r: Rows, i", "r[i][0].to", "r[i][0][0]"),
                ("p: Path, i", "p.steps[i].to", "p[1:][i][0]"),
                ("p: Path", "[p[1].to, p[7].score]", "[p[1][0], p[7][2]]"),
                ("l: Edges, i", "closure() captures(l, i): l[i].to", "closure() captures(l, i): l[i][0]")):
            names = ", ".join(part.split(":")[0] for part in params.split(", "))
            with self.subTest(typed=typed):
                self.assertSameCode(types + f"fn f({params}):\n    {typed}\n", f"fn f({names}):\n    {plain}\n")
                printed = render(load(parse(types + f"fn f({params}):\n    {typed}\n")), EntityID("f"))
                self.assertEqual(printed, f"fn f({params}):\n    {typed}\n")
        self.assertSameCode(types + "fn f(w: Way, i):\n    match w:\n        Go:\n            [w.steps[i].to, w[2].to]\n",
                            'fn f(w, i):\n    if w[0] == "go":\n        [w[2:][i][0], w[2][0]]\n'
                            '    else:\n        raise("no_shape", w)\n')

    def test_a_let_of_an_item_can_be_matched(self):
        types = TREE + "record Trees(all: Tree...)\n"
        typed = types + ("fn f(l: Trees, i):\n    let t = l[i]\n    match t:\n        Leaf:\n            t.value\n"
                         "        else:\n            0\n")
        self.assertSameCode(typed, 'fn f(l, i):\n    let t = l[i]\n    if t[0] == "leaf":\n        t[1]\n'
                                   '    else:\n        0\n')
        self.assertTrue(render(load(parse(typed)), EntityID("f")) in typed)

    def test_a_long_chain_of_items(self):
        chain = "r" + "[0]" * 150
        text = f"record Nest(all: Nest...)\nfn f(r: Nest):\n    {chain}.all\n"
        with self.assertRaisesRegex(SourceError, "a rest field needs a parameter or let name"):  # and soon
            parse(text)

    def test_a_test_of_the_first_part_is_enough(self):
        self.assertSameCode(TREE + 'fn f(t: Tree):\n    let op = t[0]\n    if op == "leaf":\n        t.value\n'
                                   '    elif t[0] == "node":\n        t.left\n    else:\n        t\n',
                            'fn f(t):\n    let op = t[0]\n    if op == "leaf":\n        t[1]\n'
                            '    elif t[0] == "node":\n        t[1]\n    else:\n        t\n')

    def test_a_shape_builds_a_tuple(self):
        self.assertSameCode(TREE + EDGE + 'fn f(x):\n    (Leaf(x), Empty(), Many(x, 1, 2), Note("a"), Edge("a", 0, x))\n',
                            'fn f(x):\n    (("leaf", x), ("empty",), ("many", x, 1, 2), ("note", "a"), ("a", 0, x))\n')

    def test_a_closure_knows_what_it_captures(self):
        self.assertSameCode(EDGE + "fn f(e: Edge):\n    closure(x) captures(e): e.score + x\n",
                            "fn f(e):\n    closure(x) captures(e): e[2] + x\n")

    def test_the_new_words_stay_ordinary_names(self):
        for text in ("fn type(match):\n    match\n", "fn f(type, record):\n    type(record)\n",
                     "cell match: int = 0\nfn f(record):\n    match = record\n    match += 1\n",
                     "fn match(x):\n    x\nfn f(x):\n    match(x)\n    x\n"):
            with self.subTest(text=text):
                first = render_program(load(parse(text)))
                self.assertSameCode(first, text)
                self.assertEqual(render_program(load(parse(first))), first)


class PrintTests(Case):
    def test_types_come_first(self):
        self.assertPrints("""\
record Edge(to: str, tier: int in 0.., score: int)

type Node = int | Tree

type Tree =
    Leaf(value)
    Many(first: Node, rest: Node...)
    Note(text: str, by?: str)
    Empty

cell best: Edge = ["a", 0, 1]

fn better(a: Edge, b: Edge) -> bool:
    if a.tier == b.tier:
        b.score < a.score
    else:
        a.tier < b.tier

fn plain(x):
    x[0]

fn size(t: Tree, n):
    match t:
        Leaf:
            t.value
        Many:
            size(t.first, n) + len(t.rest)
        else:
            t[1]
""")

    def test_a_single_function_prints_with_its_types(self):
        state = load(parse(EDGE + "fn f(e: Edge):\n    e.to\nfn g(e):\n    e[0]\n"))
        self.assertEqual(render(state, EntityID("f")), "fn f(e: Edge):\n    e.to\n")
        self.assertEqual(render(state, EntityID("g")), "fn g(e):\n    e[0]\n")

    def test_what_is_not_known_prints_as_before(self):
        for lines in ("    t[1]\n",                                            # any shape
                      "    let t = 1\n    t[1]\n",                             # another t
                      "    let u = t\n    let t = [1, 2]\n    [u[0], t[0]]\n",
                      "    let op = t[0]\n    let op = 1\n    if op == \"leaf\":\n        t[1]\n    else:\n        0\n",
                      "    let op = t[0]\n    let t = 1\n    if op == \"leaf\":\n        t[1]\n    else:\n        0\n",
                      "    if t[0] == \"other\":\n        t[1]\n    else:\n        0\n",
                      "    [t[1] if t[0] == \"leaf\" else 0, 1]\n",
                      "    quote(t[1])\n", "    fn(t): t[1]\n", "    closure(x) captures(): x[1]\n"):
            text = TREE + "fn f(t: Tree):\n" + lines
            with self.subTest(lines=lines):
                self.assertTrue(render(load(parse(text)), EntityID("f")).endswith("fn f(t: Tree):\n" + lines))

    def test_numbers_that_no_field_has_stay(self):
        text = TREE + ("fn f(t: Tree):\n    match t:\n        Leaf:\n            [t[0], t[2], t[true], t[1:], t[2:]]\n"
                       "        Many:\n            [t[0], t[2], t[3], t[1:], t.rest, t.first]\n        else:\n            0\n")
        self.assertTrue(render(load(parse(text)), EntityID("f")).endswith(text[len(TREE):]))
        for lines in ("record L(all: int...)\n\nfn f(l: L):\n    [l[1:], l.all, l[0]]\n",
                      "record O(a, b?)\n\nfn f(o: O):\n    [o[2], o.b, o[1:]]\n"):
            self.assertPrints(lines)

    def test_a_case_twice_or_unknown_is_not_a_match(self):
        for tags in (("leaf", "leaf"), ("leaf", "other"), ("other", "leaf")):
            text = TREE + "fn f(t: Tree):\n" + "".join(
                f'    {word} t[0] == "{tag}":\n        {at}\n' for at, (word, tag) in enumerate(zip(("if", "elif"), tags))
            ) + "    else:\n        2\n"
            with self.subTest(tags=tags):
                state = load(parse(text))
                again = parse(render_program(state))
                self.assertEqual(code(again)[EntityID("f")], code(parse(text))[EntityID("f")])

    def test_a_missing_case_prints_its_failure(self):
        text = TREE + ('fn f(t: Tree):\n    match t:\n        Leaf:\n            1\n        else:\n'
                       '            raise("no_shape", t)\n')
        self.assertTrue(render(load(parse(text)), EntityID("f")).endswith(text[len(TREE):]))

    def test_new_names_change_the_text_and_not_the_code(self):
        text = EDGE + "fn f(e: Edge):\n    e.to\n"
        old, new = load(parse(text)), load(parse(text.replace("to: str", "target: str").replace("e.to", "e.target")))
        changed = {entity: value for entity, value in new.values.items() if value != old.values.get(entity)}
        self.assertEqual(len(changed), 1)  # the names of the fields
        self.assertNotIn(EntityID("Edge"), changed)
        mixed = State.create(dict(old.values) | changed, old.ownership)
        self.assertEqual(render(mixed, EntityID("f")), "fn f(e: Edge):\n    e.target\n")
        self.assertEqual(graph_code(mixed), graph_code(old))

    def test_names_that_do_not_fit_are_ignored(self):
        first = load(parse(EDGE + "fn f(e: Edge):\n    e.to\n"))
        other = load(parse("record Edge(to: str, tier: int)\nfn f(e: Edge):\n    e.to\n"))
        edge = EntityID("Edge")
        mixed = State.create(dict(first.values) | {edge: other.values[edge]}, first.ownership)
        self.assertTrue(render(mixed, EntityID("f")).endswith("    e[0]\n"))
        render_program(mixed)
        renamed = load(parse(EDGE + "fn f(x):\n    x[0]\n"))
        extra = {entity: value for entity, value in first.values.items() if entity not in renamed.values}
        mixed = State.create({**extra, **renamed.values}, renamed.ownership)
        for text in (render(first, EntityID("f")), render_program(first)):
            self.assertIn("e.to", text)
        self.assertIsInstance(render_program(mixed), str)


class ErrorTests(Case):
    def assertError(self, text, message, line, column):
        with self.subTest(text=text):
            with self.assertRaises(SourceError) as caught:
                parse(text)
            self.assertIn(message, str(caught.exception))
            self.assertEqual((caught.exception.line, caught.exception.column), (line, column))

    def test_declarations(self):
        for text, message, line, column in (
                ("fn f(x: No):\n    x\n", "unknown type 'No'", 1, 9),
                ("fn f(x) -> No:\n    x\n", "unknown type 'No'", 1, 12),
                ("cell c: No = 1\n", "unknown", 1, 9),
                ("record R(a: No)\n", "unknown type 'No'", 1, 13),
                ("fn g():\n    1\nfn f(x: g):\n    x\n", "unknown type 'g'", 3, 9),
                ("record R(a, a)\n", "duplicate field", 1, 13),
                ("type T =\n    A(x)\n    A(y)\n", "'A' is already", 3, 5),
                ("record R(a?, b)\n", "must come last", 1, 14),
                ("record R(a..., b)\n", "must come last", 1, 16),
                ("record R(a?, b...)\n", "must come last", 1, 14),
                ("type T = T\n", "contains itself outside a field", 1, 6),
                ("type T = int | U\ntype U = T\n", "contains itself outside a field", 1, 6),
                ("record R(a)\nfn R():\n    1\n", "already declared", 2, 4),
                ("record R(a)\ncell R: int = 1\n", "already declared", 2, 6)):
            self.assertError(text, message, line, column)

    def test_fields_and_match(self):
        head = "type T =\n    A(x)\n    B(y, z)\nfn f(t: T, u):\n"
        for lines, message, line, column in (
                ("    u.x\n", "the type of 'u' is not known here", 5, 7),
                ("    t.x\n", "'t' may have any shape of 'T' here", 5, 7),
                ("    match t:\n        A:\n            t.y\n        else:\n            1\n", "'A' has no field 'y'", 7, 15),
                ("    match u:\n        A:\n            1\n", "match needs a variant", 5, 11),
                ("    match t:\n        C:\n            1\n", "'T' has no shape 'C'", 6, 9),
                ("    match t:\n        A:\n            1\n        A:\n            1\n", "'A' is already", 8, 9),
                ("    match t:\n        A:\n            1\n", "match does not cover B", 5, 5),
                ("    match t:\n        A:\n            1\n        else:\n            t.x\n", "any shape of 'T'", 9, 15),
                ("    B(1)\n", "'B' takes 2 parts", 5, 5), ("    B(1, 2, 3)\n", "'B' takes 2 parts", 5, 5),
                ("    t.x if t[0] == \"a\" else 1\n", "any shape of 'T'", 5, 7)):
            self.assertError(head + lines, message, line, column)

    def test_items_without_one_known_type(self):
        head = ("type T =\n    A(x)\n    B(y, z)\nrecord Ts(all: T...)\nrecord Any(all...)\nrecord R(x, y)\n"
                "record Mixed(all: int | R...)\nrecord Path(start: R, rest: R...)\ntype W =\n    Go(steps: R...)\n")
        line = head.count("\n") + 2
        for params, text, message, column in (
                ("l: tuple, i", "l[i].x", "the type of this value is not known here", 10),
                ("l: Any, i", "l[i].x", "the type of this value is not known here", 10),
                ("l: Mixed, i", "l[i].x", "the type of this value is not known here", 10),
                ("l: Ts, i", "l[i].x", "this value may have any shape of 'T' here", 10),
                ("l: Path, i", "l[i].x", "the type of this value is not known here", 10),  # i may be 0
                ("l: Path, i", "l[1:].x", "the type of this value is not known here", 11),
                ("l: Path, i", "l[0:][i].x", "the type of this value is not known here", 14),
                ("l: Path, i", "l.rest[i].z", "'R' has no field 'z'", 15)):
            self.assertError(head + f"fn f({params}):\n    {text}\n", message, line, column)
        for text in ("w[i].x", "w[0].x"):  # the word "go" is a part too
            self.assertError(head + f"fn f(w: W, i):\n    match w:\n        Go:\n            {text}\n",
                             "the type of this value is not known here", line + 2, 18)
        self.assertSameCode(head + "fn f(w: W):\n    match w:\n        Go:\n            w[1].x\n        else:\n            0\n",
                            'fn f(w):\n    if w[0] == "go":\n        w[1][0]\n    else:\n        0\n')
        self.assertError(head + "fn f(l: Path, i):\n    let m = l.rest\n    m[i].x\n",
                         "the type of this value is not known here", line + 1, 10)

    def test_reconcile_keeps_types_and_changes_them(self):
        text = EDGE + "fn f(e: Edge):\n    e.to\n"
        state = load(parse(text))
        result = reconcile(state, text.replace("e.to", "e.score"))
        self.assertTrue(render(result.destination, EntityID("f")).endswith("fn f(e: Edge):\n    e.score\n"))
        self.assertEqual(render_program(reconcile(state, render_program(state)).destination), render_program(state))
        for old, new in (("to: str", "to"), ("to: str", "by: str"), ("e: Edge", "e"), ("):\n", ") -> str:\n"),
                         (EDGE, EDGE + "type T = int\n")):
            changed = text.replace(old, new, 1).replace("e.to", "e[0]")
            with self.subTest(new=new):
                self.assertEqual(render_program(reconcile(state, changed).destination),
                                 render_program(load(parse(changed))))


# -- generated programs ----------------------------------------------------------

class Writer:
    """Writes the same random program with types and with numbers."""

    WORDS = "alpha", "beta", "gamma", "delta", "kappa"

    def __init__(self, rng):
        self.rng = rng
        self.types = {name: [self.shape(word) for word in rng.sample(self.WORDS, rng.randint(1, 4))]
                      for name in ("Ta", "Tb")} | {"Ra": [("", self.fields())], "Rb": [("", self.fields())]}

    def shape(self, word):
        return word, self.fields()

    def fields(self):
        """(name, type or None, "" | "?" | "...") for each field."""
        rng, made = self.rng, []
        for name in ("one", "two", "three")[:rng.randint(0, 3)]:
            made.append((name, rng.choice((None, "int", "Ta", "Tb", "Ra", "Rb", "int | Ta")), ""))
        if rng.random() < .4:
            made.append(("last", rng.choice((None, "int", "Ta", "Ra")), rng.choice(("?", "..."))))
        return made

    def declarations(self):
        def field(name, kind, mark):
            optional, rest = ("?" if mark == "?" else ""), ("..." if mark == "..." else "")
            return name + optional + (f": {kind}" if kind else "") + rest
        lines = []
        for name, shapes in self.types.items():
            if name[0] == "R":
                lines.append(f"record {name}({', '.join(field(*one) for one in shapes[0][1])})")
            else:
                lines.append(f"type {name} =")
                lines += [f"    {word.title()}({', '.join(field(*one) for one in fields)})" for word, fields in shapes]
        return "\n".join(lines) + "\n"

    def program(self):
        """Pairs of texts for each function."""
        typed, plain = [self.declarations()], []
        for index in range(3):
            kinds = [self.rng.choice((None, *self.types)) for _ in range(2)]
            result = self.rng.choice((None, "Ra", "Ta", "int"))
            self.results = getattr(self, "results", {}) | {f"f{index}": result}
            head = ", ".join(name + (f": {kind}" if kind else "") for name, kind in zip("ab", kinds))
            env = {name: (kind, None) for name, kind in zip("ab", kinds)}
            lines = self.block(env, 1, 3)
            typed.append(f"fn f{index}({head})" + (f" -> {result}" if result else "") + ":\n" + "".join(x for x, _ in lines))
            plain.append(f"fn f{index}(a, b):\n" + "".join(y for _, y in lines))
        return "".join(typed), "".join(plain)

    def reads(self, env):
        """Every (typed, plain, type) that can be read directly."""
        found = []
        for name, (kind, word) in env.items():
            found.append((name, name, kind))
            shapes = dict(self.types.get(kind, ()))
            fields = shapes.get("") if word is None else shapes[word]
            for at, (field, inner, mark) in enumerate(fields or (), 0 if word is None else 1):
                if mark == "...":
                    found.append((f"{name}.{field}", f"{name}[{at}:]", None))
                    items = [(f"{name}[{at + 1}]", f"{name}[{at + 1}]"), (f"{name}.{field}[b]", f"{name}[{at}:][b]")]
                    for typed, plain in items if "b" in env else items[:1]:
                        found.append((typed, plain, inner))
                        for place, (part, kind_of_part, its) in enumerate(self.types["Ra"][0][1] if inner == "Ra" else ()):
                            if its != "...":
                                found.append((f"{typed}.{part}", f"{plain}[{place}]", kind_of_part))
                else:
                    found.append((f"{name}.{field}", f"{name}[{at}]", inner))
        return found

    def block(self, env, depth, size):
        rng, pad = self.rng, "    " * depth
        pick = rng.random() if size else 1
        if pick < .35:
            name = rng.choice("abcd")
            typed, plain, kind = rng.choice(self.reads(env))
            if rng.random() < .2:
                call = f"f{rng.randrange(len(self.results))}"
                typed = plain = f"{call}(a, 1)"
                kind = self.results[call]
            word = env[typed][1] if typed in env else None  # a copy keeps what is known
            return [(f"{pad}let {name} = {typed}\n", f"{pad}let {name} = {plain}\n"),
                    *self.block(env | {name: (kind, word)}, depth, size - 1)]
        variants = [name for name, (kind, _) in env.items() if kind in ("Ta", "Tb")]
        if pick < .8 and variants:
            name = rng.choice(variants)
            kind = env[name][0]
            shapes = [word for word, _ in self.types[kind]]
            covered = rng.sample(shapes, rng.randint(1, len(shapes)))
            lines = [(f"{pad}match {name}:\n", "")]
            for index, word in enumerate(covered):
                lines.append((f"{pad}    {word.title()}:\n",
                              f"{pad}{'elif' if index else 'if'} {name}[0] == \"{word}\":\n"))
                inner = self.block(env | {name: (kind, word)}, depth + 1, size - 1)
                lines += [(self.deeper(x), y) for x, y in inner]
            lines.append(("", f"{pad}else:\n"))
            if len(covered) == len(shapes) and rng.random() < .6:
                return [*lines, ("", f'{pad}    raise("no_shape", {name})\n')]
            lines.append((f"{pad}    else:\n", ""))
            return [*lines, *((self.deeper(x), y) for x, y in self.block(env, depth + 1, size - 1))]
        parts = [rng.choice(self.reads(env))[:2] for _ in range(3)]
        return [tuple(f"{pad}({', '.join(side)})\n" for side in zip(*parts))]

    @staticmethod
    def deeper(text):
        return "".join("    " + line for line in text.splitlines(True))


class GeneratedTests(Case):
    def test_generated_programs(self):
        rng, matches, fields, lets = random.Random(298), 0, 0, 0
        for _ in range(400):
            typed, plain = Writer(rng).program()
            state = parse(typed)
            self.assertEqual(code(state), code(parse(plain)), typed)
            text = render_program(load(state))
            again = parse(text)
            self.assertEqual(everything(load(again)), everything(load(state)), text)
            self.assertEqual(render_program(load(again)), text)
            matches += text.count("match ")
            fields += text.count(".one") + text.count(".last")
            lets += text.count("let ")
            # Everything the writer knew is printed: no field is lost.
            self.assertGreaterEqual(text.count("."), typed.count("."), (typed, text))
        self.assertGreater(min(matches, fields, lets), 300)


if __name__ == "__main__":
    unittest.main()
