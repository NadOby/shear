"""Acceptances and random programs outside the lanes, without LLVM: python3 -B -m tests.generated_checks [--seed N] [--jobs N]

Runs the acceptances of types in text and of contracts, and random typed programs with a seed
drawn here. Each check is its own process. Prints the output of a failure with the command that
repeats it. CI runs this command.
"""
import argparse
import os
import random
import sys
from concurrent.futures import ThreadPoolExecutor

from tests.processes import run

ROUNDS = 3  # of the random programs, each with its own seed


def checks(seed):
    """The longest first, so that the others fill the time beside it."""
    return [
        ("tests.contracts_acceptance", "--seed", str(seed)),
        ("tests.types_text_acceptance",),
        *(("tests.checked_types_fuzz", str(seed + at), "100") for at in range(ROUNDS)),
        *(("tests.conditions_fuzz", str(seed + at), "300") for at in range(ROUNDS)),
        ("tests.types_text_fuzz", str(seed), "150"),
        ("tests.claims_fuzz", str(seed), "300"),
        ("tests.shapes_fuzz", str(seed)),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2, help="checks to run at a time")
    options = parser.parse_args()
    print(f"seed {options.seed}", flush=True)
    with ThreadPoolExecutor(options.jobs) as pool:
        failed = any(list(pool.map(run, checks(options.seed))))
    if failed:
        raise SystemExit("generated checks FAILED")
    print("generated checks passed")


if __name__ == "__main__":
    sys.exit(main())
