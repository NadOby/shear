"""Observe retained LLVM admissions in the ordinary G2 traversal."""
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass, replace
import gc
import multiprocessing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from weakref import ref

from shear import EntityID, machine
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import Artifact, ArtifactSet
from shear.hosted_bootstrap.descriptors import describe
from shear.hosted_bootstrap.trace import ADMIT, HOST_ADMISSION, PRODUCE, SHEAR_COMPILER
from shear.lang import _definition_of
from tests.live_support import no_host_lowering
from tests.test_hosted_pipeline import body_node

from . import a3, compiler_entry as entry
from .compiler_entry_llvm import UnsupportedShape, translate


LITERAL_RECOVERY = "restore the checked LLVM producer, then retry"


class RebuildBoundary(Exception):
    """The real traversal reached the next descriptor outside this witness."""


@dataclass(frozen=True)
class Evidence:
    descriptor: tuple
    oracle: tuple
    first: Artifact
    retry: Artifact
    mutant: tuple
    stale: str
    next_descriptor: tuple
    counts: tuple
    openings: tuple


@dataclass(frozen=True)
class EqualityEvidence:
    descriptor: tuple
    oracle: tuple
    admitted: tuple
    restored: tuple
    mutant: tuple
    stale: str
    stale_identity: tuple
    next_descriptor: tuple
    next_chunk: tuple
    next_openings: tuple
    refusal: str
    counts: tuple
    openings: tuple
    ordered: tuple
    reuse_descriptor: tuple
    reuse_chunk: tuple


@dataclass(frozen=True)
class ArgumentEvidence(EqualityEvidence):
    reuse_openings: tuple
    next_ordinal: int
    next_operands: tuple


@dataclass(frozen=True)
class LiteralEvidence(ArgumentEvidence):
    operands: tuple
    mutant_retry: tuple


def hosted_compile(chain, compiler, descriptor):
    records = []
    run = machine.run

    def observe(runtime, owner, *args, resolver, **kwargs):
        assert runtime is compiler.runtime and owner == EntityID("compile_node")

        def resolve(state, entity, owner):
            assert state is compiler.version.state
            chunk = resolver(state, entity, owner)
            artifact = compiler.admission.get(entity, state.values[entity].version_id)
            assert chunk is artifact.chunk is compiler.admission.chunks()[entity, artifact.version]
            assert artifact.owner == owner
            records.append(entry.binding_record(artifact))
            return chunk

        return run(runtime, owner, *args, resolver=resolve, **kwargs)

    with patch.object(machine, "run", observe):
        chunk = chain.compile(descriptor, 1)
    return chunk, tuple(records)


def descriptor_identity(descriptor):
    return (*(item.value for item in descriptor.value[1]), descriptor.kind)


def verify_binding(compiler):
    try:
        compiler.verify("pre-native-binding")
    except AdmissionRejected as error:
        binding = getattr(error, "binding", None)
        if binding is None:
            raise
        entity = EntityID(binding["node"])
        version = compiler.version.state.values[entity].version_id
        owner = compiler.version.state.owner_of(entity)
        raise entry.StaleBinding(
            f"pre-native-binding: {entity.value}, owner {owner.value}, version {version.value}: "
            f"expected {binding['expected_artifact_id']}, observed {binding['observed_artifact_id']}; "
            "restore artifact and chunk binding, then retry"
        ) from error


