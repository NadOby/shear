"""GH-238 shared, bounded LLVM replay of two admitted SHEAR topologies."""
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from shear import EntityID
from shear.examples.control import _max_of_two
from shear.hosted_bootstrap import AdmissionRejected
from shear.lang import Function, _definition_of
from tests.live_support import admitted_run

from . import a3

ENTRY = EntityID("max_of_two")
CORPUS_STATE = "12f7b900243ce9d4bbd16aa9436785392a5b13d7e1157ac8289478bf5e94baa1"
COMPARE = EntityID("corpus_emit_signed_lt")
DRIVER = Path(__file__).with_name("corpus_driver.c")
HEADER = (
    'target triple = "x86_64-pc-linux-gnu"\n'
    'define i32 @replay(ptr %out, i128 %x, i128 %y) {\nentry:'
)


def corpus_node(index):
    return EntityID(f"{ENTRY.value}/0.{index}")


def corpus_session(example):
    session = a3.prepare(a3.load(example.program))
    assert session.target_runtime.active.state.id.value == CORPUS_STATE
    assert session.compiler_source_state.id.value == a3.COMPILER_STATE
    return session


def pattern(chunk, output, otherwise=("lit", False)):
    return ("if", ("eq", ("arg", "chunk"), ("lit", (*chunk, ("END",)))),
            output, otherwise)


def guarded_lt(left, right):
    return (("EVAL", left.value), ("INT", "lt"),
            ("EVAL", right.value), ("INT", "lt"), ("LT",))


def corpus_specs():
    condition, left, right, yes, no = map(corpus_node, range(1, 6))
    # Root emission owns the control transfer and result join. Each arm
    # supplies its own admitted destination read before reaching the join.
    dispatch = "  br i1 %negative, label %yes, label %no"
    finish = (
        "done:\n  %maximum = phi i128 [ %yes_value, %yes ], [ %no_value, %no ]\n"
        "  %taken = phi i32 [ 256, %yes ], [ 0, %no ]\n"
        + a3.integer_store(0, "%maximum")
        + "\n  %report = or i32 %taken, 17\n  ret i32 %report\n}"
    )
    return {
        corpus_node(0): ((("EVAL", condition.value), ("BRANCH", yes.value, no.value)),
                         (HEADER, dispatch, finish)),
        left: ((("ARG", "a"),), "  %left = add i128 %x, 0"),
        right: ((("ARG", "b"),), "  %right = add i128 %y, 0"),
        yes: ((("ARG", "b"),), "yes:\n  %yes_value = add i128 %y, 0\n  br label %done"),
        no: ((("ARG", "a"),), "no:\n  %no_value = add i128 %x, 0\n  br label %done"),
    }


def emitter_session():
    specs, size = a3.emitter_specs()
    root_pattern, root_fragment = specs[0]
    _, comparison = specs[9]
    boolean_store = comparison.split("\n", 1)[1]
    specs[0] = (root_pattern, (HEADER, root_fragment, f"  ret i32 {size}\n}}"))
    functions = {
        a3.emitter_id(index): Function(("chunk",), pattern(chunk, ("lit", fragment)))
        for index, (chunk, fragment) in specs.items() if index != 9
    }
    functions.update({
        corpus_emitter(node): Function(("chunk",), pattern(chunk, ("lit", fragment)))
        for node, (chunk, fragment) in corpus_specs().items()
    })
    # Both admitted instruction sequences share a single SHEAR decision
    # for the signed predicate. The validated node order selects bindings.
    bindings = (
        "if", ("eq", ("arg", "chunk"), ("lit", (
            *guarded_lt(a3.node(10), a3.node(13)), ("END",)
        ))),
        ("lit", ("%sum10", "%v13", boolean_store)),
        pattern(guarded_lt(corpus_node(2), corpus_node(3)),
                ("lit", ("%left", "%right", ""))),
    )
    functions[COMPARE] = Function(("chunk",), (
        "tuple", ("lit", "icmp slt i128"), bindings,
    ))
    return a3.prepare(a3.make_state(functions))


