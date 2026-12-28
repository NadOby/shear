"""GH-235 bounded native A3 replay through G1 admission."""
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from shear import EntityID, Runtime
from shear.hosted_bootstrap import AdmissionRejected, HostedSession
from shear.hosted_bootstrap.artifacts import Artifact, ArtifactSet, COMPILER
from shear.hosted_bootstrap.artifacts import TARGET as TARGET_DOMAIN
from shear.hosted_bootstrap.descriptors import _plain
from shear.hosted_bootstrap.seed import MANIFEST_PATH
from shear.lang import Function, links
from shear.runtime import Hold, Version
from tests.live_support import admitted_run, no_host_lowering
from tests.test_hosted_pipeline import TARGET, load, program
from tests.test_lang import make_state

from . import llvm_emitter

STATE = "a6795a4a9de0953a27f01e89d0ec3f74974fa55d7fa758f11c6cca14601cc010"
COMPILER_STATE = "f8af019d219572f3c2115e4524bb03bc81435924c46e77e1b7146add93bc7b6c"
SEED = "c46e7f778e7f0a40dc2deefb5a218054cb895ce61cf40efb83992bbc50fbceab"
HOLE = ("unquote", ("arg", "x"))
TEMPLATE = ("quote", (("unquote",), ("unquote",)))
EXPECTED = (("quote", (7, HOLE)), 2**63, False)
LIMIT = 128
COMPOSE = EntityID("a3_compose")


def fresh():
    total = ("add", ("lit", 2**63 - 1), ("lit", 1))
    quote = ("quote", (("unquote", ("arg", "x")), ("unquote", ("lit", HOLE))))
    body = ("tuple", ("quote", quote), total, ("lt", total, ("lit", 0)))
    session = prepare(make_target(body))
    assert session.target_runtime.active.state.id.value == STATE
    assert session.compiler_source_state.id.value == COMPILER_STATE
    assert sha256(MANIFEST_PATH.read_bytes()).hexdigest() == SEED
    return session


def make_target(body):
    return load(program({TARGET: Function(("x",), body)}))


def prepare(state):
    session = HostedSession(Runtime(state))
    session.prepare(1)
    return session


def node(index):
    return EntityID(f"{TARGET.value}/0.{index}")


def descriptor(value):
    value = _plain(value)
    if isinstance(value, EntityID):
        return value.value
    if isinstance(value, tuple):
        return tuple(map(descriptor, value))
    return value


# Transport tags T (one-byte arity), S (one-byte UTF-8 length),
# I (16 little-endian signed bytes) and B (one byte, 0 or 1).
def stores(offset, data):
    return "\n".join(
        f"  %p{i} = getelementptr i8, ptr %out, i64 {i}\n"
        f"  store i8 {byte}, ptr %p{i}"
        for i, byte in enumerate(data, offset)
    )


def integer_store(offset, value):
    return (stores(offset, b"I") + "\n"
            f"  %p{offset + 1} = getelementptr i8, ptr %out, i64 {offset + 1}\n"
            f"  store i128 {value}, ptr %p{offset + 1}, align 1")


def emitter_specs():
    """Frozen per-node instruction patterns and corresponding LLVM fragments.

    The SHEAR functions select fragments by exact instruction sequence,
    including child IDs, integer guards, quote holes and terminators.
    """
    def edge(op, child):
        return op, node(child).value

    def binary(op, first, second):
        return (edge("EVAL", first), ("INT", op), edge("EVAL", second),
                ("INT", op), (op.upper(),))

    nested = b"T\x02S\x07unquoteT\x02S\x03argS\x01x"
    total_at = 30 + len(nested)
    bool_at = total_at + 17
    size = bool_at + 2
    specs = {
        0: ((edge("EVAL", 1), edge("EVAL", 6), edge("EVAL", 9), ("MKTUPLE", 3)),
            stores(0, b"T\x03")),
        1: ((edge("EVAL", 2), edge("EVAL", 4), ("QUOTE", TEMPLATE, 2)),
            stores(2, b"T\x02S\x05quoteT\x02")),
        2: ((edge("GOTO", 3),), ""),
        3: ((("ARG", "x"),), integer_store(13, "%x")),
        4: ((edge("GOTO", 5),), ""),
        5: ((("LIT", HOLE),), stores(30, nested)),
        6: (binary("add", 7, 8), "  %sum = add i128 %v7, %v8\n"
            + integer_store(total_at, "%sum")),
        9: (binary("lt", 10, 13),
            "  %negative = icmp slt i128 %sum10, %v13\n"
            "  %flag = zext i1 %negative to i8\n" + stores(bool_at, b"B") + "\n"
            f"  %p{bool_at + 1} = getelementptr i8, ptr %out, i64 {bool_at + 1}\n"
            f"  store i8 %flag, ptr %p{bool_at + 1}"),
        10: (binary("add", 11, 12), "  %sum10 = add i128 %v11, %v12"),
    }
    for index, literal in ((7, 2**63 - 1), (8, 1), (11, 2**63 - 1), (12, 1), (13, 0)):
        specs[index] = ((("LIT", literal),), f"  %v{index} = add i128 0, {literal}")
    return specs, size


