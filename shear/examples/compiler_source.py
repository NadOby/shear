"""The names of the compilers written in SHEAR, and the first of them
(docs/self_hosting.md, roadmap tasks 8 and 30).

The compiler of the hosted route is the text ``shear/compiler.sr``, which has types and contracts
and says what its functions do. ``hosted_bootstrap.seed`` loads it. The first compiler,
``first_compiler.sr``, gives the same chunks and has no types. It is there to compare with, and the
machine written in SHEAR (``vm_bootstrap.py``) rebuilds it.

Expanded mode (``lower``) covers every operation but ``NODE_ONLY``. Node mode (``compile_node``)
lowers those too, and an ``invalid`` node to the ``RAISE`` of its problem.

``self_hosting.py`` re-exports this module's public names.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from .. import EntityID
from ..lang import FUNCTION_ROLE, Function, function_of, links, load
from ..relations import relation_of
from ..state import State
from ..syntax import parse
from ._support import program

SOURCE = Path(__file__).with_name("first_compiler.sr")

LOWER = EntityID("lower")
UPPER = EntityID("upper")
EVALS = EntityID("evals")
SEQ_CODE = EntityID("seq_code")
LOWER_OP = EntityID("lower_op")
CHILD = EntityID("child")
NAMED_TAIL = EntityID("named_tail")
COMPILE_NODE = EntityID("compile_node")
SELF_LOWER = EntityID("self_lower")

# The operations the compiler lowers.
LOWERED = frozenset({
    "lit",
    "arg",
    "add",
    "sub",
    "mul",
    "lt",
    "eq",
    "if",
    "seq",
    "call",
    "tuple",
    "inspect",
    "record",
    "len",
    "item",
    "slice",
    "concat",
    "let",
    "ref",
    "apply",
    "read",
    "write",
    "code",
    "label",
    "applyv",
    "linksof",
    "closure",
    "catch",
    "raise",
})

# What only node mode lowers.
NODE_ONLY = frozenset({
    "quote",
    "unquote",
    "function",
    "activate",
    "trial",
})

# The operations node mode lowers: its input-form operations (``label`` is
# input-form only) and the five above. The host's ``invalid`` node is lowered
# as well; ``hosted_bootstrap.descriptors`` adds it.
NODE_LOWERED = (LOWERED - {"label"}) | NODE_ONLY


def _lit(value: Any) -> tuple:
    return ("lit", value)


def _arg(name: str) -> tuple:
    return ("arg", name)


def _item(tuple_: tuple, index: int) -> tuple:
    return ("item", tuple_, _lit(index))


@cache
def _written() -> State:
    return parse(SOURCE.read_text(encoding="utf-8"))


def compiler_entities(
    extra: dict[str, EntityID] | None = None,
) -> dict[EntityID, Any]:
    """The compiler's functions and links, and ``self_lower``, which compiles
    the compiler's own ``lower`` by reading it with ``code``. ``extra`` adds
    link names to every function (the interpreter of ``vm.py``, so that they
    can be swapped for versions that run on it).
    """

    found = {entity: function_of(value) or value.content for entity, value in _written().values.items()}

    for entity, content in [*found.items()]:
        if isinstance(content, Function):
            name = EntityID(f"{entity.value}.links")
            table = relation_of(_written().values[name]) if name in found else None
            targets = {} if table is None else {role: end for role, end in table.roles.items() if role != FUNCTION_ROLE}
            found[name] = links(entity, **targets, **extra or {})

    return found


@cache
def first_compiler_state() -> State:
    """The first compiler, loaded; never modified."""

    return load(program(compiler_entities()))