def corpus_emitter(node):
    return EntityID(f"corpus_emit_{node.value.rsplit('.', 1)[1]}")


@dataclass(frozen=True)
class Fragment:
    ir: str
    source: str
    emitter: str
    dependencies: tuple[str, ...]


@dataclass(frozen=True)
class Translation:
    module: a3.Module
    fragments: tuple[Fragment, ...]
    comparison: dict
    arity: int
    depth: int

    def provenance(self):
        digest = sha256(bytes.fromhex(self.module.provenance_id()))
        for fragment in self.fragments:
            digest.update(bytes.fromhex(fragment.source))
            digest.update(bytes.fromhex(fragment.emitter))
            digest.update(sha256(fragment.ir.encode("ascii")).digest())
            digest.update(len(fragment.dependencies).to_bytes(4, "big"))
            for identity in fragment.dependencies:
                digest.update(bytes.fromhex(identity))
        digest.update(bytes([self.arity, self.depth]))
        return digest.hexdigest()


def inventories(target, emitter):
    return (
        a3.inventory(target), a3.inventory(target, compiler=True),
        a3.inventory(emitter), a3.inventory(emitter, compiler=True),
        a3.inventory(target, compiler=True, compiler_generation=0),
        a3.inventory(emitter, compiler=True, compiler_generation=0),
    )


def evaluation_depth(sources, root):
    visited = set()

    def walk(node, parents):
        if node in parents or node not in sources:
            raise ValueError(f"extract-admitted-instructions: invalid successor {node.value}")
        visited.add(node)
        children = [
            EntityID(child) for opcode, *operands in a3.descriptor(sources[node].chunk)
            if opcode in {"EVAL", "GOTO", "BRANCH"} for child in operands
        ]
        return 1 + max((walk(child, parents | {node}) for child in children), default=0)

    depth = walk(root, set())
    if visited != sources.keys() or depth > 5:
        raise ValueError(f"extract-admitted-instructions: unsupported graph depth {depth}")
    return depth


def translate(records, emitter, *, corpus):
    target, _, emitted, *_ = records
    sources = {artifact.entity: artifact for _, artifact in target.records}
    expected = {corpus_node(i) for i in range(6)} if corpus else {a3.node(i) for i in range(14)}
    if sources.keys() != expected:
        raise ValueError("extract-admitted-instructions: unsupported topology")

    depth = evaluation_depth(sources, corpus_node(0) if corpus else a3.node(0))
    comparison = {}

    def emit(source_node, emitter_entry):
        source = sources[source_node]
        definition = _definition_of(emitted.version.state.values[emitter_entry])
        # Every function root is the admitted node selected by the entry.
        emitter_node = definition.body
        version = emitted.version.state.values[emitter_node].version_id
        artifact = emitted.admission.get(emitter_node, version)
        opened = []
        output = admitted_run(emitter, emitter_entry, a3.descriptor(source.chunk), records=opened)
        if output is False:
            raise ValueError(f"emit: unsupported instruction record at {source_node.value}")
        if not any(version is emitted.version and node == emitter_node
                   and chunk is artifact.chunk and opened_artifact is artifact
                   for version, node, chunk, opened_artifact in opened):
            raise AdmissionRejected(f"emit: missing execution binding for {emitter_node.value}")

        dependencies = []
        for opened_version, node, chunk, dependency in opened:
            if (opened_version is not emitted.version or dependency is None
                    or dependency.chunk is not chunk or
                    emitted.admission.get(node, dependency.version) is not dependency):
                raise AdmissionRejected(f"emit: invalid dependency at {node.value}")
            dependencies.append(dependency.artifact_id)

        def fragment(ir):
            return Fragment(ir, source.artifact_id, artifact.artifact_id, tuple(dependencies))

        if emitter_entry == COMPARE:
            operator, bindings = output
            if bindings is False:
                raise ValueError(f"emit: unsupported signed comparison at {source_node.value}")
            left, right, suffix = bindings
            comparison.update(source_node=source_node.value,
                              source_artifact_id=source.artifact_id, completed=True,
                              emitter=(emitter_node.value, version.value),
                              emitter_artifact_id=artifact.artifact_id)
            return (fragment(f"  %negative = {operator} {left}, {right}\n{suffix}"),)
        if isinstance(output, tuple):
            return tuple(map(fragment, output))
        return (fragment(output),)

    with ExitStack() as stack:
        a3.retain(stack, records)
        for inventory in records:
            inventory.verify("pre-emitter-binding")
        if corpus:
            header, dispatch, finish = emit(corpus_node(0), corpus_emitter(corpus_node(0)))
            left, right, yes, no = (
                emit(corpus_node(i), corpus_emitter(corpus_node(i)))[0] for i in (2, 3, 4, 5)
            )
            compare, = emit(corpus_node(1), COMPARE)
            fragments = (header, left, right, compare, dispatch, yes, no, finish)
        else:
            header, start, finish = emit(a3.node(0), a3.emitter_id(0))
            schedule = (1, 2, 3, 4, 5, 7, 8, 6, 11, 12, 10, 13)
            body = tuple(emit(a3.node(i), a3.emitter_id(i))[0] for i in schedule)
            compare, = emit(a3.node(9), COMPARE)
            fragments = (header, start, *body, compare, finish)
    module = a3.Module("\n".join(fragment.ir for fragment in fragments), records)
    return Translation(module, fragments, comparison, 2 if corpus else 1, depth)


