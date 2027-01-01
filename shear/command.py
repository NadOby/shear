"""Run a program from the command line (docs/syntax.md section 9).

    python3 -m shear FILE.sr                           list its functions
    python3 -m shear FILE.sr FUNCTION [ARGUMENT ...]   run one and print its result

An argument is written as in program text: 5, -3, true, none, "text", [1, [2, 3]].
Quote it for the shell, as in '"text"' and '[1, 2]'.

The program is loaded as by any other host: its contracts are proven first, and the arguments
are checked at the entrance. Exit status: 0 for a result, 1 if the program is refused, 2 if the
file, the function or an argument cannot be used, 3 if the run fails.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from .canonical import CanonicalNode
from .cells import cell_declaration
from .identity import EntityID
from .lang import _decode, function_at, load, run
from .runtime import Runtime
from .state import State
from .syntax import SourceError, parse, render
from .syntax.printer import _raw_text

DONE, REFUSED, UNUSABLE, FAILED, STOPPED = 0, 1, 2, 3, 130


def argument(text: str) -> Any:
    """The value of one data literal. Raises ``ValueError`` for anything else."""

    problem = f'{text} is not a value. Write 5, true, none, "text" or [1, 2], in quotes for the shell.'

    if "\n" in text:
        raise ValueError(problem)

    try:
        cell = parse(f"cell argument: int = {text}").values[EntityID("argument")]
    except SourceError:
        raise ValueError(problem) from None

    return plain(cell_declaration(cell).initial)


def plain(value: Any) -> Any:
    """``value`` with every tuple in it as a Python tuple, also one that is still canonical."""

    if isinstance(value, CanonicalNode):
        decoded = _decode(value)
        return plain(decoded) if type(decoded) is tuple else value

    return tuple(map(plain, value)) if type(value) is tuple else value


def _detail(error: ValueError) -> str:
    """What a program gave with its ``raise``. The message of other errors says it already."""

    origin, _, detail, _ = getattr(error, "error", ("", "", None, None))
    try:
        return f" {_raw_text(plain(detail))}" if origin == "program" else ""
    except (RecursionError, ValueError):  # as for a result that cannot be printed
        return " <cannot be printed>"


def functions(state: State) -> dict[str, str]:
    """Name to function line, with types, in alphabetical order."""

    found = {}

    for entity in sorted(state.values, key=lambda one: one.value):
        if function_at(state, entity) is None:
            continue

        line = ""

        # A long function line is broken inside its parentheses.
        for part in render(state, entity).splitlines():
            line += part.strip() if line.endswith("(") or not line or part.strip().startswith(")") else f" {part.strip()}"

            if line.count("(") == line.count(")"):
                break

        found[entity.value] = line.removesuffix(":").replace(",)", ")")

    return found


def main(arguments: list[str]) -> int:
    def say(status: int, message: object) -> int:
        print(message, file=sys.stderr)
        return status

    if not arguments or arguments[0].startswith("-"):
        asked = arguments in (["-h"], ["--help"])
        print(__doc__, file=sys.stdout if asked else sys.stderr)
        return DONE if asked else UNUSABLE

    path, *rest = arguments

    try:
        state = load(parse(Path(path).read_text(encoding="utf-8")))
        known = functions(state)
    except RecursionError:
        return say(UNUSABLE, f"{path}: the program is nested too deeply")
    except OSError as error:
        return say(UNUSABLE, f"{path}: {error.strerror}")
    except ValueError as error:
        return say(UNUSABLE, f"{path}: {error}")

    if not rest:
        print("\n".join(known.values()))
        return DONE

    name, *texts = rest

    if name not in known:
        return say(UNUSABLE, f"{path} has no function {name}. It has: {', '.join(known)}")

    try:
        values = [argument(text) for text in texts]
    except ValueError as error:
        return say(UNUSABLE, error)

    if len(values) != len(function_at(state, EntityID(name)).params):
        return say(UNUSABLE, f"{name} gets {len(values)} argument(s). It is {known[name]}")

    try:
        runtime = Runtime(state)
    except ValueError as error:
        return say(REFUSED, f"{path} is refused: {error}")

    try:
        result = plain(run(runtime, EntityID(name), *values))
    except KeyboardInterrupt:
        return say(STOPPED, "stopped")
    except RecursionError:
        return say(FAILED, f"{name} failed: a value is nested too deeply")
    except ValueError as error:
        return say(FAILED, f"{name} failed: {error}{_detail(error)}")

    try:
        print(_raw_text(result))
    except (RecursionError, ValueError) as error:  # a number with too many digits for the host
        return say(FAILED, f"{name} has a result that cannot be printed: {error}")

    return DONE
