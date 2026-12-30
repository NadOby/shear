"""Tests for the CI test-lane partition."""

import contextlib
import io
from pathlib import Path
import unittest

from tests.lanes import LANES, lane_command, run_all, suite_for, validate_partition


class LanePartitionTests(unittest.TestCase):
    def test_every_ordinary_test_module_belongs_to_exactly_one_lane(self):
        validate_partition()

        ordinary = {
            path.stem
            for path in Path(__file__).parent.glob("test_*.py")
        }
        assigned = [
            module
            for modules in LANES.values()
            for module in modules
        ]

        self.assertEqual(set(assigned), ordinary)
        self.assertEqual(len(assigned), len(set(assigned)))

    def test_every_lane_loads_tests(self):
        for lane in LANES:
            with self.subTest(lane=lane):
                suite = suite_for(lane)
                self.assertGreater(suite.countTestCases(), 0)

    def test_unknown_lane_is_rejected(self):
        with self.assertRaisesRegex(RuntimeError, "unknown test lane"):
            suite_for("not-a-lane")


    def test_all_runs_every_lane_once_with_its_own_command(self):
        seen = []

        def run(lane):
            seen.append(lane)
            return 0, ""

        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(run_all(jobs=3, run=run), 0)

        self.assertEqual(sorted(seen), sorted(LANES))
        self.assertEqual(
            lane_command("core-model")[1:],
            ["-m", "tests.lanes", "core-model"],
        )

    def test_all_fails_when_any_lane_fails(self):
        def run(lane):
            return (1, "boom\n") if lane == "syntax-reconcile" else (0, "")

        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            self.assertEqual(run_all(jobs=2, run=run), 1)

        self.assertIn("===== syntax-reconcile (FAILED) =====\nboom", output.getvalue())
        self.assertNotIn("all lanes passed", output.getvalue())

    def test_the_end_names_the_failures_of_every_lane(self):
        reports = {
            "core-model": (1, "test_a (tests.a) ... FAIL\nFAIL: test_a (tests.a)\nERROR: test_b (tests.b) (case=1)\n"
                              "FAIL: test_a (tests.a)\nFAILED (failures=2, errors=1)\n"),
            "mutation": (1, "Segmentation fault\n"),
        }
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            self.assertEqual(run_all(jobs=2, run=lambda lane: reports.get(lane, (0, "ERROR: ignored\n"))), 1)

        self.assertEqual(output.getvalue().splitlines()[-4:], [
            f"FAILED lanes: 2 of {len(LANES)}",
            "  core-model: FAIL test_a (tests.a)",
            "  core-model: ERROR test_b (tests.b) (case=1)",
            "  mutation: no failed test is named, see the lane's output",
        ])

    def test_the_end_says_when_every_lane_passed(self):
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            run_all(jobs=2, run=lambda lane: (0, ""))

        self.assertEqual(output.getvalue().splitlines()[-1], "all lanes passed")


if __name__ == "__main__":
    unittest.main()
