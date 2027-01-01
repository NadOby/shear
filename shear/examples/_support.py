"""Shared helpers that load and build canary corpus programs.

Not part of the corpus data format itself (docs/corpus.md section 2); it
just avoids repeating the ``State``/``Value`` plumbing in every example
module.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .. import EntityID, State, Value
from ..syntax import parse


def program(entities: Mapping[EntityID, Any]) -> State:
    """Build a State from a mapping of entity to semantic content."""

    return State.create({
        entity: Value.create(entity, content)
        for entity, content in entities.items()
    })


def from_file(name: str) -> State:
    """The program in the text file ``name.shear`` beside this module."""

    return parse(Path(__file__).with_name(f"{name}.shear").read_text(encoding="utf-8"))
