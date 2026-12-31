"""Direct tests of the operations on semantic values (GH-296).

The machine uses ``shear.semantic_access`` for ``inspect``, ``len``, ``item``, ``slice``
and ``record``. A value comes either from the host or in canonical form, and both must
give the same answers.
"""

import unittest

from shear import EntityID, StateID, VersionID
from shear.canonical import CanonicalNode, canonicalize
from shear.cells import CellDeclaration
from shear.constraints import (
    AllOf, AnyOf, External, IntRange, IsKind, Length, Named, Not, OneOf, Part, Rest, Role,
)
from shear.relations import Relation
from shear.semantic_access import (
    inspect, record, semantic_kind, sequence_item, sequence_length, sequence_slice,
)

A, B = EntityID("a"), EntityID("b")
INT = IsKind("int")
CELL = CellDeclaration(INT, 3)
RELATION = Relation("uses", {"from": A, "to": (A, B)}, "note")


def node(value):
    return canonicalize(value)


class KindTests(unittest.TestCase):
    def test_every_kind(self):
        for value, kind in (
            (None, "none"), (True, "bool"), (False, "bool"), (0, "int"), ("x", "str"), (b"x", "bytes"),
            (A, "entity_id"), (VersionID("v"), "version_id"), (StateID("s"), "state_id"),
            ((), "tuple"), ([], "list"), ({}, "map"), (INT, "constraint"), (RELATION, "relation"), (CELL, "cell"),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(semantic_kind(value), kind)
                self.assertEqual(inspect(value), (kind, value))
                held = node(value)
                if isinstance(held, CanonicalNode):
                    self.assertEqual(semantic_kind(held), kind)
                    self.assertIs(inspect(held)[1], held)

    def test_other_values(self):
        with self.assertRaisesRegex(TypeError, "unsupported semantic value: float"):
            semantic_kind(1.5)


class SequenceTests(unittest.TestCase):
    def both(self, value):
        return value, node(value)

    def test_items_and_lengths(self):
        for value, items in (
            ((4, "x", None), [4, "x", None]), ([4, "x", None], [4, "x", None]), ("abc", ["a", "b", "c"]),
            (b"\x00\x1f\xff", [0, 31, 255]),
        ):
            for held in self.both(value):
                with self.subTest(held=held):
                    self.assertEqual(sequence_length(held), 3)
                    self.assertEqual([sequence_item(held, at) for at in range(3)], items)
                    for wrong in (-1, 3, 4):
                        with self.assertRaisesRegex(ValueError, "index outside semantic sequence"):
                            sequence_item(held, wrong)
                    for wrong in (True, False, None, (0,)):
                        with self.assertRaisesRegex(TypeError, "index must be an integer"):
                            sequence_item(held, wrong)
                    with self.assertRaisesRegex(TypeError, "named field access"):
                        sequence_item(held, "kind")

    def test_slices(self):
        for value in ((4, "x", None), [4, "x", None], "abc", b"\x00\x1f\xff"):
            for held in self.both(value):
                for start in range(4):
                    for stop in range(start, 4):
                        with self.subTest(held=held, start=start, stop=stop):
                            found = sequence_slice(held, start, stop)
                            self.assertEqual(node(found), node(value[start:stop]))
                            self.assertEqual(semantic_kind(found), semantic_kind(value))
                for start, stop in ((-1, 2), (2, 1), (0, 4), (4, 4)):
                    with self.assertRaisesRegex(ValueError, "slice outside semantic sequence"):
                        sequence_slice(held, start, stop)
                for start, stop in ((False, 2), (0, True), ("0", 2), (0, None)):
                    with self.assertRaisesRegex(TypeError, "slice bounds must be integers"):
                        sequence_slice(held, start, stop)

    def test_maps_are_ordered_pairs(self):
        for held in self.both({"b": 2, "a": 1}):
            self.assertEqual(sequence_length(held), 2)
            self.assertEqual([tuple(sequence_item(held, at)) for at in range(2)], [("a", 1), ("b", 2)])
            found = sequence_slice(held, 1, 2)
            self.assertIs(type(found), tuple)
            self.assertEqual([tuple(one) for one in found], [("b", 2)])

    def test_records_have_fields(self):
        for value, names in ((CELL, ["constraint", "initial"]), (INT, ["form", "arguments"]),
                             (RELATION, ["kind", "roles", "payload"])):
            for held in self.both(value):
                with self.subTest(held=held):
                    self.assertEqual(sequence_length(held), len(names))
                    fields = [sequence_item(held, at) for at in range(len(names))]
                    self.assertEqual([name for name, _ in fields], names)
                    self.assertEqual([sequence_item(held, name) for name in names], [one for _, one in fields])
                    self.assertEqual(sequence_slice(held, 1, len(names)), tuple(fields[1:]))
                    with self.assertRaisesRegex(ValueError, "unknown semantic record field: 'other'"):
                        sequence_item(held, "other")
        self.assertEqual(sequence_item(CELL, "initial"), 3)
        self.assertEqual(sequence_item(CELL, "constraint"), node(INT))
        self.assertEqual((sequence_item(INT, "form"), tuple(sequence_item(INT, "arguments"))), ("is_kind", ("int",)))
        self.assertEqual((sequence_item(RELATION, "kind"), sequence_item(RELATION, "payload")), ("uses", "note"))
        self.assertEqual(sequence_item(RELATION, "roles"), node(RELATION)[2][1])
        self.assertNotEqual(sequence_item(RELATION, "roles"), "note")

    def test_what_has_no_parts(self):
        for value in (None, True, 5, A, node(A)):
            for use in (sequence_length, lambda one: sequence_item(one, 0), lambda one: sequence_slice(one, 0, 0)):
                with self.assertRaisesRegex(TypeError, f"do not support {semantic_kind(value)}"):
                    use(value)


class RecordTests(unittest.TestCase):
    def test_records_from_values(self):
        self.assertEqual(record("cell", (INT, 3)), node(CELL))
        self.assertEqual(record("cell", node((INT, 3))), node(CELL))
        self.assertEqual(record("relation", ("uses", (("from", A), ("to", (A, B))), "note")), node(RELATION))
        self.assertEqual(record("relation", node(("uses", (("from", A), ("to", (A, B))), "note"))), node(RELATION))

    def test_every_constraint(self):
        for constraint, arguments in (
            (INT, ("int",)), (IntRange(1, 5), (1, 5)), (Length(1, 2), (1, 2)), (OneOf(1, "x"), ((1, "x"),)),
            (AllOf(INT, IntRange(0, None)), ((INT, IntRange(0, None)),)), (AnyOf(INT, IsKind("str")), ((INT, IsKind("str")),)),
            (Not(INT), (INT,)), (Role("from", INT), ("from", INT)), (Part(1, INT), (1, INT)), (Rest(2, INT), (2, INT)),
            (Named(A), (A,)), (External("check"), ("check",)),
        ):
            form = sequence_item(constraint, "form")
            with self.subTest(form=form):
                self.assertEqual(record("constraint", (form, arguments)), node(constraint))
                self.assertEqual(record("constraint", node((form, arguments))), node(constraint))
                for wrong in ((), arguments[1:], (*arguments, 1)):
                    with self.assertRaisesRegex(ValueError, "incorrect constraint argument count"):
                        record("constraint", (form, wrong))

    def test_wrong_kinds_and_fields(self):
        for kind in ("tuple", "", None, 1, ("cell",)):
            with self.assertRaisesRegex(ValueError, "unsupported semantic record kind"):
                record(kind, ())
        for kind, message, count in (("cell", "cell requires two", 2), ("constraint", "constraint requires two", 2),
                                     ("relation", "relation requires three", 3)):
            for size in (count - 1, count + 1):
                with self.assertRaisesRegex(ValueError, message):
                    record(kind, (1,) * size)
        for fields in (None, "ab", [INT, 3], node([INT, 3]), 5):
            with self.assertRaisesRegex(TypeError, "expected a semantic tuple"):
                record("cell", fields)
        for constraint in (3, node((1,)), A, None):
            with self.assertRaisesRegex(TypeError, "expected a typed semantic constraint"):
                record("cell", (constraint, 3))
        with self.assertRaisesRegex(TypeError, "constraint form must be a string"):
            record("constraint", (1, ()))
        with self.assertRaisesRegex(ValueError, "unknown constraint form: 'other'"):
            record("constraint", ("other", ()))
        with self.assertRaisesRegex(TypeError, "expected a typed EntityID"):
            record("constraint", ("named", ("a",)))

    def test_wrong_roles(self):
        for roles, error, message in (
            ((("from",),), ValueError, "relation role must be a pair"),
            ((("from", A, B),), ValueError, "relation role must be a pair"),
            ((("", A),), TypeError, "role name must be a non-empty string"),
            (((1, A),), TypeError, "role name must be a non-empty string"),
            ((("from", A), ("from", B)), ValueError, "duplicate relation role"),
            ((("from", "a"),), TypeError, "expected a semantic tuple"),
            ((("from", ("a",)),), TypeError, "expected a typed EntityID"),
            ((("from", (node((A,)),)),), TypeError, "expected a typed EntityID"),
        ):
            with self.subTest(roles=roles):
                with self.assertRaisesRegex(error, message):
                    record("relation", ("uses", roles, None))


if __name__ == "__main__":
    unittest.main()
