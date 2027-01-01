"""One program from several files on disk, for the commands (docs/syntax.md section 9)."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from ..state import State
from .parser import parse_files


def split_files(arguments: Sequence[str]) -> tuple[list[str], list[str]]:
    """The files that a command line starts with, and the rest. The first argument is a file by any name."""

    count = 1

    while count < len(arguments) and arguments[count].endswith(".sr"):
        count += 1

    return list(arguments[:count]), list(arguments[count:])


def read_files(paths: Sequence[str]) -> State:
    """Read one program. Raises ``OSError`` or ``ValueError``."""

    files = []

    for path in paths:
        try:
            files.append((path, Path(path).read_text(encoding="utf-8")))
        except OSError as error:  # a failed read does not say which file it was
            raise OSError(error.errno, error.strerror, path) from None
        except UnicodeDecodeError as error:
            raise ValueError(f"{path}: {error}") from None

    return parse_files(files)


def problem(paths: Sequence[str], error: Exception) -> str:
    """What to say about a program that cannot be loaded, with the file that is the reason if one is."""

    if isinstance(error, OSError):
        return f"{error.filename}: {error.strerror}"

    text = "the program is nested too deeply" if isinstance(error, RecursionError) else str(error)
    return text if text.startswith(tuple(f"{path}: " for path in paths)) else f"{' + '.join(paths)}: {text}"
