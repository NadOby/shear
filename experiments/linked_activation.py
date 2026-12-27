"""Hosted target activation and final hold witness for GH-208."""

from collections import Counter
import gc
import unittest
from unittest import mock
from weakref import ref

from shear import Runtime, bytecode
from shear.hosted_bootstrap import AdmissionRejected, HostedSession
from shear.hosted_bootstrap.artifacts import TARGET
from shear.relations import relation_of
from shear.runtime import Hold
from tests.live_support import (
    H, admitted_run, assert_observed, code_nodes, image_state, observed_chunks,
)


def _check_artifacts(version, artifacts, generation, test):
    state = version.state
    expected = {
        (node, state.values[node].version_id): owner
        for node, owner in code_nodes(state)
    }
    test.assertEqual(set(artifacts), set(expected))
    for (node, node_version), artifact in artifacts.items():
        artifact.verify()
        test.assertEqual(
            (artifact.domain, artifact.state_id, artifact.entity,
             artifact.version, artifact.owner, artifact.generation,
             artifact.produced_by),
            (TARGET, state.id, node, node_version, expected[node, node_version],
             None, generation),
        )
        test.assertEqual(artifact.chunk, bytecode.lower(relation_of(state.values[node])))


def _check_lifetime_prediction(predicted_versions, records):
    for version, entity, _, _ in records:
        if version not in predicted_versions:
            raise AssertionError(f"prediction lost observed version for {entity.value}")


def activation():
    test = unittest.TestCase()
    generation = 1
    runtime = Runtime(image_state())
    session = HostedSession(runtime)
    session.prepare(compiler_generation=generation)
    compiler_state = session.compiler_source_state.id
    old = runtime.active
    old_artifacts = session.admitted(old)
    witness = ref(next(iter(old_artifacts.values())))
    _check_artifacts(old, old_artifacts, generation, test)
    old_by_id = {artifact.artifact_id: artifact for artifact in old_artifacts.values()}
    switches = []
    activate = runtime.activate

    def observe_switch(*args, **kwargs):
        result = activate(*args, **kwargs)
        switches.append(len(records))
        return result

    hold = Hold(old)
    try:
        with (
            observed_chunks(session) as records,
            mock.patch.object(runtime, "activate", side_effect=observe_switch),
        ):
            test.assertEqual(
                admitted_run(session, H("migrate"), 5, may_activate=True),
                (2, 7, "old tail"),
            )
        current = runtime.active
        test.assertEqual(len({compiler_state, old.state.id, current.state.id}), 3)
        test.assertEqual(runtime.versions, (current, old))
        test.assertEqual(old.holds, {hold})
        test.assertFalse(old.retired)
        test.assertEqual(session.retained_versions(), {old, current})
        test.assertEqual(session.admitted(old), old_artifacts)

        current_artifacts = session.admitted(current)
        _check_artifacts(current, current_artifacts, generation, test)
        reused = 0
        for key, artifact in current_artifacts.items():
            if artifact.reused_from is not None:
                source = old_by_id[artifact.reused_from]
                test.assertIs(source, old_artifacts[key])
                test.assertEqual(source.owner, artifact.owner)
                test.assertIs(source.chunk, artifact.chunk)
                reused += 1
        test.assertGreater(reused, 0)
        test.assertLess(reused, len(current_artifacts))

        test.assertEqual(len(switches), 1)
        after_switch = records[switches[0]:]
        test.assertEqual({version for version, _, _, _ in after_switch}, {old, current})
        _check_lifetime_prediction(session.retained_versions(), after_switch)
        # Mutant: a switch makes only the active version's artifacts necessary.
        with test.assertRaisesRegex(AssertionError, "prediction lost observed version"):
            _check_lifetime_prediction({current}, after_switch)

        test.assertEqual(admitted_run(session, H("handle"), 1, records=records), 7)
        assert_observed(test, records)
        old_nodes = {node for version, node, _, _ in records if version is old}
        test.assertTrue({H("handle/0.0"), H("handle/0.5")} <= old_nodes)
        opened = Counter(version for version, _, _, _ in records)
        test.assertEqual(set(opened), {old, current})
    finally:
        hold.release()

    test.assertTrue(old.retired)
    test.assertEqual(old.holds, frozenset())
    test.assertEqual(runtime.versions, (current,))
    test.assertEqual(session.retained_versions(), {current})
    with test.assertRaises(AdmissionRejected):
        session.admitted(old)
    retired = [
        event.target_state_id for event in session.trace()
        if event.kind == "release" and event.detail == "retired"
    ]
    test.assertEqual(retired, [old.state.id])
    old_count, current_count = len(old_by_id), len(current_artifacts)
    del old_by_id, old_artifacts, records, after_switch, source
    gc.collect()
    test.assertIsNone(witness())

    print(f"activation compiler state {compiler_state.value} generation {generation}")
    print(f"activation old target {old.state.id.value}: "
          f"{old_count} artifacts, {opened[old]} chunk opens")
    print(f"activation current target {current.state.id.value}: "
          f"{current_count} artifacts, {opened[current]} chunk opens, {reused} reused chunks")
    print("activation observed (2, 7, 'old tail'), then 7; "
          "caught active-only lifetime prediction; released old artifacts after last hold")
