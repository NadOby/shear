#!/usr/bin/env python3
"""Run SHEAR's documented integration checks from the repository root."""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path


CHECKS: dict[str, list[str]] = {
    "docs": ["-m", "unittest", "tests.test_docs"],
    "lanes": ["-m", "tests.lanes", "--all"],
    "probes": [
        "-m",
        "unittest",
        "discover",
        "-s",
        "tests",
        "-t",
        ".",
        "-p",
        "constraint_function_*_probe.py",
        "-v",
    ],
    "golden": ["-m", "tests.golden", "--against", "origin/main"],
}
ORDER = ("docs", "lanes", "probes", "golden")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=(*ORDER, "all"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    root = Path.cwd()
    if not (root / "tests/lanes.py").is_file():
        parser.error("run from the SHEAR repository root")
    selected = ORDER if args.check == "all" else (args.check,)
    for name in selected:
        command = [sys.executable, *CHECKS[name]]
        print(shlex.join(command), flush=True)
        if args.dry_run:
            continue
        result = subprocess.run(command, cwd=root, check=False)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
