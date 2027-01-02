"""Run a program from the command line (docs/syntax.md section 9).

    python3 -m shear FILE.sr ...                           list the functions
    python3 -m shear FILE.sr ... FUNCTION [ARGUMENT ...]   run one and print its result
    python3 -m shear --check [--json] FILE.sr ...          say all that is wrong, without a run
    python3 -m shear --language                            show the language in one page

A program can be in several files, in any order. Together they are one program.

An argument is written as in program text: 5, -3, true, none, "text", [1, [2, 3]].
Quote it for the shell, as in '"text"' and '[1, 2]'.

Before a function runs, the contracts of the program are proven. The arguments are checked at the
entrance. The list of functions does not prove contracts, and --check does. With --json it prints a list
of problems with file, line, column, message and hint, for programs that read them.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from .canonical import CanonicalNode
from .cells import cell_declaration
from .identity import EntityID
from .lang import _decode, function_at, load, run
from .problems import Problem, certain_failures, of_error, of_program, of_refusal
from .runtime import Runtime
from .state import State
from .syntax import SourceError, parse
from .syntax.files import read_files, split_files
from .syntax.lexer import HALF
from .syntax.printer import _name, _raw_text
from .syntax.types import read, type_text

DONE, REFUSED, UNUSABLE, FAILED = 0, 1, 2, 3
STOPPED, UNREAD = 130, 141  # as a shell reports a program that Ctrl-C or a closed pipe ended


def argument(text: str) -> Any:
    """The value of one data literal. Raises ``ValueError`` for anything else."""

    problem = f'{text} is not a value. Write 5, true, none, "text" or [1, 2], in quotes for the shell.'

    if "\n" in text:
        raise ValueError(problem)

    try:
        cell = parse(f"cell argument: int = {text}").values[EntityID("argument")]
    except SourceError as error:
        raise ValueError(
            f"an argument cannot be used: {error.message}" if error.message == HALF else problem) from None
    except RecursionError:
        raise ValueError("an argument is nested too deeply") from None
    except ValueError as error:  # a limit of the host, such as the number of digits
        raise ValueError(f"an argument cannot be used: {error}") from None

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


def _tell(message: object) -> None:
    """Write to the standard error. A name in a message may hold what would control a terminal."""

    if sys.stderr is not None:  # else ``print`` would take the standard output
        text = str(message)
        print("".join(c if c.isprintable() or c == "\n" else ascii(c)[1:-1] for c in text), file=sys.stderr)


def _discard(stream: Any) -> None:
    """Send what is still to be written there nowhere, so that Python does not fail at its end."""

    if stream is not None:
        os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


def functions(state: State) -> dict[str, str]:
    """Name to function line, with types, in alphabetical order."""

    described, found = read(state), {}

    def typed(mark: str, constraint: Any) -> str:
        return "" if constraint is None else mark + type_text(constraint, described.types, _name)

    for entity in sorted(state.values, key=lambda one: one.value):
        code = function_at(state, entity)

        if code is None:
            continue

        signature = described.signatures.get(entity)
        types = {} if signature is None else dict(signature.params)
        params = ", ".join(_name(param) + typed(": ", types.get(param)) for param in code.params)
        result = "" if signature is None else typed(" -> ", signature.result)
        name = entity.value if entity.value.isprintable() else _name(entity.value)
        found[entity.value] = f"fn {name}({params}){result}"

    return found


def main(arguments: list[str]) -> int:
    """Run the command and return its exit status, without a traceback for anything expected."""

    try:
        try:
            status = _main(arguments)
            if sys.stdout is not None:
                sys.stdout.flush()
            return status
        except KeyboardInterrupt:
            _tell("stopped")
            return STOPPED
    except BrokenPipeError:  # whoever read the output is gone
        _discard(sys.stdout)
        _discard(sys.stderr)
        return UNREAD
    except (OSError, UnicodeEncodeError) as error:  # a full disk, or a character the output cannot hold
        _discard(sys.stdout)
        try:
            _tell(f"the output cannot be written: {getattr(error, 'strerror', None) or error}")
        except OSError:
            _discard(sys.stderr)
        return FAILED


def _main(arguments: list[str]) -> int:
    def say(status: int, message: object) -> int:
        _tell(message)
        return status

    if arguments == ["--language"]:
        print((Path(__file__).parent / "language.sr").read_text(encoding="utf-8"), end="")
        return DONE

    def tell(status: int, problems: list[Problem]) -> int:
        if as_data:
            print(json.dumps([one.data() for one in problems], indent=2))
        else:
            for one in problems:
                _tell(one)

        return status

    check = arguments[:1] == ["--check"]
    as_data = check and arguments[1:2] == ["--json"]

    if check:
        arguments = arguments[1 + as_data:]

    if not arguments or arguments[0].startswith("-"):
        if as_data:
            return tell(UNUSABLE, [Problem("--check --json needs the names of files that end in .sr")])

        if check or arguments not in (["-h"], ["--help"]):
            return say(UNUSABLE, __doc__)

        print(__doc__)
        return DONE

    paths, rest = split_files(arguments)
    path = " + ".join(paths)

    if check and rest:
        return tell(UNUSABLE, [Problem(f"{rest[0]} is not a file of SHEAR. Its name must end in .sr")])

    try:
        source = read_files(paths)
        state = load(source.state)
        known = functions(state)
    except (OSError, RecursionError, ValueError) as error:
        return tell(UNUSABLE, of_error(paths, error))

    if check:
        problems = of_program(paths, source, state)

        if not problems and not as_data:
            print(f"{path}: no problems")

        return tell(REFUSED if problems else DONE, problems)

    if not known:
        return say(UNUSABLE, f"{path} has no functions")

    if not rest:
        tell(DONE, certain_failures(paths, source, state))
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
        return tell(REFUSED, of_refusal(paths, error, source, state))

    tell(DONE, certain_failures(paths, source, state))

    try:
        result = plain(run(runtime, EntityID(name), *values))
    except RecursionError:
        return say(FAILED, f"{name} failed: a value is nested too deeply")
    except ValueError as error:
        return say(FAILED, f"{name} failed: {error}{_detail(error)}")

    try:
        print(_raw_text(result))
    except (RecursionError, ValueError) as error:  # a number with too many digits for the host
        return say(FAILED, f"{name} has a result that cannot be printed: {error}")

    return DONE