def emitters():
    specs, size = emitter_specs()
    functions = {}
    for index, (chunk, fragment) in specs.items():
        functions[emitter_id(index)] = Function(("chunk",), (
            "if", ("eq", ("arg", "chunk"), ("lit", (*chunk, ("END",)))),
            ("lit", fragment), ("lit", False),
        ))
    parameters = tuple(f"node{index}" for index in range(14))
    schedule = (0, 1, 2, 3, 4, 5, 7, 8, 6, 11, 12, 10, 13, 9)
    functions[COMPOSE] = Function(parameters, ("tuple",
        ("lit", 'target triple = "x86_64-pc-linux-gnu"'),
        ("lit", "define i32 @a3(ptr %out, i128 %x) {"),
        *(("call", emitter_id(index).value, ("arg", parameters[index]))
          for index in schedule),
        ("lit", f"  ret i32 {size}"), ("lit", "}"),
    ))
    functions[EntityID("a3_compose.links")] = links(
        COMPOSE, **{emitter_id(index).value: emitter_id(index) for index in specs})
    return prepare(make_state(functions))


def emitter_id(index):
    return EntityID(f"a3_emit_{index}")


@dataclass(frozen=True)
class Inventory:
    runtime: Runtime
    version: Version
    current_set: Callable[[], ArtifactSet | None]
    admission: ArtifactSet
    records: tuple[tuple[tuple, Artifact], ...]
    domain: str
    producer: int | None
    generation: int | None
    resolve: Callable[[EntityID, EntityID], tuple]

    def verify(self, stage):
        admission = self.current_set()
        if (self.runtime.active is not self.version or self.version not in self.runtime.versions
                or admission is not self.admission
                or admission.state is not self.version.state or not admission.valid):
            raise AdmissionRejected(f"{stage}: owning runtime or admission set changed")
        if len(admission.artifacts()) != len(self.records):
            raise AdmissionRejected(f"{stage}: admission membership changed")
        state = self.version.state
        for key, artifact in self.records:
            entity, version = key
            observed = admission.get(*key)
            if (observed is not artifact or artifact.domain != self.domain
                    or artifact.state_id != state.id or artifact.owner != state.owner_of(entity)
                    or (artifact.entity, artifact.version) != key
                    or version != state.values[entity].version_id
                    or artifact.produced_by != self.producer
                    or artifact.generation != self.generation or artifact.reused_from is not None
                    or self.resolve(entity, artifact.owner) is not artifact.chunk):
                error = AdmissionRejected(
                    f"{stage}: {entity.value}: expected {artifact.artifact_id}, "
                    f"observed {getattr(observed, 'artifact_id', 'missing')}; restore binding")
                error.binding = dict(stage=stage, node=entity.value,
                                     expected_artifact_id=artifact.artifact_id,
                                     observed_artifact_id=getattr(observed, "artifact_id", None))
                raise error
            artifact.verify()


def inventory(session, compiler=False, *, compiler_generation=1):
    if compiler:
        chain = session._chain
        runtime = chain._runtime
        version = runtime.active
        current = lambda: chain._sets.get(compiler_generation)
        resolve = lambda entity, owner: current().resolver()(version.state, entity, owner)
        generation = compiler_generation
        domain, producer = COMPILER, generation - 1 if generation else None
    else:
        bound = session._bound()
        runtime = session.target_runtime
        version = runtime.active
        current = lambda: session._bound()._sets.get(version)
        resolve = lambda entity, owner: bound._resolver.for_version(version, entity, owner)
        assert bound.runtime is runtime and bound.compiler_generation == 1
        domain, producer, generation = TARGET_DOMAIN, 1, None
    admission = current()
    result = Inventory(runtime, version, current, admission,
                       tuple(sorted(admission.artifacts().items())),
                       domain, producer, generation, resolve)
    result.verify("extract-admitted-instructions")
    return result


