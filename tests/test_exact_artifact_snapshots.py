"""Regressions for opt-in exact capture of authenticated artifact fields."""

from contextlib import ExitStack, contextmanager
from dataclasses import replace
import gc
import unittest
from unittest.mock import patch
from weakref import ref

from shear import EntityID, machine
from shear.canonical import CanonicalNode
from shear.examples._support import program
from shear.hosted_bootstrap import AdmissionRejected, restricted
from shear.hosted_bootstrap.artifacts import Artifact, artifact_id
from shear.lang import Function, links, load
from tests.test_restricted_execution import PURE, PURE_CALL, PURE_POLICY


_LITERAL = EntityID("exact_snapshot.literal")
_MISSING = object()


def _source():
    return load(program({
        PURE: Function(("x",), ("add", ("arg", "x"), ("lit", 17))),
        PURE_CALL: Function(("x",), ("call", "callee", ("arg", "x"))),
        EntityID(f"{PURE_CALL.value}.links"): links(PURE_CALL, callee=PURE),
        _LITERAL: Function((), ("lit", {"items": [1, 2]})),
    }))


@contextmanager
def _changed_field(obj, field, value):
    original = getattr(obj, field)
    if value is _MISSING:
        object.__delattr__(obj, field)
    else:
        object.__setattr__(obj, field, value)
    try:
        yield
    finally:
        object.__setattr__(obj, field, original)


class ExactArtifactSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.executor = restricted.RestrictedExecutor(exact_artifact_snapshots=True)
        self.deployment = self.executor.deploy(_source())
        self.assertEqual(self.invoke(), 21)

    def invoke(self):
        return self.executor.run(self.deployment, PURE_CALL, 4, policy=PURE_POLICY)

    def assert_rejected_before_vm(self):
        with patch.object(machine, "run") as vm:
            with self.assertRaises(AdmissionRejected):
                self.invoke()
            vm.assert_not_called()

    def test_live_session_and_generation_bindings(self):
        for executor in (self.executor, restricted.RestrictedExecutor()):
            deployment = (self.deployment if executor is self.executor
                          else executor.deploy(_source()))

            def invoke():
                return executor.run(deployment, PURE_CALL, 4, policy=PURE_POLICY)

            self.assertEqual(invoke(), 21)
            generations = deployment._session._chain._sets
            with (
                patch.dict(generations, {2: generations[1]}),
                _changed_field(deployment, "compiler_generation", 2),
                _changed_field(deployment._target, "compiler_generation", 2),
                patch.object(machine, "run") as vm,
            ):
                with self.assertRaises(AdmissionRejected):
                    invoke()
                vm.assert_not_called()
            self.assertEqual(invoke(), 21)
            for obj, field, value in (
                (deployment._session, "target_runtime", None),
                (deployment, "compiler_generation", True),
                (deployment, "compiler_generation", 1.0),
                (deployment._target, "compiler_generation", True),
                (deployment._target, "compiler_generation", 1.0),
            ):
                with self.subTest(field=field, value=value):
                    with _changed_field(obj, field, value), patch.object(machine, "run") as vm:
                        with self.assertRaises(AdmissionRejected):
                            invoke()
                        vm.assert_not_called()
                    self.assertEqual(invoke(), 21)

    def test_warm_metadata_identity_and_chunk_mutations_reject_and_recover(self):
        proof, = self.executor._proofs[self.deployment].values()
        artifact = proof.root_artifact
        nested = next(
            operand
            for instruction in artifact.chunk
            for operand in instruction[1:]
            if type(operand) is EntityID
        )
        self.assertTrue(all(nested is not key[0] for key in self.deployment.artifacts))
        for obj, field, altered in (
            (nested, "value", f"{nested.value}.changed"),
            (artifact, "produced_by", True),
            (artifact, "chunk", tuple(list(artifact.chunk))),
        ):
            with self.subTest(field=field):
                self.assertIsNot(getattr(obj, field), altered)
                with _changed_field(obj, field, altered):
                    self.assert_rejected_before_vm()
                self.assertEqual(self.invoke(), 21)

    def test_unrelated_artifact_replacement_rejects_and_restores(self):
        proof, = self.executor._proofs[self.deployment].values()
        backing = self.deployment._artifact_set._artifacts
        key = next(key for key in backing if key not in proof.permitted)
        original = backing[key]
        try:
            backing[key] = replace(original)
            self.assert_rejected_before_vm()
        finally:
            backing[key] = original
        self.assertEqual(self.invoke(), 21)

    def test_malformed_binding_id_rejects_before_vm_and_recovers(self):
        identifier, _ = next(iter(self.deployment.artifacts))
        for variant, payload in (("unhashable", []), ("missing", _MISSING)):
            with self.subTest(payload=variant):
                with _changed_field(identifier, "value", payload):
                    self.assert_rejected_before_vm()
                self.assertEqual(self.invoke(), 21)

    def test_node_metadata_is_rechecked_after_vm_entry(self):
        nested = next(
            artifact for artifact in self.deployment.artifacts.values()
            if artifact.owner == PURE and artifact.chunk[0][0] == "LIT"
        )
        original_run = machine.run
        original_open = restricted._PinnedResolver.for_version
        opened = []

        def observe(resolver, version, entity, owner):
            opened.append(entity)
            return original_open(resolver, version, entity, owner)

        def mutate_after_dispatch(*args, **kwargs):
            with _changed_field(nested, "produced_by", True):
                return original_run(*args, **kwargs)

        with (
            patch.object(machine, "run", mutate_after_dispatch),
            patch.object(restricted._PinnedResolver, "for_version", observe),
            self.assertRaises(AdmissionRejected),
        ):
            self.invoke()
        self.assertIn(nested.entity, opened)
        self.assertEqual(self.invoke(), 21)

    def test_unsupported_admitted_literal_uses_original_verifier(self):
        proof, = self.executor._proofs[self.deployment].values()
        supported = proof.root_artifact
        unsupported = next(
            artifact for artifact in self.deployment.artifacts.values()
            if artifact.owner == _LITERAL
        )
        self.assertIs(type(unsupported.chunk[0][1]), CanonicalNode)
        mutable_literal = replace(
            unsupported, chunk=(("LIT", [1, 2]), ("END",)),
        )
        self.assertIsNone(restricted._ArtifactSnapshot.capture(mutable_literal))

        expected = {"items": [1, 2]}

        def invoke_literal():
            return self.executor.run(self.deployment, _LITERAL, policy=PURE_POLICY)

        self.assertEqual(invoke_literal(), expected)
        original = Artifact.verify
        verified = []

        def observe(artifact):
            verified.append(artifact)
            return original(artifact)

        with patch.object(Artifact, "verify", observe):
            self.assertEqual(invoke_literal(), expected)
        self.assertFalse(any(artifact is supported for artifact in verified))
        self.assertEqual(sum(artifact is unsupported for artifact in verified), 2)

    def test_wrong_owner_and_invalidation_reject_before_vm(self):
        other = restricted.RestrictedExecutor(exact_artifact_snapshots=True)
        with patch.object(machine, "run") as vm:
            with self.assertRaises(AdmissionRejected):
                other.run(self.deployment, PURE_CALL, 4, policy=PURE_POLICY)
            vm.assert_not_called()
        self.executor.invalidate(self.deployment)
        self.assert_rejected_before_vm()

    def test_capture_does_not_retain_deployment_or_artifacts(self):
        proof, = self.executor._proofs[self.deployment].values()
        references = tuple(ref(obj) for obj in (
            self.deployment, proof, proof.root_artifact, proof.version,
        ))
        del proof, self.deployment
        gc.collect()
        self.assertEqual(len(self.executor._proofs), 0)
        self.assertEqual(len(self.executor._issued), 0)
        self.assertTrue(all(reference() is None for reference in references))


