"""Canonical immutable serialization for SHEAR semantic values."""

from __future__ import annotations

from hashlib import sha256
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


def _digits(value: int) -> str:
    """The decimal digits, also of a number that is too large for the host to print."""

    try:
        return str(value)
    except ValueError:
        if value < 0:
            return "-" + _digits(-value)

        count = value.bit_length() // 7  # about half of the digits
        high, low = divmod(value, 10**count)
        return _digits(high) + _digits(low).zfill(count)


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
            written.append(b"I" + _encode_bytes(_digits(value).encode("ascii")))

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

    A part that is used in several places is converted once, and the result
    uses it in the same places. Data built from n shared pairs has n parts
    but 2**n places, so work for each place would never end.
    """

    # Kind, parts to do (last first), parts done, and the end of a list or map.
    opened: list[tuple[str, list[Any], list[Any], _End | None, Any]] = []
    within: set[int] = set()
    # Finished containers and records by id, kept so that no other object gets the id.
    finished: dict[int, tuple[Any, CanonicalNode]] = {}

    while True:
        if isinstance(value, CanonicalNode):
            pass

        elif id(value) in finished:
            value = finished[id(value)][1]

        elif isinstance(value, SemanticRecord):
            record, value = value, value.canonical_node()
            finished[id(record)] = record, value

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
                opened.append((kind, parts, [], end, value))
                value = parts.pop()
                continue

        # One value is finished. It closes every container that it ends.
        while opened:
            kind, parts, done, end, container = opened[-1]
            done.append(value)

            if parts:
                value = parts.pop()
                break

            opened.pop()
            value = _closed(kind, done)
            finished[id(container)] = container, value

            if end is not None:
                within.remove(id(container))
        else:
            return value


def canonical_equal(left: Any, right: Any) -> bool:
    """Whether two canonical contents serialize to the same bytes.

    The bytes name a shared part once for each use. Here two parts that were
    compared belong to one group and are not compared again, so the time
    follows the number of different parts. Assuming that they are equal is
    safe: any difference found elsewhere ends the whole comparison.
    """

    pending = [(left, right)]
    groups: dict[int, int] = {}  # of parts by id; the two contents keep the parts alive

    def group(part: Any) -> int:
        found = id(part)

        while (above := groups.get(found, found)) != found:
            groups[found] = groups.get(above, above)
            found = above

        return found

    while pending:
        left, right = pending.pop()

        if left is right:
            continue

        if isinstance(left, tuple) and isinstance(right, tuple):
            if len(left) != len(right):
                return False

            one, other = group(left), group(right)

            if one != other:
                groups[one] = other
                pending += zip(left, right)

        elif _plain_or_tuple(left) and _plain_or_tuple(right):
            if type(left) is not type(right) or left != right:
                return False

        # One that the host made, such as its own kind of integer.
        elif canonical_serialize(left) != canonical_serialize(right):
            return False

    return True


def _plain_or_tuple(value: Any) -> bool:
    return type(value) in _PLAIN or isinstance(value, tuple)


_PLAIN = frozenset({type(None), bool, int, str})


def canonical_digest(content: Any) -> bytes:
    """A short name for what ``canonicalize`` returns: equal for equal bytes, and only for them.

    It is made from the names of the parts, so a shared part is read once. It
    is no semantic identity: those are made from the canonical bytes.
    """

    names: dict[int, bytes] = {}
    pending = [content]

    def name(part: Any) -> bytes:
        if isinstance(part, tuple):
            return b"U" + names[id(part)]

        return b"P" + _encode_bytes(canonical_serialize(part))

    while pending:
        part = pending[-1]

        if not isinstance(part, tuple) or id(part) in names:
            pending.pop()
            continue

        missing = [
            item for item in part
            if isinstance(item, tuple) and id(item) not in names
        ]

        if missing:
            pending += missing
        else:
            names[id(part)] = sha256(b"".join(map(name, part))).digest()

    return sha256(name(content)).digest()


def _closed(kind: str, done: list[Any]) -> CanonicalNode:
    if kind != "map":
        return _node(kind, tuple(done))

    items = sorted(
        zip(done[::2], done[1::2]),
        key=lambda item: canonical_serialize(item[0]),
    )
    return _node("map", tuple(items))
