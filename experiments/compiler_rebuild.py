"""Observe retained LLVM admissions in the ordinary G2 traversal."""
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass, replace
import ctypes as C
import gc
import multiprocessing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from weakref import ref

from shear import EntityID, machine
from shear.canonical import CanonicalNode
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import Artifact, ArtifactSet
from shear.hosted_bootstrap.descriptors import describe
from shear.hosted_bootstrap.trace import ADMIT, HOST_ADMISSION, PRODUCE, SHEAR_COMPILER
from shear.lang import _definition_of
from tests.live_support import no_host_lowering
from tests.test_hosted_pipeline import body_node

from . import a3, compiler_entry as entry
from . import compiler_call_llvm as calls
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


RESULT_EXTENT_ORDINAL = 173


@dataclass(frozen=True)
class ExtentFailure:
    ordinal: int
    origin: str
    expected_bytes: int
    measured_bytes: int
    diagnostic: str
    prefix: tuple
    openings: tuple
    events: tuple


@dataclass(frozen=True)
class CallEvidence:
    admitted: tuple
    native_observations: tuple
    next_ordinal: int
    next_operands: tuple
    next_hosted_observation: tuple
    refusal: str
    retries: tuple
    wrong_target: tuple
    wrong_arity: tuple
    stale: str
    wrong_literal: tuple = ()
    result_extent_failure: ExtentFailure | None = None
    staging_events: tuple = ()


@dataclass(frozen=True)
class InputEvidence:
    admitted: tuple
    observations: tuple
    events: tuple
    next_ordinal: int
    diagnostic: str
    differences: tuple
    rejected_openings: tuple
    counts: tuple


INPUT_ORDINAL = 206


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


def replay_checked_input(*, report=False):
    return replay_calls(
        report=report, operand_slots=calls.EIGHT_OPERAND_SLOTS,
        checked_none=True, checked_structured=True, checked_empty_tuple=True,
        checked_result_transport=True,
    )


