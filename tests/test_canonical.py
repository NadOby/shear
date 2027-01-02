"""Tests for canonical semantic serialization."""

import dataclasses
import random
import sys
import unittest
from collections.abc import Mapping

from shear import (
    semantic_equal,
    canonicalize,
    EntityID,
    State,
    Value,
    canonical_serialize,
)


class CanonicalTests(unittest.TestCase):
    def test_canonical_serialization_is_type_sensitive(self) -> None:
        self.assertNotEqual(
            canonical_serialize(1),
            canonical_serialize(True),
        )
        self.assertNotEqual(
            canonical_serialize(1),
            canonical_serialize("1"),
        )
        self.assertNotEqual(
            canonical_serialize("1"),
            canonical_serialize(b"1"),
        )

    def test_canonical_serialization_is_length_delimited(self) -> None:
        self.assertNotEqual(
            canonical_serialize("ab"),
            canonical_serialize("a"),
        )
        self.assertNotEqual(
            canonical_serialize("abc"),
            canonical_serialize("ab"),
        )

    def test_canonical_serialization_handles_nested_values(self) -> None:
        first = {
            "numbers": [1, 2, 3],
            "nested": ("a", b"bc"),
        }

        second = {
            "nested": ("a", b"bc"),
            "numbers": [1, 2, 3],
        }

        self.assertEqual(
            canonical_serialize(first),
            canonical_serialize(second),
        )

    def test_canonical_serialization_distinguishes_sequence_types(
        self,
    ) -> None:
        self.assertNotEqual(
            canonical_serialize([1, 2]),
            canonical_serialize((1, 2)),
        )

    def test_canonical_serialization_distinguishes_map_keys_by_type(
        self,
    ) -> None:
        int_key = {1: "value"}
        bool_key = {True: "value"}

        self.assertNotEqual(
            canonical_serialize(int_key),
            canonical_serialize(bool_key),
        )

    def test_state_identity_uses_canonical_serialization(self) -> None:
        foo = EntityID("foo")

        first = State.create({
            foo: Value.create(
                foo,
                {
                    "a": [1, 2, 3],
                    "b": ("x", b"y"),
                },
            ),
        })

        second = State.create({
            foo: Value.create(
                foo,
                {
                    "b": ("x", b"y"),
                    "a": [1, 2, 3],
                },
            ),
        })

        self.assertEqual(
            first.id,
            second.id,
        )
        self.assertEqual(
            first,
            second,
        )
        self.assertEqual(
            hash(first),
            hash(second),
        )

    def test_semantic_digest_matches_state_id(self) -> None:
        foo = EntityID("foo")

        state = State.create({
            foo: Value.create(
                foo,
                {"value": 42},
            ),
        })

        self.assertEqual(
            state.semantic_digest,
            state.id.value,
        )

    def test_state_equality_detects_different_semantic_content(self) -> None:
        foo = EntityID("foo")

        first = State.create({
            foo: Value.create(
                foo,
                {"value": 1},
            ),
        })

        second = State.create({
            foo: Value.create(
                foo,
                {"value": 2},
            ),
        })

        self.assertNotEqual(
            first,
            second,
        )

    def test_state_equality_includes_ownership(self) -> None:
        owner = EntityID("owner")
        child = EntityID("child")

        first = State.create(
            {
                owner: Value.create(owner, "owner"),
                child: Value.create(child, "child"),
            },
            {
                owner: (child,),
            },
        )

        second = State.create(
            {
                owner: Value.create(owner, "owner"),
                child: Value.create(child, "child"),
            },
        )

        self.assertNotEqual(
            first.id,
            second.id,
        )
        self.assertNotEqual(
            first,
            second,
        )

    def test_state_equality_is_independent_of_input_mapping_order(
        self,
    ) -> None:
        first_entity = EntityID("first")
        second_entity = EntityID("second")

        first = State.create({
            first_entity: Value.create(
                first_entity,
                "one",
            ),
            second_entity: Value.create(
                second_entity,
                "two",
            ),
        })

        second = State.create({
            second_entity: Value.create(
                second_entity,
                "two",
            ),
            first_entity: Value.create(
                first_entity,
                "one",
            ),
        })

        self.assertEqual(
            first,
            second,
        )
        self.assertEqual(
            first.id,
            second.id,
        )