class CapacityRefusal(a3.TransportError):
    def __init__(self, required, available):
        super().__init__(f"result-capacity: need {required} bytes, available {available}")
        self.required = required
        self.available = available


def run_tool(root, *command, capture=False):
    try:
        return subprocess.run(command, cwd=root, check=True,
                              stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              timeout=30).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"native-build: {command[0]} failed: {error}") from error


def file_id(path):
    return sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class Executable:
    translation: Translation
    root: Path
    provenance: str
    files: tuple[tuple[str, str], ...]
    stack_limit: int

    @property
    def identity(self):
        return dict(self.files)["replay"]

    def verify(self, stage):
        for inventory in self.translation.module.inventories:
            inventory.verify(stage)
        if self.translation.provenance() != self.provenance or any(
            file_id(self.root / name) != digest for name, digest in self.files
        ):
            raise AdmissionRejected(f"{stage}: changed module provenance or build artifact")

    def invoke(self, args, capacity, entries, paths):
        if (len(args) != self.translation.arity or
                any(type(arg) is not int or not -(2**63) <= arg < 2**63 for arg in args) or
                (self.translation.arity == 1 and args != (7,))):
            raise ValueError(f"native-input: unsupported arguments {args!r}")
        if type(capacity) is not int or not 0 <= capacity <= a3.LIMIT:
            raise ValueError(f"result-capacity: unsupported capacity {capacity!r}")
        with ExitStack() as stack:
            a3.retain(stack, self.translation.module.inventories)
            self.verify("pre-native-binding")
            directory = stack.enter_context(TemporaryDirectory(prefix="shear-corpus-invoke-"))
            paths.append(Path(directory))
            command = (
                str(self.root / "replay"), str(capacity), *map(str, args),
            )
            try:
                process = subprocess.Popen(command, cwd=directory, stdout=subprocess.PIPE)
            except OSError as error:
                raise RuntimeError(f"native-entry: {args!r}: {error}") from error
            with process:
                entries.append((self.identity, args))
                try:
                    output, _ = process.communicate(timeout=10)
                except subprocess.TimeoutExpired as error:
                    process.kill()
                    process.communicate()
                    raise RuntimeError(f"native-entry: timed out for {args!r}") from error
            status = process.returncode
        # The receiver owns stdout bytes and reads them after the producer
        # has exited and its per-invocation directory and holds are gone.
        if status == 12:
            required, available, guard = output.decode("ascii").split()
            required, available = int(required), int(available)
            if guard != "guards-intact" or not available == capacity < required <= a3.LIMIT:
                raise a3.TransportError("invalid result-capacity witness")
            raise CapacityRefusal(required, available)
        if status in (10, 11, 13):
            cause = {10: "argument parse", 11: "storage guard/size", 13: "stdout"}[status]
            raise a3.TransportError(f"native-transport: {args!r}: {cause}")
        if status:
            raise RuntimeError(f"native-entry: {args!r}: exit {status}")
        if output[:1] not in (b"\x00", b"\x01") or len(output) > capacity + 1:
            raise a3.TransportError("invalid native result envelope")
        return a3.decode(output[1:]), bool(output[0])


