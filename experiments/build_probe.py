"""GH-190 closed feasibility replay. Run python3 -m experiments.build_probe."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from shear.lang import load
from shear.syntax import parse, render_program

from . import llvm, llvm_emitter, native
from .build_reference import compare
from .llvm_campaign import observe
from .llvm_inputs import cases

CHECK = TestCase()
SCHEMA = (
    ("driver", (), "driver.o"),
    ("assemble", (), "program.bc"),
    ("verify", ("assemble",), "verified"),
    ("object", ("assemble", "verify"), "program.o"),
    ("build", ("object", "driver"), "program"),
    ("test", ("build",), "passed"),
)
FILES = ("driver.o", "program.bc", "program.o", "program")
EMPTY = ("",) * 5


def validate(rows, old, current):
    # Independent host oracle. Exact topology also excludes cycles and aliases.
    changed = {i for i in range(5) if old[i] != current[i]}
    inputs = ({0, 2, 3}, {1, 2}, {1, 2}, {1, 2}, set(range(4)), set(range(5)))
    if type(rows) is not tuple or len(rows) != len(SCHEMA):
        raise ValueError("incomplete plan")
    for row, schema, keys in zip(rows, SCHEMA, inputs, strict=True):
        if (type(row) is not tuple or len(row) != 4 or row[:3] != schema
                or row[3] is not bool(keys & changed)):
            raise ValueError("invalid step")


def digest(data):
    return sha256(data).hexdigest()


class Replay:
    def __init__(self):
        state = load(parse(Path(__file__).with_name("build.shear").read_text()))
        self.planner = native.prepare(state)
        print(state.id.value, render_program(state))
        self.emitter = llvm_emitter.prepare_emitter()
        self.snapshot = None
        # Freeze the installed toolchain for the lifetime of this replay.
        self.commands = llvm.pipeline(False)[:5]
        self.metadata = tuple(subprocess.check_output(cmd, text=True).strip()
                              for cmd in llvm.pipeline(False)[5:])

    def run(self, n, flag="-O0", seed=190, *, reference=False):
        prior, self.snapshot = self.snapshot, None
        old, files = prior or (EMPTY, {})
        if flag not in ("-O0", "-O1"):
            raise ValueError("driver optimization")
        session = native.prepare(native.graph(n))
        source, manifest = llvm_emitter.translate(session, session.target_runtime.active, self.emitter)
        driver = Path(__file__).with_name("llvm_driver.c").read_bytes()
        current = (digest(driver), digest(source.encode()), self.metadata, flag, seed)
        args = tuple(value for pair in zip(old, current, strict=True) for value in pair)
        rows = self.planner.run(native.ID("plan"), *args)
        validate(rows, old, current)
        commands = [cmd.copy() for cmd in self.commands]
        commands[0][commands[0].index("-O0")] = flag
        executed = []
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "driver.c").write_bytes(driver)
            (root / "program.ll").write_text(source)
            binary = root / "program"
            for name, data in files.items():
                (root / name).write_bytes(data)
            if files:
                binary.chmod(0o755)
            for index, (step, _, output, dirty) in enumerate(rows):
                if not dirty:
                    continue
                executed.append(step)
                if step == "test":
                    for argv, expected, _ in cases(seed, n):
                        CHECK.assertEqual(observe(binary, argv), expected)
                else:
                    if output in FILES:
                        (root / output).unlink(missing_ok=True)
                    subprocess.run(commands[index], cwd=root, check=True, timeout=30)
                    if output in FILES and not (root / output).stat().st_size:
                        raise ValueError("empty artifact")
            artifacts = {name: (root / name).read_bytes() for name in FILES}
            manifest.update(target=self.metadata[-1],
                            versions=dict(zip(llvm.TOOLS, self.metadata[:-1], strict=True)),
                            hashes={k: digest((root / k).read_bytes())
                                    for k in ("driver.c", "program.ll", "program")})
            if reference:
                print("reference cases", compare(root / "reference", session, self.emitter,
                                                 n, seed, manifest, binary))
                print(json.dumps(manifest))
        self.snapshot = current, artifacts
        print(n, flag, seed, executed)
        return executed


def replay():
    probe = Replay()
    all_steps = [row[0] for row in SCHEMA]
    CHECK.assertEqual(probe.run(7, reference=True), all_steps)
    with patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
        CHECK.assertEqual(probe.run(7), [])
    CHECK.assertEqual(probe.run(9, reference=True), all_steps[1:])
    CHECK.assertEqual(probe.run(9, "-O1"), ["driver", "build", "test"])
    CHECK.assertEqual(probe.run(9, "-O1", 191), ["test"])

    # Fail verification after assembly has replaced a cached bitcode file.
    run = subprocess.run
    def fail(command, **kwargs):
        if command[0] == "opt":
            raise subprocess.CalledProcessError(1, command)
        return run(command, **kwargs)

    with patch("subprocess.run", side_effect=fail) as calls:
        with CHECK.assertRaises(subprocess.CalledProcessError):
            probe.run(7, "-O1")
        CHECK.assertEqual([c.args[0][0] for c in calls.call_args_list], ["llvm-as", "opt"])
    CHECK.assertIsNone(probe.snapshot)
    CHECK.assertEqual(probe.run(7, "-O1"), all_steps)

    original = probe.planner
    for label, replacement in (
        ("missing", ("verify", ("absent",), "verified", True)),
        ("cycle", ("verify", ("object",), "verified", True)),
        ("conflict", ("verify", ("assemble",), "driver.o", True)),
        ("stale", ("verify", ("assemble",), "verified", False)),
    ):
        def corrupt(*args):
            rows = original.run(*args)
            return rows[:2] + (replacement,) + rows[3:]

        with patch.object(probe, "planner") as planner, patch("subprocess.run") as tools:
            planner.run.side_effect = corrupt
            with CHECK.assertRaisesRegex(ValueError, "invalid step"):
                probe.run(9)
            tools.assert_not_called()
            CHECK.assertIsNone(probe.snapshot)
        print("rejected", label)
    CHECK.assertEqual(probe.run(9), all_steps)


if __name__ == "__main__":
    replay()