@dataclass(frozen=True)
class Module:
    ir: str
    inventories: tuple[Inventory, ...]

    def provenance_id(self):
        digest = sha256(self.ir.encode("ascii"))
        for item in self.inventories:
            digest.update(bytes.fromhex(item.version.state.id.value))
            for _, artifact in item.records:
                digest.update(bytes.fromhex(artifact.artifact_id))
        return digest.hexdigest()


def retain(stack, inventories):
    for item in inventories:
        stack.callback(Hold(item.version).release)


def translate(inventories, emitter):
    target = inventories[0]
    records = {artifact.entity: artifact for _, artifact in target.records}
    if set(records) != {node(index) for index in range(14)}:
        raise ValueError("A3 translation refused: unsupported topology")
    with ExitStack() as stack:
        retain(stack, inventories)
        stack.enter_context(no_host_lowering())
        fragments = emitter.run(COMPOSE, *(
            descriptor(records[node(index)].chunk) for index in range(14)))
    if any(type(fragment) is not str for fragment in fragments):
        raise ValueError("A3 translation refused: unsupported instruction record")
    return Module("\n".join(fragments), inventories)


def wrapping(ir):
    for result, left, right in (("sum", 7, 8), ("sum10", 11, 12)):
        exact = f"  %{result} = add i128 %v{left}, %v{right}"
        assert ir.count(exact) == 1
        ir = ir.replace(exact, "\n".join((
            f"  %{result}_lhs = trunc i128 %v{left} to i64",
            f"  %{result}_rhs = trunc i128 %v{right} to i64",
            f"  %{result}_wrap = add i64 %{result}_lhs, %{result}_rhs",
            f"  %{result} = sext i64 %{result}_wrap to i128",
        )))
    return ir


class TransportError(ValueError):
    """Malformed A3 native result."""


def decode(data):
    cursor = 0

    def take(count):
        nonlocal cursor
        end = cursor + count
        if end > len(data):
            raise TransportError("truncated native result")
        part = data[cursor:end]
        cursor = end
        return part

    def value():
        match take(1):
            case b"T":
                return tuple(value() for _ in range(take(1)[0]))
            case b"S":
                try:
                    return take(take(1)[0]).decode("utf-8")
                except UnicodeDecodeError as error:
                    raise TransportError("invalid native string") from error
            case b"I":
                return int.from_bytes(take(16), "little", signed=True)
            case b"B":
                flag = take(1)[0]
                if flag in (0, 1):
                    return bool(flag)
        raise TransportError("invalid native tag or Boolean")

    if len(data) > LIMIT:
        raise TransportError("oversized native result")
    decoded = value()
    if cursor != len(data):
        raise TransportError("trailing native result bytes")
    return decoded


def exact(value, expected):
    if type(value) is not type(expected):
        return False
    if isinstance(expected, tuple):
        return len(value) == len(expected) and all(
            exact(item, want) for item, want in zip(value, expected, strict=True))
    return value == expected


DRIVER = """
#include <stdio.h>
#include <string.h>
extern int a3(unsigned char *, __int128);
int main(void) {
    unsigned char output[128];
    int size = a3(output, 7);
    if (size < 0 || size > (int)sizeof output) return 1;
    if (fwrite(output, 1, size, stdout) != (size_t)size) return 2;
    memset(output, 0, sizeof output);
    return 0;
}
"""


def tool(root, *command):
    try:
        return subprocess.run(command, cwd=root, check=True, stdout=subprocess.PIPE).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise RuntimeError(f"A3 LLVM tool failure in {command[0]}") from error


def snapshot(inventories):
    return tuple((item.runtime.active, item.runtime.versions, tuple(
        (version, version.holds, dict(version.cells)) for version in item.runtime.versions
    ), dict(item.current_set().artifacts())) for item in inventories)


