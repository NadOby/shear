"""GH-406: the rules of ``shapes.sr`` for random shapes, each compared with values.

    python3 -m tests.shapes_fuzz [SEED] [TIMES]

Whole functions are checked by ``tests.native_shapes_acceptance``, because native code is much faster.
"""

import argparse
import random
import sys
import unittest

from tests.test_shapes import Rules


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", nargs="?", type=int, default=random.randrange(10**6))
    parser.add_argument("times", nargs="?", type=int, default=5, help="how often the number of cases of the unit tests")
    options = parser.parse_args()
    print(f"GH-406 rules about shapes: seed {options.seed}", flush=True)
    Rules.seed, Rules.times = options.seed, options.times
    return not unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Rules)).wasSuccessful()


if __name__ == "__main__":
    sys.exit(main())
