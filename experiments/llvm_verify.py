"""GH-184 rows A–C and L. Run alongside experiments.llvm_negative."""
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shear import Runtime
from shear.lang import LanguageError, run
from tests.live_support import admitted_run, no_host_lowering
from . import llvm, llvm_emitter, native, verify
from .native import ENTRY, ID, graph, prepare
from .verify import ERROR


class Parity(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.empty = self.root / "empty"
        self.empty.mkdir()
        self.reference = native.prepare_emitter()
        self.direct = llvm_emitter.prepare_emitter()

    def check_cli(self, binaries, args, status, out="", err=""):
        for binary in binaries:
            with self.subTest(binary=binary, args=args):
                verify.Native.check_cli(self, binary, args, status, out, err)

    def builds(self, session, dest, n):
        version = session.target_runtime.active
        dest.mkdir()
        reference = native.build(session, version, dest / "reference", self.reference)
        control = llvm.build(session, version, dest / "control", self.reference, control=True)
        direct = llvm.build(session, version, dest / "direct", self.direct)
        manifest = json.loads((reference.parent / "manifest.json").read_text())
        self.assertEqual(len(manifest["nodes"]), 10)
        c = (reference.parent / "program.c").read_bytes()
        self.assertEqual((control.parent / "program.c").read_bytes(), c)
        self.assertEqual(manifest["source"], sha256(c).hexdigest())
        self.assertEqual(manifest["binary"], sha256(reference.read_bytes()).hexdigest())
        sources = [c]
        for binary in (control, direct):
            root = binary.parent
            data = json.loads((root / "manifest.json").read_text())
            for key in ("compiler", "state", "generation", "nodes"):
                self.assertEqual(data[key], manifest[key])
            emitter = self.direct if binary == direct else self.reference
            self.assertEqual(data["emitter"], emitter.target_runtime.active.state.id.value)
            self.assertEqual(data["emitter"] == manifest["emitter"], binary == control)
            self.assertEqual(data["commands"], llvm.pipeline(binary == control))
            self.assertEqual(data["target"], manifest["target"])
            self.assertEqual(set(data["versions"]), set(llvm.TOOLS))
            self.assertTrue(all(data["versions"].values()))
            companion = "program.c" if binary == control else "driver.c"
            self.assertEqual(data["hashes"], {
                name: sha256((root / name).read_bytes()).hexdigest()
                for name in ("program", "program.ll", companion)})
            ir = (root / "program.ll").read_text()
            sources.append(ir)
            self.assertIn("icmp slt i64", ir)
            self.assertRegex(ir, r"call .*@offset\(")
            self.assertRegex(ir, rf"add (?:nsw )?i64 %\w+, {n}\n")
        self.assertIn("""  %negative = icmp slt i64 %x, 0
  br i1 %negative, label %then, label %else
then:
  %result = call i64 @offset(i64 %x)
  ret i64 %result
else:
  ret i64 %x""", ir)
        return (reference, control, direct), sources

    def test_revisions(self):
        before, after = graph(7), graph(9)
        self.assertEqual(before.values.keys(), after.values.keys())
        self.assertEqual([k for k in before.values if before.values[k] != after.values[k]],
                         [ID("offset/0.2")])
        for state, low, minus in [(before, -2147483641, 6), (after, -2147483639, 8)]:
            cases = [(-2147483648, low), (-1, minus), (0, 0), (1, 1),
                     (2147483647, 2147483647)]
            original = None
            for i in range(2):
                session = prepare(state)
                dest = self.root / f"{minus}-{i}"
                with no_host_lowering():
                    binary, source = self.builds(session, dest, 7 if state is before else 9)
                if original is not None:
                    self.assertEqual(source, original)
                original = source
                for execute in (partial(run, Runtime(state), ENTRY),
                                partial(admitted_run, session, ENTRY)):
                    for x, expected in cases:
                        self.assertEqual(execute(x), expected)
                    for b in (True, False):
                        with self.assertRaises(LanguageError) as caught:
                            execute(b)
                        exc = caught.exception
                        self.assertEqual(exc.error, (
                            "language", "wrong_kind",
                            (("expected", "int"), ("got", "bool"), ("operation", "lt")),
                            (ENTRY, ID("entry/0.1"))))
                        self.assertEqual(str(exc), "entry: lt operands must be int")
                        self.assertEqual(execute(-1), minus)
                for x, expected in cases:
                    self.check_cli(binary, [str(x)], 0, f"{expected}\n")
                for token in ("true", "false"):
                    self.check_cli(binary, [token], 1, err=ERROR)
                    self.check_cli(binary, ["-1"], 0, f"{minus}\n")
                for args in ([], ["0", "1"], [""], ["+1"], [" 1"], ["1 "],
                             ["01"], ["-0"], ["True"], ["-2147483649"],
                             ["2147483648"], ["9" * 100]):
                    self.check_cli(binary, args, 2)

    def test_stage_recovery(self):
        real_run = subprocess.run
        for control, emitter in ((True, self.reference), (False, self.direct)):
            commands = llvm.pipeline(control)
            for index, failed in enumerate(commands):
                with self.subTest(control=control, failed=failed):
                    dest = self.root / f"{control}-{index}"
                    session = prepare(graph(7))
                    version = session.target_runtime.active
                    seen = []

                    def inject(command, **kwargs):
                        seen.append(command)
                        if len(seen) == index + 1:
                            raise subprocess.CalledProcessError(1, command)
                        return real_run(command, **kwargs)

                    with patch("subprocess.run", side_effect=inject):
                        with self.assertRaises(subprocess.CalledProcessError) as caught:
                            llvm.build(session, version, dest, emitter, control=control)
                    self.assertEqual(caught.exception.cmd, failed)
                    self.assertEqual(seen, commands[:index + 1])
                    self.assertFalse(dest.exists())
                    retry = prepare(graph(7))
                    binary = llvm.build(retry, retry.target_runtime.active, dest, emitter,
                                        control=control)
                    verify.Native.check_cli(self, binary, ["-1"], 0, "6\n")


if __name__ == "__main__":
    unittest.main()
