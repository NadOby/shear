"""Offline GH-188 comparison. Run with python3 -m experiments.control_campaign."""
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from shear import Runtime
from shear.examples import EXAMPLES, control
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import artifact_id
from shear.lang import Function, function_of, load, run
from tests.generation import case_count, seeds
from tests.live_support import no_host_lowering

from .control_emitter import prepare_emitter, subset, translate
from .native import ID, prepare
from .control_variant import VARIANT


def inventory():
    supported = []
    for example in EXAMPLES:
        values = example.program.values
        if len(values) != 1:
            print(example.name, "multiple entities")
            continue
        function = function_of(next(iter(values.values())))
        if function is None:
            raise AssertionError(example.name)
        subset(function)
        supported.append(example.name)
    if supported != [e.name for e in control.EXAMPLES]:
        raise AssertionError(supported)
    print("supported", supported)


def rows(seed, arity):
    random = Random(seed)
    low, high = -(2**31), 2**31 - 1
    for value in (low, -1, 0, 1, high):
        yield (value,) * arity
    for triple in ((low, 0, high), (-1, -1, 1),
                   (random.randint(low, -1), random.randint(1, high),
                    random.randint(low, high))):
        yield from dict.fromkeys(permutations(triple, arity))


def build(root, session, emitter, arity, site):
    directory = root / site
    directory.mkdir()
    version = session.target_runtime.active
    with no_host_lowering():
        ir, records = translate(session, version, emitter)
    print(site, ir, json.dumps(records, sort_keys=True))
    (directory / "control.ll").write_text(ir)
    driver = Path(__file__).with_name("control_driver.c").resolve()
    for command in (
        ["llvm-as", "control.ll", "-o", "control.bc"],
        ["opt", "-passes=verify", "-disable-output", "control.bc"],
        ["llc", "-filetype=obj", "control.bc", "-o", "control.o"],
        ["clang", "-std=c11", "-Wall", "-Wextra", "-Werror", f"-DARITY={arity}",
         driver, "control.o", "-o", "program"],
    ):
        subprocess.run(command, cwd=directory, check=True, timeout=30)
    binary = directory / "program"
    print(site, version.state.id.value, emitter.target_runtime.active.state.id.value,
          *(sha256(p.read_bytes()).hexdigest() for p in
            (driver, directory / "control.ll", binary)))
    return binary


def observe(binary, args):
    result = subprocess.run([binary, *map(str, args)], capture_output=True,
                            text=True, timeout=30)
    return result.returncode, result.stdout, result.stderr


def reject_chunks(session, emitter, entry):
    version = session.target_runtime.active
    registry = session._bound()._artifacts._artifacts
    key = next(k for k in session.admitted(version) if k[0] == ID(f"{entry.value}/0.0"))
    old = registry[key]
    start, (opcode, yes, no), end = old.chunk
    chunk = start, (opcode, no, yes), end
    digest = artifact_id(old.domain, old.generation, old.produced_by, old.state_id,
                         old.entity, old.version, old.owner, chunk, old.reused_from)
    for token, reason in ((old.artifact_id, "artifact integrity check failed"),
                          (digest, f"unsupported chunk at {key[0].value}")):
        with patch.dict(registry, {key: replace(old, chunk=chunk, artifact_id=token)}):
            try:
                translate(session, version, emitter)
            except (AdmissionRejected, ValueError) as error:
                if reason not in str(error):
                    raise
                print("rejected", key, error)
            else:
                raise AssertionError("accepted corrupt branch")


def operations(expr):
    yield expr[0]
    for child in expr[1:]:
        if isinstance(child, tuple):
            yield from operations(child)


def compare(root, example, emitters, selected, counts):
    entry, = example.program.values
    function = function_of(example.program.values[entry])
    arity = len(function.params)
    state = load(example.program)
    session = prepare(state)
    reference = Runtime(state)
    reject_chunks(session, emitters["clean"], entry)
    binary = build(root, session, emitters["clean"], arity, "clean")
    counts["builds"] += 1
    ops = Counter(operations(function.body))
    ir = (binary.parent / "control.ll").read_text()
    for token, count in (("br i1", ops["if"]), ("icmp slt", ops["lt"]),
                         ("sub i64", ops["sub"]), ("ret i64", ops["if"] + 1)):
        if ir.count(token) != count:
            raise AssertionError((entry, token, count))

    def check(args, fixed=None):
        value = run(reference, entry, *args)
        if type(value) is not int or (fixed is not None and value != fixed):
            raise AssertionError((entry, args, value, fixed))
        actual = observe(binary, args)
        if actual != (0, f"{value}\n", ""):
            raise AssertionError((entry, args, value, actual))
        counts["clean"] += 1
        return actual

    for scenario in example.scenarios:
        for step in scenario:
            check(step.args, step.expect)
    for args in [(), (0,) * (arity + 1)] + [
        (0,) * index + (token,) + (0,) * (arity - index - 1)
        for index in range(arity) for token in ("true", "false", "2x", 2**31, -2**31-1)
    ]:
        if observe(binary, args) != (2, "", ""):
            raise AssertionError((entry, args))
        counts["invalid"] += 1
    witnesses = {}
    for seed in selected:
        print(entry, "SHEAR_SEED=", seed)
        for args in rows(seed, arity):
            expected = check(args)
            if seed == selected[0]:
                witnesses[args] = expected

    for site, emitter in emitters.items():
        if site == "clean" or (site == "reverse" and not ops["sub"]):
            continue
        mutant = build(root, session, emitter, arity, site)
        counts["builds"] += 1
        for args, expected in witnesses.items():
            actual = observe(mutant, args)
            counts["mutant"] += 1
            if actual != expected:
                if actual[0] or actual[2] or actual[1] != f"{int(actual[1])}\n":
                    raise AssertionError(actual)
                print("kill", entry, site, args, expected, actual)
                counts["kills"] += 1
                check(args)
                break
        else:
            raise AssertionError(("survivor", entry, site))


def campaign(examples):
    if case_count(1) > 256:
        raise ValueError("maximum 256 seeds")
    selected = seeds(1)
    if len(selected) > 256:
        raise ValueError("maximum 256 seeds")
    inventory()
    for body in (("lit", True), ("add", ("lit", 0), ("arg", "x")), ("sub",)):
        try:
            subset(Function(("x",), body))
        except ValueError:
            continue
        raise AssertionError(body)
    emitters = dict(clean=prepare_emitter(), unsigned=prepare_emitter(unsigned=True),
                    reverse=prepare_emitter(reverse_sub=True))
    counts = Counter()
    for example in examples:
        with TemporaryDirectory() as directory:
            compare(Path(directory), example, emitters, selected, counts)
    print(counts)


if __name__ == "__main__":
    campaign((*control.EXAMPLES, VARIANT))
