"""One program from several files on disk, for the commands (docs/syntax.md section 9)."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from .parser import Source, parse_source


def split_files(arguments: Sequence[str]) -> tuple[list[str], list[str]]:
    """The files that a command line starts with, and the rest. The first argument is a file by any name."""

    count = 1

    while count < len(arguments) and arguments[count].endswith(".sr"):
        count += 1

    return list(arguments[:count]), list(arguments[count:])


def read_files(paths: Sequence[str]) -> Source:
    """Read one program. Raises ``OSError`` or ``ValueError``."""

    files = []

    for path in paths:
        try:
            # Some editors start a file with a byte order mark, which "utf-8-sig" leaves out.
            files.append((path, Path(path).read_text(encoding="utf-8-sig")))
        except OSError as error:  # a failed read does not say which file it was
            raise OSError(error.errno, error.strerror, path) from None
        except UnicodeDecodeError as error:
            raise ValueError(f"{path}: {error}") from None

    return parse_source(files)
