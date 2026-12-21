"""GH-123 production proof lifetime and VM opening regressions."""

import gc
import unittest
from unittest.mock import patch
from weakref import ref

from shear import machine
from shear.hosted_bootstrap import AdmissionRejected, restricted
from tests.test_restricted_execution import (
    PRED, PURE, PURE_CALL, PURE_POLICY, evaluator_source,
)


class ExecutionProofTests(unittest.TestCase):
    def setUp(self):
        self.executor = restricted.RestrictedExecutor()
        self.deployment = self.executor.deploy(
            evaluator_source(), compiler_generation=1,
        )

    def invoke(self):
        return self.executor.run(self.deployment, PURE_CALL, 4, policy=PURE_POLICY)

    def test_vm_opens_only_proved_definitions(self):
        opened = []
        original = machine._definition_for

        def observe(version, entity, value):
            definition = original(version, entity, value)
            proof, = self.executor._proofs[self.deployment].values()
            self.assertIs(definition, proof.definitions[entity])
            opened.append(entity)
            return definition

        with patch.object(machine, "_definition_for", observe):
            self.assertEqual(self.invoke(), 21)
        self.assertEqual(opened, [PURE_CALL, PURE])

    def test_generation_revoked_before_nested_definition(self):
        original = machine._definition_for

        def revoke(version, entity, value):
            if entity == PURE:
                self.deployment._session._chain._sets[1].invalidate()
            return original(version, entity, value)

        with patch.object(machine, "_definition_for", revoke):
            with self.assertRaises(AdmissionRejected):
                self.invoke()
        with patch.object(machine, "run") as vm:
            with self.assertRaises(AdmissionRejected):
                self.invoke()
            vm.assert_not_called()

    def test_revocation_during_issuance_cannot_publish(self):
        issue = restricted.issue_execution_proof

        def revoke(**kwargs):
            proof = issue(**kwargs)
            self.executor.invalidate(self.deployment)
            return proof

        with patch.object(restricted, "issue_execution_proof", revoke):
            with self.assertRaises(AdmissionRejected):
                self.invoke()
        self.assertNotIn(self.deployment, self.executor._proofs)

    def test_operation_uses_proof_even_if_entry_memo_changes(self):
        registry = self.executor.registry({"policy": (self.deployment, PRED)})
        value = self.deployment._target.state.values[PRED]
        original = machine.run
        definition = restricted._definition_of(value)

        def poison_after_vm(*args, **kwargs):
            result = original(*args, **kwargs)
            object.__setattr__(value, "_definition", None)
            return result

        try:
            with registry.operation_scope(self.deployment.source_state_id, "write"):
                with patch.object(machine, "run", poison_after_vm):
                    registry._evaluate("policy", 3)
        finally:
            object.__setattr__(value, "_definition", definition)
        proof, = self.executor._proofs[self.deployment].values()
        event = self.executor.trace()[-1]
        self.assertIn("write: External(policy)", event.detail)
        self.assertEqual(event.artifact_id, proof.root_artifact.artifact_id)

    def test_trace_failures_do_not_mask_primary_host_failure(self):
        registry = self.executor.registry({"policy": (self.deployment, PRED)})
        failure = AdmissionRejected("primary failure")
        with (
            registry.operation_scope(self.deployment.source_state_id, "write"),
            patch.object(machine, "run", side_effect=failure),
            patch.object(self.executor._trace, "emit", side_effect=ValueError),
            self.assertRaises(AdmissionRejected) as caught,
        ):
            registry._evaluate("policy", 3)
        self.assertIs(caught.exception, failure)

    def test_cache_releases_last_owner(self):
        self.assertEqual(self.invoke(), 21)
        proof, = self.executor._proofs[self.deployment].values()
        refs = [ref(obj) for obj in (
            self.deployment, proof, proof.root_artifact, proof.version,
        )]
        del proof, self.deployment
        gc.collect()
        self.assertEqual(len(self.executor._proofs), 0)
        self.assertEqual(len(self.executor._issued), 0)
        for weak in refs:
            self.assertIsNone(weak())


if __name__ == "__main__":
    unittest.main()