@contextmanager
def build(translation):
    module = translation.module
    with TemporaryDirectory(prefix="shear-corpus-build-") as directory, ExitStack() as holds:
        a3.retain(holds, module.inventories)
        root = Path(directory)
        provenance = translation.provenance()
        (root / "source.ll").write_text(module.ir, encoding="ascii")
        (root / "driver.c").write_bytes(DRIVER.read_bytes())
        files = {name: file_id(root / name) for name in ("source.ll", "driver.c")}

        def verify(stage):
            for inventory in module.inventories:
                inventory.verify(stage)
            if translation.provenance() != provenance or any(
                file_id(root / name) != digest for name, digest in files.items()
            ):
                raise AdmissionRejected(f"{stage}: changed module provenance or build input")

        def stage(name, command, *outputs):
            verify(name)
            run_tool(root, *command)
            verify(name)
            files.update((output, file_id(root / output)) for output in outputs)

        stage("assemble", ("llvm-as", "source.ll", "-o", "source.bc"), "source.bc")
        stage("verify", ("opt", "-passes=verify", "-disable-output", "source.bc"))
        stage("object", ("llc", "-O0", "-filetype=obj", "-stack-size-section",
                         "source.bc", "-o", "source.o"),
              "source.o")
        stage("driver", ("clang", "-O0", "-fstack-usage", "-c", "driver.c", "-o", "driver.o"),
              "driver.o", "driver.su")
        stage("link", ("clang", "driver.o", "source.o", "-o", "replay"), "replay")
        stack_limit = check_stack(root)
        executable = Executable(translation, root, provenance, tuple(files.items()), stack_limit)
        executable.verify("post-link-binding")
        holds.close()
        yield executable


def check_stack(root):
    # Report stack use for the exact kernel object consumed by the linker.
    report = run_tool(root, "llvm-readobj", "--stack-sizes", "source.o", capture=True)
    records = re.findall(rb"Functions: \[replay\]\s+Size: (0x[0-9a-fA-F]+)", report)
    if len(records) != 1:
        raise RuntimeError("native-stack: missing unique replay stack record")
    kernel_bytes = int(records[0], 16)
    driver_records = [line.split("\t") for line in (root / "driver.su").read_text().splitlines()]
    if any(fields[2] != "static" for fields in driver_records):
        raise RuntimeError("native-stack: dynamic driver frame")
    # Include the 128-byte x86-64 red zone and return addresses. This
    # accounts for experiment frames. libc and startup remain host services.
    bound = kernel_bytes + sum(int(fields[1]) for fields in driver_records) + 128 + 32
    if bound > 1024:
        raise RuntimeError(f"native-stack: {bound} exceeds 1024-byte experiment bound")
    return bound


def admission_ids(inventory, *, emitter=False):
    return {
        (entity.value, version.value) if emitter else entity.value: artifact.artifact_id
        for (entity, version), artifact in inventory.current_set().artifacts().items()
    }