def attempt(module, entries, paths, substitute=None):
    ir = module.ir
    provenance = module.provenance_id()
    with ExitStack() as stack:
        retain(stack, module.inventories)
        directory = stack.enter_context(TemporaryDirectory(prefix="shear-a3-"))
        root = Path(directory)
        paths.append(root)
        source = root / "a3.ll"
        source.write_text(ir, encoding="ascii")
        (root / "driver.c").write_text(DRIVER, encoding="ascii")
        tool(root, "llvm-as", "a3.ll", "-o", "a3.bc")
        tool(root, "opt", "-passes=verify", "-disable-output", "a3.bc")
        tool(root, "llc", "-O0", "-filetype=obj", "a3.bc", "-o", "a3.o")
        tool(root, "clang", "driver.c", "a3.o", "-o", "a3")
        executable = root / "a3"
        linked_digest = sha256(executable.read_bytes()).digest()
        if substitute:
            substitute()
        for item in module.inventories:
            item.verify("pre-native-binding")
        if (provenance != module.provenance_id() or source.read_bytes() != ir.encode("ascii")
                or linked_digest != sha256(executable.read_bytes()).digest()):
            raise AdmissionRejected("pre-native-binding: built module or provenance changed")
        entries.append(provenance)
        data = tool(root, "./a3")
    result = decode(data)
    for malformed in (data[:-1], data + b"\0", b"?" + data[1:], b"B\x02", b"S\xff"):
        try:
            decode(malformed)
        except TransportError:
            continue
        raise AssertionError("accepted malformed native transport")
    return result


def replay():
    if not __debug__:
        raise RuntimeError("Run the witness with assertions enabled")
    oracle = fresh()
    inventory(oracle)
    inventory(oracle, compiler=True)
    hosted = admitted_run(oracle, TARGET, 7)
    assert exact(hosted, EXPECTED)
    native = fresh()
    emitter = emitters()
    target = inventory(native)
    inventories = (target, inventory(native, compiler=True),
                   inventory(emitter), inventory(emitter, compiler=True))
    module = translate(inventories, emitter)
    entries, paths = [], []
    actual = attempt(module, entries, paths)
    assert exact(actual, hosted) and exact(actual, EXPECTED)
    mutant = attempt(replace(module, ir=wrapping(module.ir)), entries, paths)
    wrapping_rejected = not exact(mutant, hosted)
    assert wrapping_rejected and exact(mutant, (EXPECTED[0], -(2**63), True))

    def observe():
        return (snapshot(inventories), dict(native._bound()._productions),
                dict(emitter._bound()._productions))

    before = observe()
    key, original = target.records[0]
    _, replacement = target.records[1]
    mapping = target.admission._artifacts
    count = len(entries)

    def substitute():
        mapping[key] = replacement

    try:
        try:
            attempt(module, entries, paths, substitute)
        except AdmissionRejected as error:
            refusal = dict(error.binding, native_entries=len(entries) - count)
        else:
            raise AssertionError("substituted binding reached native entry")
    finally:
        mapping[key] = original
    after = observe()
    remaining = tuple(path for path in paths if path.exists())
    assert before == after and not remaining and refusal["native_entries"] == 0
    retry = attempt(module, entries, paths)
    assert exact(retry, hosted)
    ids = tuple(a.artifact_id for _, a in target.records)
    retry_ids = tuple(a.artifact_id for _, a in inventory(native).records)
    assert retry_ids == ids
    try:
        llvm_emitter.translate(native, target.version, None)
    except ValueError as error:
        assert str(error) == "outside the frozen graph subset"
    else:
        raise AssertionError("existing translator unexpectedly accepted A3")
    return dict(hosted=hosted, native=actual, retry=retry, wrapping=mutant,
                wrapping_rejected=wrapping_rejected, target_artifact_ids=ids,
                retry_artifact_ids=retry_ids, refusal=refusal,
                before_refusal=before, after_refusal=after,
                remaining_attempt_resources=remaining,
                provenance=tuple(item.records for item in inventories),
                verified_entries=tuple(entries))


if __name__ == "__main__":
    evidence = replay()
    for field in ("hosted", "native", "wrapping", "refusal", "retry", "verified_entries"):
        print(field, evidence[field])
    for records in evidence["provenance"]:
        print("admission", records[0][1].domain, records[0][1].state_id.value, len(records))
        for _, record in records:
            print(record.entity.value, record.version.value, record.owner.value,
                  record.artifact_id, record.generation, record.produced_by, record.reused_from)
