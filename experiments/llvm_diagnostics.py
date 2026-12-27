"""GH-189 diagnostic regression. Run python3 -m unittest experiments.llvm_diagnostics."""
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from . import llvm
from .llvm_campaign import bounded_run, failure_kind


class Diagnostics(unittest.TestCase):
    def test_missing_input_and_bad_return(self):
        command = llvm.pipeline(False)[1]
        with TemporaryDirectory() as root:
            for source, expected in (
                (None, "infrastructure failure"),
                ("define i64 @wrong() { ret i1 0 }", "invalid IR"),
            ):
                if source is not None:
                    Path(root, "program.ll").write_text(source)
                with self.subTest(source=source), self.assertRaises(subprocess.CalledProcessError) as caught:
                    bounded_run(subprocess.run, command, cwd=root, check=True, text=True)
                self.assertEqual(failure_kind(caught.exception), expected)