def snapshot(target, emitter, records):
    sessions = {"target": target, "emitter": emitter}
    roles = {"target": (records[0], records[1], records[4]),
             "emitter": (records[2], records[3], records[5])}
    for inventory in records:
        inventory.verify("snapshot")
    return {
        "sessions": sessions,
        "loaded_versions": {role: tuple(item.runtime.versions for item in pair)
                            for role, pair in roles.items()},
        "active_versions": {role: tuple(item.runtime.active for item in pair)
                            for role, pair in roles.items()},
        "holds": {role: tuple(tuple((v, v.holds) for v in item.runtime.versions)
                              for item in pair) for role, pair in roles.items()},
        "cells": {role: tuple(tuple((v, dict(v.cells)) for v in item.runtime.versions)
                              for item in pair) for role, pair in roles.items()},
        "production": {role: (dict(session._bound()._productions),
                              tuple(event for event in session.trace() if event.kind == "produce"))
                       for role, session in sessions.items()},
        "artifact_ids": {role: admission_ids(pair[0], emitter=role == "emitter")
                         for role, pair in roles.items()},
        "admission_validity": {role: all(item.current_set().valid for item in pair)
                               for role, pair in roles.items()},
    }


def mismatch(actual, expected, position="$"):
    if type(actual) is type(expected) is tuple and len(actual) == len(expected):
        for index, (item, wanted) in enumerate(zip(actual, expected, strict=True)):
            difference = mismatch(item, wanted, f"{position}[{index}]")
            if difference is not None:
                return difference
        return None
    return None if a3.exact(actual, expected) else position


def mutant(translation, args, expected):
    fragments = tuple(replace(part, ir=part.ir.replace("icmp slt i128", "icmp sgt i128"))
                      for part in translation.fragments)
    assert sum(before != after for before, after in zip(translation.fragments, fragments)) == 1
    module = replace(translation.module, ir="\n".join(part.ir for part in fragments))
    with build(replace(translation, module=module, fragments=fragments)) as executable:
        result, _ = executable.invoke(args, a3.LIMIT, [], [])
        position = mismatch(result, expected)
        if position is None:
            raise AssertionError(f"mutant survived for input {args!r}")
        return dict(value=result, input=args, position=position, verified=True)


def remaining(paths):
    return tuple(path for path in paths if path.exists())


def recover(executable, target, emitter, args, *, substitute):
    records = executable.translation.module.inventories
    observe = lambda: snapshot(target, emitter, records)
    before = observe()
    entries, paths = [], []
    if substitute:
        item = records[0]
        bindings = item.admission._artifacts
        key = next(key for key, artifact in item.records if artifact.entity == corpus_node(4))
        original = bindings[key]
        replacement = next(artifact for _, artifact in item.records
                           if artifact.entity == corpus_node(5))
        try:
            bindings[key] = replacement
            try:
                executable.invoke(args, a3.LIMIT, entries, paths)
            except AdmissionRejected as error:
                refusal = dict(error.binding, substitute_node=replacement.entity.value,
                               native_entries=len(entries))
            else:
                raise AssertionError("substitution reached native entry")
        finally:
            bindings[key] = original
    else:
        try:
            executable.invoke(args, 16, entries, paths)
        except CapacityRefusal as error:
            refusal = dict(stage="result-capacity", required=error.required,
                           available=error.available, guards_intact=True, accepted_result=None)
        else:
            raise AssertionError("undersized output accepted")

    after = observe()
    remaining_attempt_resources = remaining(paths)
    entries, paths = [], []
    retry, _ = executable.invoke(args, a3.LIMIT, entries, paths)
    (retry_executable, retry_input), = entries
    after_retry = observe()
    return dict(refusal, before=before, after=after, after_retry=after_retry, input=args,
                retry_input=retry_input, retry=retry, retry_executable=retry_executable,
                retry_sessions=after_retry["sessions"],
                remaining_attempt_resources=remaining_attempt_resources,
                remaining_retry_resources=remaining(paths))


