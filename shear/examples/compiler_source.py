"""The compiler of bytecode.md written in SHEAR (docs/self_hosting.md,
roadmap tasks 8 and 30).

One lowering core, ``lower_op(e, mode)``, makes every lowering decision: which
instructions an operation produces, their operands and their order. Two thin
entry points differ only in how they refer to children and link targets:

* ``lower(e)`` (expanded mode) takes an expression in input form, as
  ``("code", f)`` returns it, and gives the chunk of that expression with every
  ``EVAL``, ``GOTO``, ``BRANCH``, ``CATCH``, ``LETBIND`` and ``CLOSURE``
  holding the chunk of its child, and every call, read, write, ``ref``,
  ``code`` and ``linksof`` naming its link.
* ``compile_node(d)`` (node mode) takes a descriptor ``(e, identity)`` that the
  host builds from one graph-form node: ``e`` is the node's operation and
  operands in input-form order, with children as ``EntityID`` and link names
  replaced by their resolved targets. It gives the node's chunk exactly as
  ``shear.bytecode.lower`` does, children and targets by ``EntityID``.

Expanded mode covers every operation but ``quote``, ``unquote``, ``function``,
``activate`` and ``trial``, which lower to the ``RAISE`` of an unknown
operation. Node mode lowers those five too (``NODE_LOWERED``; the task-31
hosted route, docs/live_evolution.md section 2.3) and an ``invalid`` node to
the ``RAISE`` of its problem. Their operands are the descriptor's:
``quote`` takes its template, then its holes; ``function`` its parameters and
body; ``activate`` its ``(link, problem)`` entries, its resolved targets and
its values as a tuple; ``trial`` its entries, targets, call problem and call
target, then its arguments and values as two tuples.
``tests/test_self_hosting.py`` and ``tests/test_hosted_pipeline.py`` check
both entry points against ``shear.bytecode``.

``self_hosting.py`` re-exports this module's public names.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from .. import EntityID
from ..lang import FUNCTION_ROLE, Function, function_of, links
from ..relations import relation_of
from ..state import State
from ..syntax import parse

SOURCE = Path(__file__).resolve().parents[1] / "compiler.sr"

LOWER = EntityID("lower")
UPPER = EntityID("upper")
EVALS = EntityID("evals")
SEQ_CODE = EntityID("seq_code")
LOWER_OP = EntityID("lower_op")
CHILD = EntityID("child")
NAMED_TAIL = EntityID("named_tail")
COMPILE_NODE = EntityID("compile_node")
SELF_LOWER = EntityID("self_lower")

# The entry points; the host selects node mode by calling compile_node.
EXPANDED = 0
NODE = 1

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

# What only node mode lowers. Expanded mode gives these the RAISE of an
# unknown operation, as it always has.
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