def replay_calls(*, report=False, operand_slots=calls.OPERAND_SLOTS,
                 checked_none=False, checked_structured=False, checked_empty_tuple=False,
                 checked_result_transport=False):
    """Stage retained native results through the manifest's first unsupported descriptor."""
    if not __debug__:
        raise RuntimeError("Run acceptance with assertions enabled")
    checked_input = operand_slots == calls.EIGHT_OPERAND_SLOTS
    wide_slots = operand_slots in (calls.SIX_OPERAND_SLOTS, calls.EIGHT_OPERAND_SLOTS)
    assert not checked_input or checked_result_transport
    assert not checked_none or wide_slots
    assert not checked_structured or checked_none
    assert not checked_empty_tuple or checked_structured
    assert not checked_result_transport or checked_empty_tuple
    result_capacity = calls.EXTENDED_RESULT_CAPACITY if checked_result_transport else calls.CAPACITY
    focus_index = 62 if checked_empty_tuple else 43 if checked_structured else 39 if checked_none else 29
    session, control = a3.fresh(), a3.fresh()
    chain, hosted = session._chain, control._chain
    compiler, oracle = (a3.inventory(item, compiler=True) for item in (session, control))
    seed = a3.inventory(session, compiler=True, compiler_generation=0)
    target = a3.inventory(session)
    inventories = target, compiler, seed
    assert chain.manifest == hosted.manifest and chain.state.id == hosted.state.id
    assert compiler.runtime is not oracle.runtime and compiler.admission is not oracle.admission
    for name, params in (("compile_node", ("d",)), ("lower_op", ("e", "mode")),
                         ("upper", ("op",)), ("evals", ("e", "i", "acc", "mode")),
                         ("child", ("x", "mode"))):
        owner = EntityID(name)
        definition = _definition_of(chain.state.values[owner])
        if (definition is None or definition.params != params
                or body_node(chain.state, owner) != EntityID(f"{name}/0.0")):
            raise AdmissionRejected(f"unsupported native frame bindings for {name}")

    records = {artifact.entity: artifact for _, artifact in compiler.records}
    descriptors = tuple(describe(chain.state, node.entity, node.owner)
                        for node in chain.manifest.code_nodes)
    bound = session._bound()
    processes = set(multiprocessing.active_children())
    transports, decoded, attempts = [], [], []
    open_transport, decode = entry.TemporaryFile, entry.decode
    check_extent = entry.checked_result_extent
    completed_extents = []
    producer_processes = set()
    context = multiprocessing.get_context("fork") if checked_result_transport else None
    new_process = context.Process if context is not None else None
    construct, admit = chain._artifact, ArtifactSet.admit

    def snapshot():
        return (a3.snapshot(inventories), entry.binding_snapshot(inventories),
                tuple((generation, id(item), item.valid) for generation, item in chain._sets.items()),
                tuple(chain._reports), dict(bound._productions), bound.compiler_generation)

    def transport():
        stream = open_transport()
        transports.append(stream)
        return stream

    def decode_after_exit(payload, **profile):
        assert transports[-1].closed and set(multiprocessing.active_children()) == processes
        chunk = decode(payload, **profile)
        decoded.append(chunk)
        return chunk

    def track_process(*args, **kwargs):
        process = new_process(*args, **kwargs)
        assert process not in producer_processes
        producer_processes.add(process)
        return process

    def observe_extent(packet, capacity):
        assert transports[-1].closed and set(multiprocessing.active_children()) == processes
        completed_extents.append(check_extent(packet, capacity))
        return completed_extents[-1]

    def forbid_activation(*args, **kwargs):
        raise AssertionError("activation during compiler rebuild witness")

    baseline = snapshot()

    def clean(expected):
        assert snapshot() == expected
        assert set(multiprocessing.active_children()) == processes
        assert all(stream.closed for stream in transports)
        assert 2 not in chain._sets

    def oracle_result(requested):
        if requested not in expected:
            expected[requested] = hosted_compile(hosted, oracle, requested)
        return expected[requested]

    def read(node):
        artifact = records[node]
        chunk = compiler.resolve(node, artifact.owner)
        assert chunk is artifact.chunk
        return chunk

    type_tags = {EntityID: "E", int: "I", str: "S"}

    def field_tag(kind, operand):
        if checked_structured and kind == "lit" and entry.structured_element(
                operand, checked_empty_tuple=checked_empty_tuple) is not None:
            return calls.STRUCTURED_MARKER
        if checked_none and kind == "lit" and operand is None:
            return calls.NONE_MARKER
        return type_tags.get(type(operand))

    def prepare(requested, fault, capacity):
        operands, _ = requested.value
        shape = (requested.kind, *(field_tag(requested.kind, item) for item in operands[1:]))
        key = (shape, fault)
        if checked_result_transport:
            key += (result_capacity,)
        if checked_input:
            key += (capacity,)
        if key not in images:
            with ExitStack() as stack:
                a3.retain(stack, (compiler,))
                if requested.kind == "arg":
                    suppliers = {}

                    def argument_read(name):
                        node = EntityID(name)
                        suppliers[node] = None
                        return read(node)

                    ir = translate(argument_read, kind="arg", argument=True, ordered_argument=True)
                else:
                    ir, suppliers = calls.translate(
                        read, shape, fault=fault, operand_slots=capacity,
                        result_capacity=result_capacity,
                        checked_empty_tuple=checked_empty_tuple and shape == (
                            "lit", calls.STRUCTURED_MARKER))
            function, image_id = entry.build(root / str(len(images)), ir)
            images[key] = function, image_id, tuple(records[node] for node in suppliers)
        return images[key]

    images, expected = {}, {}
    staging_refs = []

    def launch(requested, function, image_id, suppliers, capacity):
        verify_binding(compiler)
        with ExitStack() as stack:
            a3.retain(stack, (compiler,))
            attempts.append(image_id)
            return entry.subprocess_invocation(
                function, requested, compiler, suppliers, operand_slots=capacity,
                checked_none=checked_none, checked_structured=checked_structured,
                checked_empty_tuple=checked_empty_tuple,
                checked_result_transport=checked_result_transport)

    def verify_focus(requested, invocation):
        if checked_none:
            assert len(invocation.bindings) == 46
            assert invocation.bindings == oracle_result(requested)[1]
            return
        operands, _ = requested.value
        children = tuple(("child", operand.value, 1) for operand in operands[2:])
        assert tuple(event for event in invocation.events if event[0] == "child") == children
        assert len(invocation.bindings) == 186
        _, bindings = oracle_result(requested)
        assert invocation.bindings == bindings

    def structured_preflight(requested, encoded, function):
        operands, identity = requested.value
        unsupported = (tuple(operands[1]), CanonicalNode(("__type__", "tuple", ("é",))),
                       CanonicalNode(("__type__", "tuple", ("A" * 77,))))
        if not checked_empty_tuple:
            unsupported += (CanonicalNode(("__type__", "tuple", ())),)
        for invalid in unsupported:
            malformed = replace(requested, value=(("lit", invalid), identity))
            try:
                entry.encode_ordered_descriptor(
                    malformed, operand_slots=operand_slots, checked_none=checked_none,
                    checked_structured=True, checked_empty_tuple=checked_empty_tuple)
            except AdmissionRejected as error:
                assert "descriptor field type" in str(error)
            else:
                raise AssertionError("unsupported structured operand encoded")

        opened = []

        @entry.SERVICE
        def service(*args):
            opened.append(args[0])
            return -1

        # Validate the same bad field at the native input and host output boundaries.
        width = entry.WIDTH
        raw = encoded[width:2 * width]
        if checked_empty_tuple:
            mutations = ((0, 85), (1, 1), (1, 2), (2, 83), (3, 3), (4, 69), (79, 1))
            source = C.create_string_buffer(b"arg".ljust(width, b"\0") + encoded[width:])
            output = C.create_string_buffer(entry.CAPACITY)
            assert function(source, output, service) == -1
            assert not opened and not any(output.raw)
        else:
            mutations = ((0, 85), (1, 0), (1, 2), (2, 73), (3, 0),
                         (3, 77), (4, 0), (4, 128), (7, 1), (79, 1))
        for index, value in mutations:
            malformed = raw[:index] + bytes((value,)) + raw[index + 1:]
            source = C.create_string_buffer(encoded[:width] + malformed + encoded[2 * width:])
            output = C.create_string_buffer(entry.CAPACITY)
            assert function(source, output, service) == -1
            assert not opened and not any(output.raw)
            check_structured_output(b"LIT", malformed)
        check_structured_output(b"ARG", raw)

    def check_structured_output(opcode, raw):
        packet = bytes((1, 2)) + b"S" + opcode.ljust(entry.WIDTH, b"\0") + b"T" + raw
        try:
            decode(packet, checked_empty_tuple=checked_empty_tuple)
        except a3.TransportError as error:
            assert "structured literal field" in str(error)
        else:
            raise AssertionError("invalid structured result decoded")

    def transport_preflight():
        requested = descriptors[focus_index]
        operands, identity = requested.value
        if checked_structured:
            payload = () if checked_empty_tuple else ("END",)
            literal = CanonicalNode(("__type__", "tuple", payload))
            assert a3.exact(operands, ("lit", literal))
        elif checked_none:
            assert operands == ("lit", None)
        else:
            assert len(operands) == operand_slots
        encoded = entry.encode_ordered_descriptor(
            requested, operand_slots=operand_slots, checked_none=checked_none,
            checked_structured=checked_structured, checked_empty_tuple=checked_empty_tuple)
        assert encoded.split(bytes(1))[0] == requested.kind.encode("ascii")
        assert len(encoded) == (operand_slots + len(identity)) * entry.WIDTH
        padding = ("",) * (operand_slots - len(operands))
        fields = (*operands, *padding, *identity)
        for index, field in enumerate(fields):
            value = getattr(field, "value", field)
            if checked_structured and index == 1:
                prefix = b"T" if checked_empty_tuple else b"T\x01S\x03END"
                expected_field = prefix.ljust(entry.WIDTH, b"\0")
            elif field is None:
                expected_field = calls.NONE_PAYLOAD
            else:
                expected_field = value.encode("ascii").ljust(entry.WIDTH, b"\0")
            start = index * entry.WIDTH
            assert encoded[start:start + entry.WIDTH] == expected_field
        function, image_id, suppliers = prepare(requested, None, operand_slots)
        if checked_structured:
            structured_preflight(requested, encoded, function)
        invocation = launch(requested, function, image_id, suppliers, operand_slots)
        assert invocation.chunk is decoded[-1]
        chunk, _ = oracle_result(requested)
        assert not entry.differences(chunk, invocation.chunk)
        verify_focus(requested, invocation)

        extra = (operands[-1],) * (operand_slots + 1 - len(operands))
        oversized = replace(requested, value=((*operands, *extra), identity))
        with patch.object(entry.multiprocessing, "get_context",
                          side_effect=AssertionError("oversized descriptor reached launch")):
            try:
                entry.subprocess_invocation(
                    function, oversized, compiler, suppliers, operand_slots=operand_slots)
            except AdmissionRejected as error:
                assert "operand capacity" in str(error)
            else:
                raise AssertionError(f"oversized descriptor accepted with {operand_slots} checked slots")
        clean(baseline)
        if report:
            label = "eight-slot transport" if checked_input else "six-slot transport"
            print(label, invocation.chunk, invocation.events,
                  "ordered openings", len(invocation.bindings), flush=True)

    def attempt(fault=None, *, capacity=operand_slots):
        admitted, observed, constructions = [], [], []
        before_trace = len(session._trace.snapshot())
        staging = None
        before_launch = len(attempts), len(transports), len(decoded)
        preparations = []
        rejected_openings = ()
        boundary = None
        invalid_extent = None
        before_extents = len(completed_extents)
        before_processes = len(producer_processes)

        def compile_entry(requested, generation):
            nonlocal boundary, invalid_extent, rejected_openings
            assert generation == bound.compiler_generation == 1
            index = len(admitted)
            assert requested == descriptors[index]
            _, node, version, owner, kind = descriptor_identity(requested)
            location = f"{node}, owner {owner}, version {version}, kind {kind}"
            if wide_slots:
                location = f"ordinal {index}, {location}"
            operands, _ = requested.value
            if len(operands) > capacity:
                boundary = index, requested
                raise RebuildBoundary(
                    f"{location}: operand capacity {capacity}, "
                    f"required {len(operands)}; use a checked larger transport before retry")
            for slot, operand in enumerate(operands[1:], 1):
                if field_tag(kind, operand) is None:
                    boundary = index, requested
                    raise RebuildBoundary(
                        f"{location}: operand slot {slot} has unsupported "
                        f"type {type(operand).__name__}; extend the checked field "
                        "representation before retry")
            verify_binding(compiler)
            seed.verify("pre-native-seed")
            injection = fault if kind == "call" and fault in ("target", "arity") else None
            if fault == "focus_arity" and index == focus_index:
                injection = "arity"
            if fault == "literal" and index == focus_index:
                injection = "structured" if checked_structured else "literal"
                if checked_empty_tuple:
                    injection = "empty_tuple"
            try:
                preparations.append(index)
                function, image_id, suppliers = prepare(requested, injection, capacity)
            except calls.ResultCapacity as error:
                if not checked_empty_tuple or injection is not None:
                    raise
                boundary = index, requested
                raise RebuildBoundary(
                    f"{location}: {error}; extend the checked result transport before retry"
                ) from error

            if kind == "call" and fault == "stale":
                supplier = next(item for item in suppliers if item.owner == EntityID("evals"))
                replacement = next(item for item in suppliers
                                   if item.owner == supplier.owner and item is not supplier)
                binding = supplier.entity, supplier.version
                with (patch.dict(compiler.admission._artifacts, {binding: replacement}),
                      patch.dict(compiler.admission._chunks, {binding: replacement.chunk})):
                    injected = snapshot()
                    try:
                        launch(requested, function, image_id, suppliers, capacity)
                    finally:
                        clean(injected)
                raise AssertionError("stale evals supplier was used")

            if fault == "result_extent" and index == RESULT_EXTENT_ORDINAL:
                def truncate(packet, capacity):
                    size = observe_extent(packet, capacity)
                    return check_extent(packet[:3 + size - 1], capacity)

                with patch.object(entry, "checked_result_extent", truncate):
                    try:
                        launch(requested, function, image_id, suppliers, capacity)
                    except entry.ResultExtent as error:
                        invalid_extent = error.expected_bytes, error.measured_bytes
                        raise RebuildBoundary(f"{location}: {error}") from error
                raise AssertionError("truncated result reached decoding")

            if fault == "input_swap" and index == INPUT_ORDINAL:
                encode = entry.encode_ordered_descriptor

                def swap(descriptor, **profile):
                    assert descriptor == requested and profile["operand_slots"] == capacity
                    encoded = encode(descriptor, **profile)
                    first, second, end = (slot * entry.WIDTH for slot in (6, 7, 8))
                    return (encoded[:first] + encoded[second:end]
                            + encoded[first:second] + encoded[end:])

                with patch.object(entry, "encode_ordered_descriptor", swap):
                    invocation = launch(requested, function, image_id, suppliers, capacity)
                rejected_openings = invocation.bindings
            else:
                invocation = launch(requested, function, image_id, suppliers, capacity)
            assert invocation.chunk is decoded[-1]
            chunk, bindings = oracle_result(requested)
            if wide_slots and index == focus_index:
                verify_focus(requested, invocation)
            if checked_result_transport and index == RESULT_EXTENT_ORDINAL:
                assert completed_extents[-1] == 1061
                assert len(invocation.bindings) == len(bindings) == 213
                assert a3.exact(invocation.bindings, bindings)
                assert a3.exact(invocation.chunk, chunk)
            if checked_input:
                assert a3.exact(invocation.bindings, bindings)
            change = entry.differences(chunk, invocation.chunk)
            if change:
                raise entry.SemanticMismatch(change, descriptor=location, recovery=LITERAL_RECOVERY)
            assert invocation.bindings == bindings
            observed.append((node, kind, invocation.chunk, invocation.bindings))
            return invocation.chunk

        def artifact(*args):
            assert args[3] is decoded[-1] is observed[-1][2]
            artifact = construct(*args)
            constructions.append(artifact)
            return artifact

        def stash(candidate, artifact):
            nonlocal staging
            if staging is None:
                assert all(previous() is not candidate for previous in staging_refs)
                staging = ref(candidate)
                staging_refs.append(staging)
            assert staging() is candidate
            assert artifact is constructions[-1]
            requested = descriptors[len(admitted)]
            assert (artifact.entity, artifact.version, artifact.owner) == requested.value[1][1:]
            assert artifact.chunk is observed[-1][2] and artifact.generation == 2
            assert artifact.produced_by == 1 and artifact.domain == compiler.domain
            assert artifact.state_id == chain.state.id
            admit(candidate, artifact)
            key = artifact.entity, artifact.version
            assert candidate.get(*key) is artifact and candidate.chunks()[key] is artifact.chunk
            admitted.append(artifact)

        emit = session._trace.emit

        def stop_before_publication(kind, route, **fields):
            emit(kind, route, **fields)
            if kind == ADMIT and len(admitted) == len(descriptors):
                raise RebuildBoundary("")

        failure = {"input_swap": entry.SemanticMismatch, "target": entry.SemanticMismatch,
                   "arity": entry.SemanticMismatch,
                   "focus_arity": entry.SemanticMismatch, "literal": entry.SemanticMismatch,
                   "stale": entry.StaleBinding,
                   "result_extent": RebuildBoundary, None: RebuildBoundary}[fault]
        with (patch.object(chain, "compile", compile_entry),
              patch.object(chain, "_artifact", artifact), patch.object(ArtifactSet, "admit", stash),
              ExitStack() as completion):
            if checked_input:
                completion.enter_context(patch.object(session._trace, "emit", stop_before_publication))
            try:
                chain.rebuild_through(2)
            except failure as error:
                diagnostic = str(error)
                differences = getattr(error, "differences", ())
            else:
                raise AssertionError("ordinary staging did not reach the expected refusal")
        clean(baseline)
        assert len(constructions) == len(observed) == len(admitted)
        launches = len(admitted) + int(failure is entry.SemanticMismatch)
        rejected_extent = int(fault == "result_extent")
        assert tuple(end - start for start, end in zip(
            before_launch, (len(attempts), len(transports), len(decoded)), strict=True
        )) == (launches + rejected_extent, launches + rejected_extent, launches)
        if checked_result_transport:
            assert len(completed_extents) - before_extents == launches + rejected_extent
            assert len(producer_processes) - before_processes == launches + rejected_extent
        if failure is entry.SemanticMismatch:
            assert descriptors[len(admitted)].value[1][1].value in diagnostic
            assert diagnostic.endswith(LITERAL_RECOVERY)
        events = session._trace.snapshot()[before_trace:]
        assert tuple((event.kind, event.route) for event in events) == (
            (PRODUCE, SHEAR_COMPILER), (ADMIT, HOST_ADMISSION)
        ) * len(admitted)
        for index, event in enumerate(events):
            artifact = admitted[index // 2]
            assert (event.entity, event.version, event.artifact_id,
                    event.generation, event.compiler_generation) == (
                artifact.entity, artifact.version, artifact.artifact_id, 2, 1)
        gc.collect()
        assert all(previous() is None for previous in staging_refs)
        if invalid_extent is not None:
            assert len(admitted) == RESULT_EXTENT_ORDINAL
            expected_bytes, measured_bytes = invalid_extent
            assert (expected_bytes, measured_bytes) == (1061, 1060)
            differences = ExtentFailure(
                RESULT_EXTENT_ORDINAL, "receiver", expected_bytes,
                measured_bytes, diagnostic, tuple(admitted), tuple(observed[4:]), events)
        if checked_input:
            assert preparations == list(range(launches))
            if boundary is not None:
                assert boundary == (len(admitted), descriptors[len(admitted)])
            counts = (len(preparations), len(attempts) - before_launch[0],
                      len(decoded) - before_launch[2], len(constructions), len(admitted))
            return InputEvidence(tuple(admitted), tuple(observed), events, len(admitted),
                                 diagnostic, differences, rejected_openings, counts)
        return tuple(admitted), tuple(observed), events, boundary, diagnostic, differences

    with (TemporaryDirectory(prefix="shear-call-rebuild-") as directory, no_host_lowering(),
          patch.object(entry, "TemporaryFile", transport),
          patch.object(entry, "decode", decode_after_exit),
          patch.object(entry, "checked_result_extent", observe_extent),
          ExitStack() as instrumentation,
          patch.object(target.runtime, "activate", forbid_activation),
          patch.object(compiler.runtime, "activate", forbid_activation)):
        root = Path(directory)
        if context is not None:
            instrumentation.enter_context(patch.object(context, "Process", track_process))
        if wide_slots:
            transport_preflight()
        if checked_input:
            clean_attempt = attempt()
            if report:
                print("clean staging", clean_attempt.next_ordinal, clean_attempt.diagnostic, flush=True)
            short = attempt(capacity=calls.SIX_OPERAND_SLOTS)
            after_short = attempt()
            swapped = attempt("input_swap")
            after_swap = attempt()
            if report:
                print("capacity refusal", short.counts, short.diagnostic)
                print("seeded swap", swapped.counts, swapped.diagnostic, swapped.differences)
                print("fresh recoveries", after_short.next_ordinal, after_swap.next_ordinal)
            return clean_attempt, short, after_short, swapped, after_swap
        admitted, observed, events, boundary, refusal, _ = attempt()
        if report and checked_result_transport:
            print("clean staging", len(admitted), refusal, flush=True)
        retries = []
        failures = {}
        if checked_result_transport:
            faults = ("result_extent",)
        elif checked_none:
            faults = ("literal",)
        else:
            faults = ("focus_arity",) if wide_slots else ("target", "arity", "stale")
        for fault in faults:
            prefix, prefix_openings, prefix_events, _, diagnostic, differences = attempt(fault)
            if fault in ("focus_arity", "literal"):
                assert len(prefix) == focus_index
                assert tuple(item.artifact_id for item in prefix) == tuple(
                    item.artifact_id for item in admitted[:focus_index])
                assert a3.exact(prefix_openings, observed[:focus_index])
                assert prefix_events == events[:2 * focus_index]
                requested = descriptors[focus_index]
                _, node, version, owner, kind = descriptor_identity(requested)
                assert (f"ordinal {focus_index}, {node}, owner {owner}, version {version}, "
                        f"kind {kind}") in diagnostic
                if checked_empty_tuple:
                    expected_difference = ("$[0][1][2]", (), ("END",))
                elif checked_structured:
                    expected_difference = ("$[0][1][2][0]", "END", "ENX")
                elif checked_none:
                    expected_difference = ("$[0][1]", None, 0)
                else:
                    expected_difference = ("$[4][2]", 4, 5)
                assert differences == (expected_difference,)
                assert repr(expected_difference) in diagnostic
            if fault == "result_extent":
                assert a3.exact(prefix_openings, observed[:RESULT_EXTENT_ORDINAL])
            failures[fault] = diagnostic, differences
            fresh, opening_retry, trace_retry, boundary_retry, refusal_retry, _ = attempt()
            assert a3.exact(opening_retry, observed) and trace_retry == events
            assert boundary_retry == boundary and refusal_retry == refusal
            retries.append(fresh)
        ordinal, requested = boundary
        chunk, bindings = oracle_result(requested)
        boundary_observation = requested.value[1][1].value, requested.kind, chunk, bindings
        clean(baseline)
        if checked_none:
            assert len(descriptors) == 948 and ordinal == len(admitted) >= 40
        if report:
            if checked_none:
                print("boundary hosted chunk", chunk, "ordered openings", len(bindings))
            print("contiguous staging", len(admitted), "of", len(descriptors))
            print("first refusal", ordinal, requested.value[0], refusal)
            print("admitted kind counts", dict(Counter(item.kind for item in descriptors[:ordinal])))
            print("retained LLVM images", tuple((key, image[1]) for key, image in images.items()))
            print("fault refusals", {
                kind: (diagnostic, () if kind == "result_extent" else differences)
                for kind, (diagnostic, differences) in failures.items()
            })
            print("fresh recoveries", len(retries))

    assert not root.exists()
    return CallEvidence(admitted, observed[4:], ordinal, requested.value[0], boundary_observation,
                        refusal, tuple(retries), failures.get("target", ("", ()))[1],
                        failures.get("focus_arity" if wide_slots else "arity", ("", ()))[1],
                        failures.get("stale", ("", ()))[0],
                        failures.get("literal", ("", ()))[1],
                        failures.get("result_extent", ("", None))[1], events)
