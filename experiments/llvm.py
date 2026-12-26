"""Offline GH-184 builds. Run python3 -m experiments.llvm DIR."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import native, llvm_emitter

CLANG = ["clang", "-std=c11", "-O0", "-fno-inline", "-Wall", "-Wextra", "-Werror"]
TOOLS = ("clang", "llvm-as", "opt", "llc")


def pipeline(control):
    first = (CLANG + ["-S", "-emit-llvm", "program.c", "-o", "program.ll"] if control
             else CLANG + ["-c", "driver.c", "-o", "driver.o"])
    objects = ["program.o"] if control else ["program.o", "driver.o"]
    return [
        first,
        ["llvm-as", "program.ll", "-o", "program.bc"],
        ["opt", "-passes=verify", "-disable-output", "program.bc"],
        ["llc", "-O0", "-relocation-model=pic", "-filetype=obj", "program.bc", "-o", "program.o"],
        ["clang", *objects, "-o", "program"],
        *([tool, "--version"] for tool in TOOLS),
        ["clang", "-dumpmachine"],
    ]


def build(session, version, destination, emitter, *, control=False):
    translator = native if control else llvm_emitter
    source, manifest = translator.translate(session, version, emitter)
    commands = pipeline(control)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        companion = "program.c" if control else "driver.c"
        (root / ("program.c" if control else "program.ll")).write_text(source)
        if not control:
            (root / companion).write_bytes(Path(__file__).with_name("llvm_driver.c").read_bytes())
        outputs = [subprocess.run(command, cwd=root, check=True, stdout=subprocess.PIPE,
                                  text=True).stdout.strip() for command in commands]
        files = {name: (root / name).read_bytes() for name in ("program.ll", companion, "program")}
        manifest.update(commands=commands, target=outputs[-1],
                        versions=dict(zip(TOOLS, outputs[-1-len(TOOLS):-1], strict=True)),
                        hashes={name: sha256(data).hexdigest() for name, data in files.items()})
        destination.mkdir()
        for name, data in files.items():
            (destination / name).write_bytes(data)
        (destination / "manifest.json").write_text(json.dumps(manifest, indent=2))
        binary = destination / "program"
        binary.chmod(0o755)
        return binary.resolve()


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir()
    for route, translator in (("control", native), ("direct", llvm_emitter)):
        emitter = translator.prepare_emitter()
        for n in (7, 9):
            session = native.prepare(native.graph(n))
            build(session, session.target_runtime.active, output / f"{route}-{n}", emitter,
                  control=route == "control")
