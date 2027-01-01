"""Canonical immutable serialization for SHEAR semantic values."""

from __future__ import annotations

from typing import Any, Mapping

from .identity import EntityID, StateID, VersionID


class CanonicalNode(tuple):
    """Tagged node produced by :func:`canonicalize`.

    A ``CanonicalNode`` is an ordinary immutable tuple of the form
    ``("__type__", kind, payload)``. It compares and serializes exactly like
    the equivalent plain tuple, so it does not change any semantic identity.

    The distinct type exists only so that already-canonical content can be
    recognised: ``canonicalize`` returns a ``CanonicalNode`` unchanged instead
    of wrapping it again as a user tuple. This makes canonicalization
    idempotent.
    """

    __slots__ = ()


def _node(kind: str, payload: Any) -> CanonicalNode:
    return CanonicalNode(("__type__", kind, payload))


class SemanticRecord:
    """Base class for model records that are semantic values.

    A semantic record defines its own tagged canonical node. Canonicalization
    and canonical serialization use that node, so records participate in
    value and state identity like built-in semantic values.
    """

    def canonical_node(self) -> CanonicalNode:
        raise NotImplementedError


def _encode_length(length: int) -> bytes:
    return length.to_bytes(
        8,
        byteorder="big",
        signed=False,
    )


def _encode_bytes(value: bytes) -> bytes:
    return _encode_length(len(value)) + value


def _encode_text(value: str) -> bytes:
    return _encode_bytes(
        value.encode("utf-8")
    )


def canonical_serialize(value: Any) -> bytes:
    """Serialize supported semantic values deterministically.

    Canonical serialization is the basis for semantic identity. Type tags are
    therefore part of the representation and distinct semantic types must not
    collapse to the same byte sequence.

    The values still to write are kept in a list, so nested data does not use
    the host's stack.
    """

    written: list[bytes] = []
    pending = [value]
    opened: set[int] = set()  # lists and maps, the only values that can contain themselves

    while pending:
        value = pending.pop()

        if isinstance(value, SemanticRecord):
            pending.append(value.canonical_node())

        elif value is None:
            written.append(b"N")

        elif isinstance(value, bool):
            written.append(b"B\x01" if value else b"B\x00")

        elif isinstance(value, int):
            written.append(b"I" + _encode_bytes(str(value).encode("ascii")))

        elif isinstance(value, str):
            written.append(b"S" + _encode_text(value))

        elif isinstance(value, bytes):
            written.append(b"Y" + _encode_bytes(value))

        elif isinstance(value, EntityID):
            written.append(b"E" + _encode_text(value.value))

        elif isinstance(value, VersionID):
            written.append(b"V" + _encode_text(value.value))

        elif isinstance(value, StateID):
            written.append(b"T" + _encode_text(value.value))

        elif isinstance(value, (tuple, list)):
            kind = b"U" if isinstance(value, tuple) else b"L"
            written.append(kind + _encode_length(len(value)))

            if kind == b"L":
                pending.append(_opened(value, opened))

            pending += reversed(value)

        elif isinstance(value, Mapping):
            # Keys decide the order, so they are written out first.
            items = [
                (canonical_serialize(key), item)
                for key, item in value.items()
            ]
            items.sort(key=lambda item: item[0])
            written.append(b"M" + _encode_length(len(items)))
            pending.append(_opened(value, opened))

            for key, item in reversed(items):
                pending += (item, _Written(key))

        elif isinstance(value, _Written):
            written.append(value.content)

        elif isinstance(value, _End):
            opened.remove(id(value.container))

        else:
            raise _unsupported(value)

    return b"".join(written)


class _Written:
    """Bytes that are already serialized."""

    __slots__ = ("content",)

    def __init__(self, content: bytes) -> None:
        self.content = content


class _End:
    """The end of a list or map. It keeps the container, so no other object gets its id."""

    __slots__ = ("container",)

    def __init__(self, container: Any) -> None:
        self.container = container


def _opened(value: Any, opened: set[int]) -> _End:
    if id(value) in opened:
        raise TypeError(
            f"a {type(value).__name__} that contains itself is no semantic value"
        )

    opened.add(id(value))
    return _End(value)


def _unsupported(value: Any) -> TypeError:
    return TypeError(
        "unsupported value for canonical semantic serialization: "
        f"{type(value).__name__}"
    )


def canonicalize(value: Any) -> Any:
    """Convert supported semantic values to immutable deterministic data.

    Canonicalization is idempotent: already-canonical content is returned
    unchanged, so ``canonicalize(canonicalize(x)) == canonicalize(x)``.

    Containers that are still open are kept in a list, so nested data does
    not use the host's stack.
    """

    # Kind, parts to do (last first), parts done, and the end of a list or map.
    opened: list[tuple[str, list[Any], list[Any], _End | None]] = []
    within: set[int] = set()

    while True:
        if isinstance(value, CanonicalNode):
            pass

        elif isinstance(value, SemanticRecord):
            value = value.canonical_node()

        elif value is None or isinstance(value, (bool, int, str)):
            pass

        elif isinstance(value, bytes):
            value = _node("bytes", value.hex())

        elif isinstance(value, EntityID):
            value = _node("entity_id", value.value)

        elif isinstance(value, VersionID):
            value = _node("version_id", value.value)

        elif isinstance(value, StateID):
            value = _node("state_id", value.value)

        else:
            if isinstance(value, (tuple, list)):
                kind, parts = "tuple" if isinstance(value, tuple) else "list", [*value]
            elif isinstance(value, Mapping):
                kind, parts = "map", [part for item in value.items() for part in item]
            else:
                raise _unsupported(value)

            parts.reverse()
            if not parts:
                value = _closed(kind, [])
            else:
                end = None if kind == "tuple" else _opened(value, within)
                opened.append((kind, parts, [], end))
                value = parts.pop()
                continue

        # One value is finished. It closes every container that it ends.
        while opened:
            kind, parts, done, end = opened[-1]
            done.append(value)

            if parts:
                value = parts.pop()
                break

            opened.pop()
            value = _closed(kind, done)

            if end is not None:
                within.remove(id(end.container))
        else:
            return value


def _closed(kind: str, done: list[Any]) -> CanonicalNode:
    if kind != "map":
        return _node(kind, tuple(done))

    items = sorted(
        zip(done[::2], done[1::2]),
        key=lambda item: canonical_serialize(item[0]),
    )
    return _node("map", tuple(items))
