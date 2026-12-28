"""Observe the first LLVM-produced admission in the ordinary G2 traversal."""
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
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


def replay(*, report=False):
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
    reuse = next(item for item in traversal[1:] if item.kind == "if"
                 and item.value[0] != first.value[0])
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

    def compare(requested, invocation, expected, helper_openings):
        change = entry.differences(expected, invocation.chunk)
        if change:
            raise entry.SemanticMismatch(change)
        assert invocation.events == (
            ("compile_node", None, 0), ("lower_op", "if", 1),
            ("op", "if", 0), ("upper", "if", 0),
            *(("child", child.value, 1) for child in requested.value[0][1:]),
        )
        assert invocation.bindings == helper_openings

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

    with (TemporaryDirectory(prefix="shear-244-") as directory, no_host_lowering(),
          patch.object(entry, "TemporaryFile", transport),
          patch.object(entry, "decode", decode_after_exit),
          patch.object(target.runtime, "activate", forbidden),
          patch.object(compiler.runtime, "activate", forbidden)):
        root = Path(directory)
        with ExitStack() as stack:
            a3.retain(stack, (compiler,))
            clean_ir = translate(read, kind=first.kind)
            translated = tuple(supplies)
            supplies.clear()
            mutant_ir = translate(read, kind=first.kind, swap=True)
            assert tuple(supplies) == translated and mutant_ir != clean_ir
        intact, intact_id = entry.build(root / "intact", clean_ir)
        mutant, mutant_id = entry.build(root / "mutant", mutant_ir)
        assert intact_id != mutant_id
        oracle, openings = hosted_compile(hosted, oracle_compiler, first)
        native_reads, helper_openings = split(openings)
        assert translated == native_reads
        reuse_chunk, reuse_openings = hosted_compile(hosted, oracle_compiler, reuse)
        assert split(reuse_openings)[0] == translated
        before = snapshot()
        compare(reuse, launch(intact, intact_id, reuse), reuse_chunk, split(reuse_openings)[1])
        assert_clean(before)
        next_descriptors, invocations, admitted, staging_refs = [], [], [], []
        artifact_factory, admit = chain._artifact, ArtifactSet.admit

        def build_attempt(function, identity, outcome):
            current = snapshot()
            seen = len(session._trace.snapshot())
            start = len(launches), len(transports), len(decoded), len(admitted)
            artifact_calls = []

            def compile_entry(requested, generation):
                assert generation == session._bound().compiler_generation == 1
                if requested != first:
                    assert len(admitted) == start[3] + 1
                    try:
                        translate(read, kind=requested.kind)
                    except UnsupportedShape as error:
                        next_descriptors.append((requested, str(error)))
                        raise RebuildBoundary from error
                    raise AssertionError("next descriptor unexpectedly has native coverage")
                invocation = launch(function, identity, requested)
                invocations.append(invocation)
                compare(requested, invocation, oracle, helper_openings)
                return invocation.chunk

            def construct(*args):
                artifact_calls.append(args)
                return artifact_factory(*args)

            def observe_admit(staging, artifact):
                chunk = invocations[-1].chunk
                assert artifact.chunk is chunk and artifact.generation == 2
                assert artifact.produced_by == 1 and artifact.domain == compiler.domain
                assert artifact.state_id == chain.state.id
                assert (artifact.entity, artifact.version, artifact.owner) == first.value[1][1:]
                admit(staging, artifact)
                key = artifact.entity, artifact.version
                assert staging.get(*key) is artifact and staging.chunks()[key] is chunk
                assert all(previous() is not staging for previous in staging_refs)
                staging_refs.append(ref(staging))
                admitted.append(artifact)

            with (patch.object(chain, "compile", compile_entry),
                  patch.object(chain, "_artifact", construct),
                  patch.object(ArtifactSet, "admit", observe_admit)):
                try:
                    chain.rebuild_through(2)
                except outcome as error:
                    result = (str(error) if outcome is entry.StaleBinding else
                              getattr(error, "differences", None))
                else:
                    raise AssertionError(f"rebuild did not reach {outcome.__name__}")
            assert_clean(current)
            launched = int(outcome is not entry.StaleBinding)
            accepted = int(outcome is RebuildBoundary)
            end = len(launches), len(transports), len(decoded), len(admitted)
            assert tuple(b - a for a, b in zip(start, end, strict=True)) == (
                launched, launched, launched, accepted)
            assert len(artifact_calls) == accepted
            events = session._trace.snapshot()[seen:]
            expected = ((PRODUCE, SHEAR_COMPILER), (ADMIT, HOST_ADMISSION)) if accepted else ()
            assert tuple((event.kind, event.route) for event in events) == expected
            for event in events:
                artifact = admitted[-1]
                assert (event.entity, event.version, event.artifact_id,
                        event.generation, event.compiler_generation) == (
                    artifact.entity, artifact.version, artifact.artifact_id, 2, 1)
            assert all(staging() is None for staging in staging_refs)
            return result, events

        _, first_events = build_attempt(intact, intact_id, RebuildBoundary)
        changes, _ = build_attempt(mutant, mutant_id, entry.SemanticMismatch)
        expected = records[EntityID("lower_op/0.75")]
        replacement = records[EntityID("lower_op/0.68")]
        key = expected.entity, expected.version
        with (patch.dict(compiler.admission._artifacts, {key: replacement}),
              patch.dict(compiler.admission._chunks, {key: replacement.chunk})):
            stale, _ = build_attempt(intact, intact_id, entry.StaleBinding)
        assert_clean(before)
        _, retry_events = build_attempt(intact, intact_id, RebuildBoundary)
        assert first_events == retry_events
        assert invocations[0] == invocations[-1]
        assert launches == [intact_id, intact_id, mutant_id, intact_id]
        next_descriptor, refusal = next_descriptors[0]
        assert next_descriptors == [(next_descriptor, refusal)] * 2
        next_chunk, next_openings = hosted_compile(hosted, oracle_compiler, next_descriptor)
        assert_clean(before)
        if report:
            print("LLVM executable SHA-256", intact_id, "mutant", mutant_id)
            print("hosted ordered openings", openings)
            print("LLVM translation reads", translated)
            print("hosted helper openings", helper_openings)
            print("translation-only reuse", descriptor_identity(reuse), reuse_chunk)
            print("stale refusal", stale, "mutant", changes)
            print("next descriptor", descriptor_identity(next_descriptor), next_chunk, refusal)
            print("next descriptor hosted openings", next_openings)

    assert not root.exists()
    _, next_entity, next_version, _, next_kind = descriptor_identity(next_descriptor)
    return Evidence(descriptor_identity(first), oracle, *admitted, changes, stale,
                    (next_entity, next_version, next_kind),
                    (len(traversal), counts["if"], counts["eq"]),
                    (len(openings), len(translated), len(helper_openings)))