class ExactArtifactSnapshotAdmissionTests(unittest.TestCase):
    def test_key_changed_between_authentication_and_capture(self):
        executor = restricted.RestrictedExecutor(exact_artifact_snapshots=True)
        authenticate = executor._authenticate
        with ExitStack() as edits:
            def change_key(*args, **kwargs):
                artifacts = authenticate(*args, **kwargs)
                entity, _ = tuple(artifacts)[-1]
                edits.enter_context(_changed_field(entity, "value", "changed.after.admission"))
                return artifacts

            with (
                patch.object(executor, "_authenticate", change_key),
                self.assertRaises(AdmissionRejected),
            ):
                executor.deploy(_source())
        self.assertEqual(len(executor._issued), 0)
        recovered = executor.deploy(_source())
        self.assertEqual(executor.run(recovered, PURE_CALL, 4, policy=PURE_POLICY), 21)

    def test_capture_cannot_refresh_an_authenticated_binding(self):
        executor = restricted.RestrictedExecutor(exact_artifact_snapshots=True)
        authenticate = executor._authenticate
        capture = restricted._ArtifactSnapshot.capture
        authenticated = []
        changed = []

        def remember_authentication(*args, **kwargs):
            artifacts = authenticate(*args, **kwargs)
            authenticated.extend(artifacts.values())
            return artifacts

        with ExitStack() as edits:
            def mutate_later_artifact(artifact):
                if not changed:
                    self.assertIs(artifact, authenticated[0])
                    later = authenticated[-1]
                    self.assertIsNot(later, artifact)
                    chunk = (("LIT", -7), ("END",))
                    identity = artifact_id(
                        later.domain, later.generation, later.produced_by,
                        later.state_id, later.entity, later.version,
                        later.owner, chunk, later.reused_from,
                    )
                    edits.enter_context(_changed_field(later, "chunk", chunk))
                    edits.enter_context(_changed_field(later, "artifact_id", identity))
                    later.verify()
                    changed.append(later)
                return capture(artifact)

            with (
                patch.object(executor, "_authenticate", remember_authentication),
                patch.object(restricted._ArtifactSnapshot, "capture", mutate_later_artifact),
                self.assertRaises(AdmissionRejected),
            ):
                executor.deploy(_source())
        self.assertEqual(len(changed), 1)
        self.assertEqual(len(executor._issued), 0)
        recovered = executor.deploy(_source())
        self.assertEqual(executor.run(recovered, PURE_CALL, 4, policy=PURE_POLICY), 21)


if __name__ == "__main__":
    unittest.main()