def prepare_translation(target, *, corpus):
    emitter = emitter_session()
    records = inventories(target, emitter)
    translation = translate(records, emitter, corpus=corpus)
    return emitter, translation


def replay():
    if not __debug__:
        raise RuntimeError("Run the witness with assertions enabled")
    example = _max_of_two()
    steps, = example.scenarios
    args = tuple(step.args for step in steps)
    expected = (a3.EXPECTED, *(step.expect for step in steps))
    control_input = (7,)
    oracle = corpus_session(example)
    hosted = (admitted_run(a3.fresh(), a3.TARGET, *control_input),
              *(admitted_run(oracle, step.entry, *step.args) for step in steps))

    control = a3.fresh()
    target = corpus_session(example)
    control_emitter, a3_translation = prepare_translation(control, corpus=False)
    emitter, corpus_translation = prepare_translation(target, corpus=True)
    corpus_snapshot = snapshot(target, emitter, corpus_translation.module.inventories)
    with build(a3_translation) as executable:
        native_a3, _ = executable.invoke(control_input, a3.LIMIT, [], [])
        a3_stack = executable.stack_limit
    with build(corpus_translation) as executable:
        entries, paths = [], []
        native, branches = zip(*(executable.invoke(case, a3.LIMIT, entries, paths)
                                 for case in args), strict=True)
        assert not remaining(paths)
        corpus_stack = executable.stack_limit
        capacity = recover(executable, target, emitter, args[0], substitute=False)
        binding = recover(executable, target, emitter, args[0], substitute=True)
    assert not executable.root.exists()
    assert snapshot(target, emitter, corpus_translation.module.inventories) == corpus_snapshot
    actual = (native_a3, *native)
    assert a3.exact(actual, expected) and a3.exact(actual, hosted)

    sessions = (control, control_emitter, target, emitter)
    translations = (a3_translation, corpus_translation)
    return dict(
        hosted=hosted, native=actual, inputs=(control_input, *args), corpus_branches=branches,
        corpus_executables=tuple(identity for identity, _ in entries),
        target_admissions=tuple(admission_ids(t.module.inventories[0]) for t in translations),
        emitter_admissions=tuple(admission_ids(t.module.inventories[2], emitter=True)
                                 for t in translations),
        comparison_executions=tuple(t.comparison for t in translations),
        mutants=(mutant(a3_translation, control_input, hosted[0]),
                 mutant(corpus_translation, args[0], hosted[1])),
        capacity_refusal=capacity, binding_refusal=binding, corpus_snapshot=corpus_snapshot,
        traces=tuple(session.trace() for session in sessions),
        inventories=tuple(t.module.inventories for t in translations),
        fragments=tuple(t.fragments for t in translations),
        stack_bytes=(a3_stack, corpus_stack),
        evaluation_depths=tuple(t.depth for t in translations),
    )


if __name__ == "__main__":
    evidence = replay()
    for field in ("inputs", "hosted", "native", "corpus_branches", "comparison_executions",
                  "mutants", "stack_bytes", "evaluation_depths"):
        print(field, evidence[field])
    for name in ("capacity_refusal", "binding_refusal"):
        print(name, {key: value for key, value in evidence[name].items()
                     if key not in {"before", "after", "after_retry", "retry_sessions"}})
    for inventories, fragments in zip(evidence["inventories"], evidence["fragments"], strict=True):
        for inventory in inventories:
            for _, artifact in inventory.records:
                print("admission", artifact.domain, artifact.state_id.value,
                      artifact.owner.value, artifact.entity.value, artifact.version.value,
                      artifact.produced_by, artifact.generation, artifact.reused_from,
                      artifact.artifact_id)
        for fragment in fragments:
            print("emission", fragment.source, fragment.emitter,
                  sha256(fragment.ir.encode("ascii")).hexdigest(), *fragment.dependencies)
    for trace in evidence["traces"]:
        for event in trace:
            if event.kind in {"host-lower", "produce", "admit", "execute"}:
                print("trace", event.as_json())
