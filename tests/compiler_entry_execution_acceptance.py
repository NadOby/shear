"""Terminal acceptance for GH-242's admitted execution and rebuild boundary."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import multiprocessing
import sys
from unittest.mock import patch

from experiments import a3, compiler_entry
from shear import EntityID, machine
from shear.hosted_bootstrap import HostedSession
from shear.hosted_bootstrap.descriptors import describe
from shear.hosted_bootstrap.trace import ADMITTED_HOST, EXECUTE
from tests.compiler_entry_acceptance import ARTIFACT, EXPECTED, PATH, exact
from tests.live_support import admitted_run, no_host_lowering


RESULT = (("quote", (7, ("unquote", ("arg", "x")))), 9223372036854775808, False)
OPENINGS = tuple(EntityID(f"gh66_target/0.{index}") for index in range(14))


def session_state(session, inventories):
    return (
        a3.snapshot(inventories),
        tuple((item.admission.valid, dict(item.admission.chunks()))
              for item in inventories),
        dict(session._bound()._productions),
        compiler_entry.binding_snapshot(inventories),
    )


def version_state(version):
    return version.state.id, version.holds, dict(version.cells)


def observe_execution(session, retained, produced):
    inventories = (
        a3.inventory(session), a3.inventory(session, compiler=True),
        a3.inventory(session, compiler=True, compiler_generation=0),
    )
    target = inventories[0]
    before = session_state(session, inventories)
    assert not before[2]
    trace_start = len(session._trace.snapshot())
    records = []
    stdout, stderr = StringIO(), StringIO()
    with (
        patch.object(session._chain, "compile",
                     side_effect=AssertionError("compiler called during target execution")),
        patch.object(session.target_runtime, "activate",
                     side_effect=AssertionError("target activation during execution")),
        redirect_stdout(stdout),
        redirect_stderr(stderr),
    ):
        result = admitted_run(session, a3.TARGET, 7, records=records)
    exact(result, RESULT)
    assert not stdout.getvalue() and not stderr.getvalue()
    assert session_state(session, inventories) == before
    trace = session._trace.snapshot()[trace_start:]
    assert all(event.kind == EXECUTE and event.route == ADMITTED_HOST for event in trace)
    assert tuple(entity for _, entity, _, _ in records) == OPENINGS
    opened = []
    for version, entity, chunk, artifact in records:
        assert version is target.version
        node_version = version.state.values[entity].version_id
        assert artifact is target.admission.get(entity, node_version)
        assert artifact.owner == version.state.owner_of(entity)
        assert chunk is artifact.chunk is target.admission.chunks()[entity, node_version]
        if entity == compiler_entry.NODE:
            assert artifact is retained and chunk is produced
        opened.append((entity, artifact))

    comparable = tuple(
        (version_state(active), tuple(version_state(version) for version in versions),
         artifacts, validity, chunks)
        for (active, versions, _, artifacts), (validity, chunks)
        in zip(before[0], before[1], strict=True)
    )
    return result, tuple(opened), comparable


def rebuild_inventory(session):
    chain = session._chain
    traversal = tuple(
        describe(chain.state, node.entity, node.owner)
        for node in chain.manifest.code_nodes
    )
    # The demonstrated gate also requires the pinned target and its version.
    assert len(traversal) == 948
    assert all(descriptor.value[1][1] != compiler_entry.NODE for descriptor in traversal)
    first = traversal[0]
    operands, (state, entity, version, owner) = first.value
    assert (state, entity, version, owner) == (
        chain.state.id, EntityID("child/0.0"), chain.state.values[entity].version_id,
        EntityID("child"),
    )
    assert first.kind == "if"
    assert a3.descriptor(operands) == ("if", "child/0.1", "child/0.4", "child/0.6")
    dependencies = []
    run = machine.run
    compiler = a3.inventory(session, compiler=True)

    def observe(runtime, entry, *args, resolver, **kwargs):
        assert runtime is compiler.runtime

        def resolve(state, entity, owner):
            chunk = resolver(state, entity, owner)
            artifact = compiler.admission.get(entity, state.values[entity].version_id)
            assert chunk is artifact.chunk and artifact.owner == owner
            dependencies.append(entity.value)
            return chunk

        return run(runtime, entry, *args, resolver=resolve, **kwargs)

    with no_host_lowering(), patch.object(machine, "run", side_effect=observe):
        chunk = chain.compile(first, 1)
    return chunk, tuple(dependencies), dict(sorted(Counter(d.kind for d in traversal).items()))


def main(*, report=False):
    if not __debug__:
        raise RuntimeError("Run acceptance with assertions enabled")
    runs, executions = [], []
    original_run = HostedSession.run

    def track(session, entry, *args, **kwargs):
        runs.append((session, entry, args))
        return original_run(session, entry, *args, **kwargs)

    def execute(session, artifact, chunk):
        executions.append((session, observe_execution(session, artifact, chunk)))

    children = set(multiprocessing.active_children())
    transports = []
    open_transport, decode = compiler_entry.TemporaryFile, compiler_entry.decode

    def transport():
        stream = open_transport()
        transports.append(stream)
        return stream

    def decode_after_exit(payload):
        assert transports[-1].closed
        assert set(multiprocessing.active_children()) == children
        return decode(payload)

    with (
        patch.object(HostedSession, "run", track),
        patch.object(compiler_entry, "TemporaryFile", transport),
        patch.object(compiler_entry, "decode", decode_after_exit),
    ):
        evidence = compiler_entry.replay(execute=execute, report=report)
    assert set(multiprocessing.active_children()) == children
    assert len(transports) == 3 and all(stream.closed for stream in transports)
    (hosted, control), (native, first), (retry_session, retry) = executions
    assert hosted is not native and retry_session is native
    assert runs == [(session, a3.TARGET, (7,)) for session in (hosted, native, native)]
    exact(first, control)
    exact(retry, control)
    exact(evidence.oracle, EXPECTED)
    for attempt in (evidence.first, evidence.retry):
        exact(attempt.chunk, EXPECTED)
        exact(attempt.path, PATH)
        exact(attempt.children, (OPENINGS[7], OPENINGS[8]))
        assert attempt.artifact_id == ARTIFACT
    exact(evidence.mutant_differences, (
        ("$[0][1]", OPENINGS[7], OPENINGS[8]),
        ("$[2][1]", OPENINGS[8], OPENINGS[7]),
    ))
    chunk, dependencies, kinds = rebuild_inventory(hosted)
    exact(chunk, (
        ("EVAL", EntityID("child/0.1")),
        ("BRANCH", EntityID("child/0.4"), EntityID("child/0.6")),
        ("END",),
    ))
    if report:
        print("first compiler rebuild descriptor", chunk)
        print("ordered compiler dependencies", dependencies)
        print("rebuild descriptors by kind", kinds)
    assert len(dependencies) == 87
    print("compiler chunk openings for child/0.0", len(dependencies))
    print("GH-242 admitted execution acceptance passed")


if __name__ == "__main__":
    main(report="--report" in sys.argv[1:])
