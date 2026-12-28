import unittest
from unittest.mock import Mock
from gate import select, scope_digest


class GateTests(unittest.TestCase):
    def setUp(self):
        self.issues = {
            n: dict(number=n, title=f"Example {n}", body="original", state="open")
            for n in (1, 2, 3)
        }
        self.batch = dict(
            goal="Test selection", exclude="No production change", stop="After two",
            decisions=[dict(path="docs/roadmap.md",
                            quote="A priority is a proposed ordering of work, not a defect severity or an authorization to change architecture.")],
            tickets=[dict(number=n, title=self.issues[n]["title"], witness="check result",
                          body_sha256=scope_digest(self.issues[n])) for n in (1, 2)])
        self.lookup = Mock(side_effect=self.issues.__getitem__)

    def run_gate(self, branch="main"):
        return select(self.batch, self.lookup, branch=branch)["current"]["number"]

    def complete(self, n):
        self.issues[n].update(state="closed", state_reason="completed")

    def test_only_current(self):
        self.assertEqual(self.run_gate(), 1)
        self.lookup.assert_called_once_with(1)

    def test_next_after_merge(self):
        self.complete(1)
        self.assertEqual(self.run_gate("task/1-example"), 2)

    def test_do_not_promote_followup(self):
        self.complete(1)
        self.complete(2)
        with self.assertRaisesRegex(ValueError, "Batch complete"):
            self.run_gate()
        self.assertEqual(self.lookup.call_count, 2)

    def test_cancelled_prerequisite(self):
        self.issues[1].update(state="closed", state_reason="not_planned")
        with self.assertRaisesRegex(ValueError, "without completion"):
            self.run_gate()

    def test_edited_issue(self):
        self.issues[1]["body"] = "new backend"
        with self.assertRaisesRegex(ValueError, "scope changed"):
            self.run_gate()

    def test_unrelated_checkout(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            self.run_gate("task/181-entry")
        self.lookup.assert_not_called()

    def test_later_branch(self):
        with self.assertRaisesRegex(ValueError, "later ticket"):
            self.run_gate("task/2-example")

    def test_missing_decision(self):
        self.batch["decisions"][0]["quote"] = "Unsupported assumption about the default compiler"
        with self.assertRaisesRegex(ValueError, "changed or missing"):
            self.run_gate()
        self.lookup.assert_not_called()

    def test_empty_batch(self):
        self.batch["tickets"] = []
        with self.assertRaisesRegex(ValueError, "No scheduled"):
            self.run_gate()
        self.lookup.assert_not_called()


if __name__ == "__main__":
    unittest.main()

class DispatchSafety(unittest.TestCase):
    def test_completion_must_match_exactly(self):
        import scheduler
        with unittest.mock.patch.object(scheduler, "hold", side_effect=scheduler.TickFinished) as hold:
            with self.assertRaises(scheduler.TickFinished):
                scheduler.prepare(None, False, "Development hold: Reassess changed or missing decision in Batch complete.md")
            hold.assert_called_once()

    def test_explicit_tick_only(self):
        import subprocess, sys
        from pathlib import Path
        import tempfile, shutil
        with tempfile.TemporaryDirectory() as td:
            for name in ("observe", "paths.py"):
                shutil.copy(Path(__file__).with_name(name), td)
            result = subprocess.run([sys.executable, Path(td)/"observe", "--t"],capture_output=True)
            self.assertEqual(result.returncode, 2)
