"""Portable workflow regressions. No network, credentials or model calls."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".agents/skills"


def script(skill):
    return SKILLS / ("shear-" + skill) / "scripts/run.py"


class DevelopmentSkills(unittest.TestCase):
    def test_discovery_and_dispatch(self):
        for task in ("coordinate", "verify", "review", "operate"):
            name = "shear-" + task
            definition = (SKILLS / name / "SKILL.md").read_text()
            alias = ROOT / ".claude"
            self.assertTrue(definition.startswith(f"---\nname: {name}\ndescription: "))
            if alias.is_symlink():
                self.assertEqual(alias.readlink(), Path(".agents"))
                self.assertTrue((alias / "skills" / name / "SKILL.md").samefile(SKILLS / name / "SKILL.md"))
            elif alias.is_dir() and not (ROOT / ".git").exists():
                # A mutation campaign copies the tree without Git and follows links.
                self.assertEqual((alias / "skills" / name / "SKILL.md").read_text(), definition)
            else:
                # A non-symlink checkout may materialize the Git link as text.
                self.assertEqual(alias.read_text(), ".agents")
            subprocess.run([sys.executable, ROOT / "shear_dev.py", task, "--help"],
                           check=True, capture_output=True)

    def test_skill_sections(self):
        for task in ("coordinate", "verify", "review", "operate"):
            with self.subTest(task=task):
                text = (script(task).parents[1] / "SKILL.md").read_text()
                _, _, body = text.split("---", 2)
                self.assertTrue(body.strip().startswith("## Overview\n"))
                self.assertNotIn("## Metadata", body)
                for field in ("name", "description"):
                    self.assertEqual(text.count(f"\n{field}:"), 1)
                rest = body.strip().removeprefix("## Overview")
                instructions, usage = rest.split("## When to Apply", 1)
                overview, steps = instructions.split("\n## ", 1)
                self.assertTrue(overview.strip() and steps.strip())
                cases, resources = usage.split("## Resources", 1)
                self.assertIn("- ", cases)
                self.assertIn("scripts/run.py", resources)

    def test_skill_archives(self):
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run([sys.executable, ROOT / "shear_dev.py", "package", temp],
                           check=True, capture_output=True)
            for task in ("coordinate", "verify", "review", "operate"):
                name = "shear-" + task
                with zipfile.ZipFile(Path(temp) / (name + ".zip")) as archive:
                    expected = {name + "/SKILL.md", name + "/scripts/run.py"}
                    if task == "operate":
                        expected.add(name + "/roles.json")
                    self.assertEqual(set(archive.namelist()), expected)
                    self.assertIsNone(archive.testzip())

    def test_issue_pin_changes_and_refuses_pr(self):
        digest = runpy.run_path(str(script("coordinate")))["digest"]
        issue = dict(number=4, title="scope", body="first", state="open")
        for field in ("title", "body"):
            self.assertNotEqual(digest(issue, 4), digest(issue | {field: "change"}, 4))
        for change in ({"number": 8}, {"state": "closed"}, {"pull_request": {}}):
            self.assertRaises(ValueError, digest, issue | change, 4)

    def test_verification_stops_on_failure(self):
        main = runpy.run_path(str(script("verify")))["main"]
        with patch.object(sys, "argv", ["run", "all"]), patch("subprocess.run") as run:
            run.return_value.returncode = 7
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 7)
            run.assert_called_once()

    def test_wrong_head_refuses_hosted_evidence(self):
        inspect = runpy.run_path(str(script("review")))["inspect_pr"]
        with patch("subprocess.run") as run, contextlib.redirect_stdout(io.StringIO()):
            run.return_value.stdout = '{"headRefOid":"other"}'
            self.assertRaises(ValueError, inspect, 1, "reviewed")
            run.assert_called_once()

    def test_role_policy_and_local_bindings(self):
        resolve = runpy.run_path(str(script("operate")))["resolve"]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch.dict(resolve.__globals__, STATE=path):
                self.assertRaises(FileNotFoundError, resolve, "routine")
                self.assertEqual(resolve("routine", "explicit"), "explicit")
                config = path / "models.json"
                config.write_text('{"economy":"small","coding":"general","reasoning":"deep"}')
                self.assertEqual(resolve("routine"), "small")
                for role in ("select", "complex", "publish"):
                    self.assertEqual(resolve(role), "general")
                for role in ("design", "review"):
                    self.assertEqual(resolve(role), "deep")
                self.assertEqual(resolve("review", "override"), "override")
                for bad in ("{}", "[]", '{"economy":" "}', '{"economy":3}'):
                    config.write_text(bad)
                    self.assertRaises(ValueError, resolve, "routine")

    def test_adapter_holds_and_release(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            main = runpy.run_path(str(script("operate")))["main"]
            argv = ["run", "step", "review", "--model", "strong",
                    "--adapter", str(path / "adapter")]
            row = dict(issue="1", revision="abc", next="verify", summary="tested",
                       outcome="continue", reported_model="different")
            with patch.dict(main.__globals__, STATE=path), patch("subprocess.run") as run, \
                    patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                run.return_value.stdout = json.dumps(row)
                self.assertRaises(SystemExit, main)
                self.assertRaises(SystemExit, main)
                run.assert_called_once()
                self.assertFalse((path / "active").exists())
                argv.append("--resume")
                run.return_value.stdout = json.dumps(row | dict(
                    outcome="wait", retry_seconds=120, reported_model=None))
                main()
                self.assertRaises(SystemExit, main)
                self.assertEqual(run.call_count, 2)
                rows = (path / "events.jsonl").read_text().splitlines()
                self.assertEqual([json.loads(r)["audit"] for r in rows], ["mismatch", "unknown"])
                (path / "active").touch()
                self.assertRaises(FileExistsError, main)
                self.assertTrue((path / "active").exists())