class CanonicalIdempotenceTests(unittest.TestCase):
    def test_canonicalize_is_idempotent(self) -> None:
        samples = [
            None,
            True,
            7,
            "text",
            b"bytes",
            EntityID("e"),
            (1, (2, 3)),
            [1, (2, b"x")],
            {"k": [1, 2], 3: (True,)},
        ]

        for sample in samples:
            with self.subTest(sample=sample):
                once = canonicalize(sample)
                twice = canonicalize(once)

                self.assertEqual(twice, once)
                self.assertEqual(
                    canonical_serialize(twice),
                    canonical_serialize(once),
                )

    def test_value_built_from_existing_content_is_the_same_version(
        self,
    ) -> None:
        foo = EntityID("foo")

        original = Value(foo, (1, (2, 3)))
        rebuilt = Value(foo, original.content)

        self.assertEqual(rebuilt, original)
        self.assertEqual(rebuilt.version_id, original.version_id)

    def test_existing_content_can_be_embedded_in_new_content(self) -> None:
        foo = EntityID("foo")

        inner = Value(foo, (1, (2, 3)))

        self.assertEqual(
            Value(foo, (inner.content, 4)),
            Value(foo, ((1, (2, 3)), 4)),
        )

    def test_canonical_nodes_serialize_like_plain_tuples(self) -> None:
        # Recognising canonical content must not change semantic identity.
        self.assertEqual(
            canonical_serialize(canonicalize((1, 2))),
            canonical_serialize(("__type__", "tuple", (1, 2))),
        )

    def test_replacing_entity_preserves_content(self) -> None:
        foo = EntityID("foo")
        bar = EntityID("bar")

        original = Value(foo, (1, [2, 3]))
        renamed = dataclasses.replace(original, entity=bar)

        self.assertEqual(renamed.entity, bar)
        self.assertTrue(semantic_equal(original, renamed))

    def test_nested_values_do_not_use_the_host_stack(self) -> None:
        depth = 20_000
        for wrap, mark in ((lambda part: (part,), b"U"), (lambda part: [part], b"L")):
            value = 7
            for _ in range(depth):
                value = wrap(value)
            one = b"\0" * 7 + b"\1"
            expected = (mark + one) * depth + b"I" + one + b"7"
            self.assertEqual(expected, canonical_serialize(value))
            content = canonicalize(value)
            for _ in range(depth):
                kind, (content,) = content[1:]
                self.assertEqual({b"U": "tuple", b"L": "list"}[mark], kind)
            self.assertEqual(7, content)

    def test_integers_that_the_host_does_not_print(self) -> None:
        limit = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, limit)
        rng = random.Random(383)
        values = [sign * value for sign in (1, -1) for power in (639, 640, 641, 1300, 5000) for value in (
            10**power, 10**power - 1, 10**power + 7, rng.randrange(10**power))]
        sys.set_int_max_str_digits(640)
        written = [canonical_serialize(value) for value in values]
        sys.set_int_max_str_digits(0)

        for value, found in zip(values, written):
            digits = str(value).encode()
            self.assertEqual(b"I" + len(digits).to_bytes(8, "big") + digits, found)

    def test_an_unsupported_value_is_named(self) -> None:
        for function in (canonicalize, canonical_serialize):
            with self.assertRaisesRegex(TypeError, "unsupported value .*: float"):
                function((1, [1.5]))

    def test_a_value_that_contains_itself(self) -> None:
        one: list[object] = [1]
        one.append((2, one))
        two: dict[str, object] = {}
        two["a"] = [{"b": two}]
        for value, name in ((one, "list"), ((one,), "list"), (two, "dict")):
            for function in (canonicalize, canonical_serialize):
                with self.assertRaisesRegex(TypeError, f"a {name} that contains itself"):
                    function(value)

    def test_the_same_part_twice(self) -> None:
        part, other = [1], {"a": 2}
        self.assertEqual(canonicalize(([1], [[1], {"a": 2}, {"a": 2}])), canonicalize((part, [part, other, other])))
        self.assertEqual(
            canonical_serialize(([1], [[1], {"a": 2}, {"a": 2}])), canonical_serialize((part, [part, other, other])))

    def test_parts_made_on_demand(self) -> None:
        class Made(Mapping):  # its parts exist only while they are read
            def __init__(self, depth: int) -> None:
                self.depth = depth

            def __getitem__(self, key: str) -> object:
                return Made(self.depth - 1) if self.depth else [[], [[]]]

            def __iter__(self):
                return iter("ab")

            def __len__(self) -> int:
                return 2

        def plain(depth: int) -> object:
            return {key: plain(depth - 1) if depth else [[], [[]]] for key in "ab"}

        self.assertEqual(canonicalize(plain(6)), canonicalize(Made(6)))
        self.assertEqual(canonical_serialize(plain(6)), canonical_serialize(Made(6)))

    def test_nested_maps(self) -> None:
        value: object = ()
        for _ in range(5_000):
            value = {"b": value, "a": 1}
        content = canonicalize(value)
        self.assertEqual(content[1:], ("map", (("a", 1), ("b", canonicalize(value["b"])))))
        self.assertTrue(canonical_serialize(value).startswith(b"M" + b"\0" * 7 + b"\2S" + b"\0" * 7 + b"\1aI"))

    def test_the_order_of_parts(self) -> None:
        value = (1, [(), 2, (3, {(2,): "x", 1: [4, 5]})], {}, (), 6)
        self.assertEqual(
            ("__type__", "tuple", (
                1,
                ("__type__", "list", (
                    ("__type__", "tuple", ()), 2,
                    ("__type__", "tuple", (3, ("__type__", "map", (
                        (1, ("__type__", "list", (4, 5))), (("__type__", "tuple", (2,)), "x"),
                    )))),
                )),
                ("__type__", "map", ()), ("__type__", "tuple", ()), 6,
            )),
            canonicalize(value),
        )


if __name__ == "__main__":
    unittest.main()
