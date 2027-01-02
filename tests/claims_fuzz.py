"""GH-401: the claims that ``claims.sr`` lists for random programs, against those that ``contracts.py`` decides.

    python3 -m tests.claims_fuzz [SEED] [PROGRAMS]
"""

import argparse
import random
import sys

from tests.test_claims import differences, random_programs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", nargs="?", type=int, default=random.randrange(10**6))
    parser.add_argument("programs", nargs="?", type=int, default=600)
    options = parser.parse_args()
    print(f"GH-401 claims of random programs: seed {options.seed}", flush=True)
    programs = claims = unreached = 0
    for state in random_programs(options.seed, options.programs):
        count, dead, wrong = differences(state)
        assert not wrong, (programs, wrong)
        programs, claims, unreached = programs + 1, claims + count, unreached + dead
    print(f"{programs} programs, {claims} claims, {unreached} of them out of reach")
    assert programs > options.programs // 2 and claims > 5 * programs and unreached, "too little was tested"


if __name__ == "__main__":
    sys.exit(main())