def replay(*, report=False, equality=False, argument=False, literal=False):
    if not __debug__:
        raise RuntimeError("Run acceptance with assertions enabled")
    session, control = a3.fresh(), a3.fresh()
    chain, hosted = session._chain, control._chain
    compiler, oracle_compiler = (a3.inventory(item, compiler=True) for item in (session, control))
    seed, oracle_seed = (a3.inventory(item, compiler=True, compiler_generation=0)
                         for item in (session, control))
    target = a3.inventory(session)
    inventories = target, compiler, seed
    assert chain.manifest == hosted.manifest and chain.state.id == hosted.state.id
    for native, oracle in ((compiler, oracle_compiler), (seed, oracle_seed)):
        assert native.runtime is not oracle.runtime and native.version is not oracle.version
        assert native.admission is not oracle.admission
        assert tuple(a.artifact_id for _, a in native.records) == tuple(
            a.artifact_id for _, a in oracle.records)

    traversal = tuple(describe(chain.state, node.entity, node.owner)
                      for node in chain.manifest.code_nodes)
    first = traversal[0]
    argument = argument or literal
    focus_index = 3 if literal else 2 if argument else int(equality)
    focus = traversal[focus_index]
    required = traversal[:focus_index + 1]
    if literal:
        # Keep the compiler path and binding fixed while varying its literal input.
        reuse = replace(focus, value=(("lit", 1), focus.value[1]))
    else:
        reuse = next(item for item in traversal
                     if item.kind == focus.kind and item.value[0] != focus.value[0]
                     and (argument or not equality or item.value[1][1] == EntityID("lower_op/0.62")))
    counts = Counter(item.kind for item in traversal)
    for name, params in (("compile_node", ("d",)), ("lower_op", ("e", "mode")),
                         ("upper", ("op",))):
        owner = EntityID(name)
        definition = _definition_of(chain.state.values[owner])
        if (definition is None or definition.params != params
                or body_node(chain.state, owner) != EntityID(f"{name}/0.0")):
            raise AdmissionRejected(f"unsupported native entry or frame bindings for {name}")

    records = {artifact.entity: artifact for _, artifact in compiler.records}
    supplies = []

    def read(name):
        entity = EntityID(name)
        expected = records[entity]
        chunk = compiler.resolve(entity, expected.owner)
        assert compiler.admission.get(entity, expected.version) is expected
        assert chunk is expected.chunk
        supplies.append(entry.binding_record(expected))
        return chunk

    def snapshot():
        return (a3.snapshot(inventories), entry.binding_snapshot(inventories),
                tuple((id(item), item.valid) for item in chain._sets.values()),
                tuple(chain._sets), tuple(chain._reports),
                dict(session._bound()._productions), session._bound().compiler_generation)

    children = set(multiprocessing.active_children())
    transports, decoded, launches = [], [], []
    open_transport, decode = entry.TemporaryFile, entry.decode

    def transport():
        stream = open_transport()
        transports.append(stream)
        return stream

    def decode_after_exit(payload):
        assert transports[-1].closed and set(multiprocessing.active_children()) == children
        chunk = decode(payload)
        decoded.append(chunk)
        return chunk

    def launch(function, identity, requested):
        verify_binding(compiler)
        seed.verify("pre-native-seed")
        with ExitStack() as stack:
            a3.retain(stack, (compiler,))
            launches.append(identity)
            invocation = entry.subprocess_invocation(function, requested, compiler)
        assert invocation.chunk is decoded[-1]
        return invocation

    def compare(requested, invocation, expected, ordered, translated):
        kind = requested.kind
        change = entry.differences(expected, invocation.chunk)
        if change:
            target = None
            if kind in ("arg", "lit"):
                _, entity, version, owner, _ = descriptor_identity(requested)
                target = f"{entity}, owner {owner}, version {version}, kind {kind}"
            recovery = LITERAL_RECOVERY if kind == "lit" else None
            raise entry.SemanticMismatch(change, descriptor=target, recovery=recovery)
        children = () if kind in ("arg", "lit") else requested.value[0][1:]
        assert invocation.events == (
            ("compile_node", None, 0), ("lower_op", kind, 1),
            ("op", kind, 0), ("upper", kind, 0),
            *(("child", child.value, 1) for child in children),
        )
        native_reads, helper_openings = split(ordered)
        assert translated == native_reads and invocation.bindings == helper_openings
        native, helpers = iter(translated), iter(invocation.bindings)
        positions = [index for index, record in enumerate(ordered) if record[2] == "child"]
        if kind == "eq":
            path = ("child/0.0", "child/0.1", "child/0.2", "child/0.3", "child/0.6")
            assert tuple(record[0] for record in invocation.bindings) == path * 2
            for index in (0, len(path)):
                assert positions[index:index + len(path)] == list(
                    range(positions[index], positions[index] + len(path)))
        assert tuple(next(helpers if record[2] == "child" else native)
                     for record in ordered) == ordered

    def assert_clean(before):
        assert snapshot() == before
        assert set(multiprocessing.active_children()) == children
        assert all(stream.closed for stream in transports)
        try:
            chain.artifacts(2)
        except AdmissionRejected:
            pass
        else:
            raise AssertionError("an incomplete G2 was published")

    def split(openings):
        translation = tuple(record for record in openings if record[2] != "child")
        helpers = tuple(record for record in openings if record[2] == "child")
        return translation, helpers

    def forbidden(*args, **kwargs):
        raise AssertionError("activation during compiler rebuild witness")

    before = snapshot()
    with (TemporaryDirectory(prefix="shear-compiler-rebuild-") as directory, no_host_lowering(),
          patch.object(entry, "TemporaryFile", transport),
          patch.object(entry, "decode", decode_after_exit),
          patch.object(target.runtime, "activate", forbidden),
          patch.object(compiler.runtime, "activate", forbidden)):
        root = Path(directory)
        def translation(requested, *, swap=False):
            supplies.clear()
            with ExitStack() as stack:
                a3.retain(stack, (compiler,))
                ir = translate(read, kind=requested.kind, swap=swap,
                               equality=equality or argument, argument=argument, literal_operand=literal)
            return ir, tuple(supplies)

        native, oracles = {}, {}

        def prepare(requested):
            if requested.kind not in native:
                ir, reads = translation(requested)
                function, identity = entry.build(root / requested.kind, ir)
                native[requested.kind] = function, identity, reads
            producer, identity, reads = native[requested.kind]
            key = descriptor_identity(requested)
            if key not in oracles:
                oracles[key] = hosted_compile(hosted, oracle_compiler, requested)
            chunk, ordered = oracles[key]
            assert split(ordered)[0] == reads
            return producer, identity, chunk, ordered, reads

        for requested in required:
            prepare(requested)
        intact, intact_id, oracle, openings, translated = prepare(focus)
        mutant_ir, mutant_reads = translation(focus, swap=True)
        assert mutant_reads == translated
        mutant, mutant_id = entry.build(root / "mutant", mutant_ir)
        assert intact_id != mutant_id
        reuse_chunk, reuse_openings = hosted_compile(hosted, oracle_compiler, reuse)
        assert_clean(before)
        compare(reuse, launch(intact, intact_id, reuse), reuse_chunk, reuse_openings, translated)
        assert_clean(before)
        stale_node, replacement_node = (
            ("lower_op/0.23", "lower_op/0.22") if literal else
            ("lower_op/0.36", "lower_op/0.35") if argument else
            ("lower_op/0.58", "lower_op/0.51") if equality else
            ("lower_op/0.75", "lower_op/0.68")
        )
        expected, replacement = (records[EntityID(node)] for node in
                                 (stale_node, replacement_node))
        assert entry.binding_record(expected) in translated
        key = expected.entity, expected.version
        next_descriptors, invocations, admitted, staging_refs = [], [], [], []
        artifact_factory, admit = chain._artifact, ArtifactSet.admit

        def build_attempt(function, identity, outcome):
            current = snapshot()
            seen = len(session._trace.snapshot())
            start = len(launches), len(transports), len(decoded), len(admitted)
            artifact_calls = []
            attempt_staging = None

            def compile_entry(requested, generation):
                assert generation == session._bound().compiler_generation == 1
                index = len(admitted) - start[3]
                assert requested == traversal[index]
                try:
                    if not argument and index == len(required):
                        translation(requested)
                        raise AssertionError("next descriptor unexpectedly has native coverage")
                    producer, executable, chunk, ordered, reads = prepare(requested)
                except UnsupportedShape as error:
                    assert index >= len(required)
                    next_descriptors.append((index, requested, str(error)))
                    raise RebuildBoundary from error
                if requested == focus:
                    producer, executable = function, identity
                    if outcome is entry.StaleBinding:
                        with (patch.dict(compiler.admission._artifacts, {key: replacement}),
                              patch.dict(compiler.admission._chunks, {key: replacement.chunk})):
                            injected = snapshot()
                            try:
                                launch(producer, executable, requested)
                            finally:
                                assert_clean(injected)
                        raise AssertionError("stale supplier unexpectedly accepted")
                invocation = launch(producer, executable, requested)
                invocations.append(invocation)
                compare(requested, invocation, chunk, ordered, reads)
                return invocation.chunk

            def construct(*args):
                assert args[3] is invocations[-1].chunk
                artifact_calls.append(args)
                return artifact_factory(*args)

            def observe_admit(staging, artifact):
                nonlocal attempt_staging
                chunk = invocations[-1].chunk
                assert artifact.chunk is chunk and artifact.generation == 2
                assert artifact.produced_by == 1 and artifact.domain == compiler.domain
                assert artifact.state_id == chain.state.id
                requested = traversal[len(admitted) - start[3]]
                assert (artifact.entity, artifact.version, artifact.owner) == requested.value[1][1:]
                admit(staging, artifact)
                key = artifact.entity, artifact.version
                assert staging.get(*key) is artifact and staging.chunks()[key] is chunk
                if attempt_staging is None:
                    assert all(previous() is not staging for previous in staging_refs)
                    attempt_staging = ref(staging)
                    staging_refs.append(attempt_staging)
                assert attempt_staging() is staging
                admitted.append(artifact)

            with (patch.object(chain, "compile", compile_entry),
                  patch.object(chain, "_artifact", construct),
                  patch.object(ArtifactSet, "admit", observe_admit)):
                try:
                    chain.rebuild_through(2)
                except outcome as error:
                    if argument and outcome is entry.SemanticMismatch:
                        assert focus.value[1][1].value in str(error)
                        expected_mutant = (("LIT", 1),) if literal else (("ARG", "arg"),)
                        assert decoded[-1] == (*expected_mutant, ("END",))
                        if literal:
                            assert str(error).endswith(LITERAL_RECOVERY)
                            if report:
                                print("literal differential refusal", error)
                    result = (str(error) if outcome is entry.StaleBinding else
                              getattr(error, "differences", None))
                else:
                    raise AssertionError(f"rebuild did not reach {outcome.__name__}")
            assert_clean(current)
            accepted = next_descriptors[-1][0] if outcome is RebuildBoundary else focus_index
            launched = accepted + int(outcome is entry.SemanticMismatch)
            end = len(launches), len(transports), len(decoded), len(admitted)
            assert tuple(b - a for a, b in zip(start, end, strict=True)) == (
                launched, launched, launched, accepted)
            assert len(artifact_calls) == accepted
            events = session._trace.snapshot()[seen:]
            expected_events = ((PRODUCE, SHEAR_COMPILER), (ADMIT, HOST_ADMISSION)) * accepted
            assert tuple((event.kind, event.route) for event in events) == expected_events
            for index, event in enumerate(events):
                artifact = admitted[start[3] + index // 2]
                assert (event.entity, event.version, event.artifact_id,
                        event.generation, event.compiler_generation) == (
                    artifact.entity, artifact.version, artifact.artifact_id, 2, 1)
            # A chained refusal can leave traceback cycles until collection.
            gc.collect()
            assert all(staging() is None for staging in staging_refs)
            return result, events

        _, first_events = build_attempt(intact, intact_id, RebuildBoundary)
        first_admissions = tuple(admitted)
        first_invocations = tuple(invocations)
        prefix_size = len(first_admissions)
        assert prefix_size >= len(required)
        changes, _ = build_attempt(mutant, mutant_id, entry.SemanticMismatch)
        attempts = 2
        mutant_retry = ()
        if literal:
            _, mutant_retry_events = build_attempt(intact, intact_id, RebuildBoundary)
            mutant_retry = tuple(admitted[-prefix_size:])
            assert first_events == mutant_retry_events
            assert first_invocations == tuple(invocations[-prefix_size:])
            attempts += 1
        stale, _ = build_attempt(intact, intact_id, entry.StaleBinding)
        assert_clean(before)
        _, retry_events = build_attempt(intact, intact_id, RebuildBoundary)
        restored = tuple(admitted[-prefix_size:])
        assert first_events == retry_events
        assert first_invocations == tuple(invocations[-prefix_size:])
        staged_ids = [native[item.kind][1] for item in traversal[:prefix_size]]
        before_focus = staged_ids[:focus_index]
        assert launches == [intact_id, *staged_ids, *before_focus, mutant_id,
                            *(staged_ids if literal else ()), *before_focus, *staged_ids]
        ordinal, next_descriptor, refusal = next_descriptors[0]
        assert next_descriptors == [(ordinal, next_descriptor, refusal)] * attempts
        next_chunk, next_openings = hosted_compile(hosted, oracle_compiler, next_descriptor)
        assert_clean(before)
        _, helper_openings = split(openings)
        if report:
            print("LLVM executable SHA-256", intact_id, "mutant", mutant_id)
            print("admitted", tuple((item.entity.value, item.artifact_id) for item in first_admissions))
            print("hosted ordered openings", openings)
            print("LLVM translation reads", translated)
            print("hosted helper openings", helper_openings)
            print("retained replay reuse", descriptor_identity(reuse), reuse_chunk)
            print("reuse hosted openings", reuse_openings)
            print("stale refusal", stale, "mutant", changes)
            if argument:
                print("boundary ordinal (zero-based)", ordinal, "phase checked LLVM translation")
                print("boundary operands", next_descriptor.value[0])
                print("admitted kind counts", dict(Counter(item.kind for item in traversal[:ordinal])))
            print("next descriptor", descriptor_identity(next_descriptor), next_chunk, refusal)
            print("next descriptor hosted openings", next_openings)

    assert not root.exists()
    _, next_entity, next_version, _, next_kind = descriptor_identity(next_descriptor)
    boundary = next_entity, next_version, next_kind
    coverage = len(traversal), counts["if"], counts["eq"]
    opening_counts = len(openings), len(translated), len(helper_openings)
    if argument:
        evidence_type = LiteralEvidence if literal else ArgumentEvidence
        literal_fields = (focus.value[0], mutant_retry) if literal else ()
        return evidence_type(
            descriptor_identity(focus), oracle, first_admissions, restored, changes, stale,
            (expected.version.value, expected.artifact_id, replacement.artifact_id),
            descriptor_identity(next_descriptor), next_chunk, next_openings, refusal,
            (*coverage, counts["arg"]), opening_counts, openings, descriptor_identity(reuse),
            reuse_chunk, reuse_openings, ordinal, next_descriptor.value[0], *literal_fields,
        )
    if equality:
        return EqualityEvidence(
            descriptor_identity(focus), oracle, first_admissions, restored, changes, stale,
            (expected.version.value, expected.artifact_id, replacement.artifact_id),
            boundary, next_chunk, next_openings, refusal, coverage, opening_counts,
            openings, descriptor_identity(reuse), reuse_chunk,
        )
    return Evidence(descriptor_identity(first), oracle, first_admissions[0], restored[0],
                    changes, stale, boundary, coverage, opening_counts)
