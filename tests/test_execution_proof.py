"""GH-123 production proof lifetime and VM opening regressions."""

import gc
import unittest
from dataclasses import FrozenInstanceError, replace
from unittest.mock import patch
from weakref import ref

from shear import EntityID, machine
from shear.hosted_bootstrap import AdmissionRejected, restricted
from shear.hosted_bootstrap.artifacts import Artifact
from tests.test_restricted_execution import (
    PRED, PURE, PURE_CALL, PURE_POLICY, READ, READ_POLICY, evaluator_source,
)


class ExecutionProofTests(unittest.TestCase):
    def setUp(self):
        self.executor = restricted.RestrictedExecutor()
        self.deployment = self.executor.deploy(
            evaluator_source(), compiler_generation=1,
        )

    def invoke(self):
        return self.executor.run(self.deployment, PURE_CALL, 4, policy=PURE_POLICY)

    def test_preflight_is_scoped_to_each_entry_and_policy(self):
        def run(entry, policy, *args):
            return self.executor.run(self.deployment, entry, *args, policy=policy)

        with patch.object(restricted, "preflight", wraps=restricted.preflight) as check:
            for _ in range(2):
                self.assertEqual(self.invoke(), 21)
                self.assertEqual(run(PURE_CALL, READ_POLICY, 4), 21)
                self.assertEqual(run(READ, READ_POLICY), 7)
            with patch.object(machine, "run") as vm:
                for _ in range(2):
                    with self.assertRaises(AdmissionRejected):
                        run(READ, PURE_POLICY)
                vm.assert_not_called()
            self.assertEqual(run(READ, READ_POLICY), 7)
        self.assertEqual([call.args[2:] for call in check.call_args_list], [
            (PURE_CALL, PURE_POLICY), (PURE_CALL, READ_POLICY),
            (READ, READ_POLICY), (READ, PURE_POLICY), (READ, PURE_POLICY),
        ])

    def test_changed_verifier_cannot_publish_or_retain_deployment(self):
        original = restricted.preflight

        def change_during_preflight(*args):
            restricted.preflight = original
            return original(*args)

        with (
            patch.object(restricted, "preflight", change_during_preflight),
            patch.object(machine, "run") as vm,
        ):
            with self.assertRaises(AdmissionRejected):
                self.invoke()
            vm.assert_not_called()
        self.assertNotIn(self.deployment, self.executor._proofs)

        def observing_verifier(*args, deployment=self.deployment):
            self.assertIs(args[1], deployment.artifacts)
            return original(*args)

        with patch.object(restricted, "preflight", observing_verifier):
            self.assertEqual(self.invoke(), 21)
        weak = ref(self.deployment)
        del observing_verifier, self.deployment
        gc.collect()
        self.assertIsNone(weak())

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

    def test_openings_ignore_decoded_memos_after_issuance(self):
        original = machine.run
        value = self.deployment._target.state.values[PURE]
        definition = restricted._definition_of(value)

        def poison(*args, **kwargs):
            object.__setattr__(value, "_definition", None)
            return original(*args, **kwargs)

        try:
            with patch.object(machine, "run", poison):
                self.assertEqual(self.invoke(), 21)
        finally:
            object.__setattr__(value, "_definition", definition)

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

    def issued(self):
        """A proof, and what it was made from."""

        issue, calls = restricted.issue_execution_proof, []

        def observe(**kwargs):
            calls.append((issue(**kwargs), kwargs))
            return calls[-1][0]

        with patch.object(restricted, "issue_execution_proof", observe):
            self.invoke()

        return calls[0]

    def test_a_proof_cannot_change_and_is_equal_only_to_itself(self):
        proof, _ = self.issued()
        self.assertNotEqual(proof, replace(proof))

        with self.assertRaises(FrozenInstanceError):
            proof.entry = PURE

    def test_an_artifact_of_an_unknown_node_is_refused(self):
        _, made_from = self.issued()
        artifacts = made_from["artifacts"]
        (_, version), artifact = next(iter(artifacts.items()))
        unknown = {**artifacts, (EntityID("nobody"), version): artifact}

        with self.assertRaisesRegex(AdmissionRejected, "binding differs"):
            restricted.issue_execution_proof(**{**made_from, "artifacts": unknown})

    def test_an_artifact_of_another_function_is_refused_as_the_entry(self):
        proof, made_from = self.issued()
        key = proof.root, proof.root_version
        other = replace(proof.root_artifact, owner=PURE)

        with patch.object(Artifact, "verify"), self.assertRaisesRegex(AdmissionRejected, "no authenticated artifact"):
            restricted.issue_execution_proof(**{**made_from, "artifacts": {**made_from["artifacts"], key: other}})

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

    def test_failure_trace_keeps_authenticated_root_during_substitution(self):
        registry = self.executor.registry({"policy": (self.deployment, PRED)})
        registry._evaluate("policy", 3)
        proof, = self.executor._proofs[self.deployment].values()
        root = proof.root_artifact
        original_id = root.artifact_id
        run = machine.run

        def substitute(*args, **kwargs):
            object.__setattr__(root, "artifact_id", "invalid")
            return run(*args, **kwargs)

        try:
            with (
                registry.operation_scope(self.deployment.source_state_id, "write"),
                patch.object(machine, "run", substitute),
                self.assertRaises(AdmissionRejected),
            ):
                registry._evaluate("policy", 3)
        finally:
            object.__setattr__(root, "artifact_id", original_id)
        events = self.executor.trace()[-2:]
        self.assertIn("write: External(policy)", events[-1].detail)
        self.assertEqual([event.artifact_id for event in events], [original_id] * 2)
        registry._evaluate("policy", 3)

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

    def test_warm_binding_changes_reject_before_vm_and_recover(self):
        self.assertEqual(self.invoke(), 21)
        deployment = self.deployment
        runtime = deployment._target.runtime
        proof, = self.executor._proofs[deployment].values()
        other = next(
            artifact for key, artifact in deployment.artifacts.items()
            if key not in proof.permitted
        )
        generation = deployment._session._chain._sets[1]
        cases = (
            (runtime, "_active", type(runtime.active)(runtime.active.state, {})),
            (deployment, "_owner", object()),
            (other, "chunk", tuple(list(other.chunk))),
        )
        for obj, field, replacement in cases:
            with self.subTest(field=field):
                original = getattr(obj, field)
                self.assertIsNot(original, replacement)
                try:
                    object.__setattr__(obj, field, replacement)
                    with patch.object(machine, "run") as vm:
                        with self.assertRaises(AdmissionRejected):
                            self.invoke()
                        vm.assert_not_called()
                finally:
                    object.__setattr__(obj, field, original)
                self.assertEqual(self.invoke(), 21)

        chain = deployment._session._chain
        try:
            chain._sets[1] = deployment._artifact_set
            with patch.object(machine, "run") as vm:
                with self.assertRaises(AdmissionRejected):
                    self.invoke()
                vm.assert_not_called()
        finally:
            chain._sets[1] = generation
        self.assertEqual(self.invoke(), 21)

    def test_code_opening_rechecks_live_generation(self):
        original = restricted._PinnedResolver.for_version
        count = 0

        def revoke(resolver, version, entity, owner):
            nonlocal count
            count += 1
            if count == 2:
                self.deployment._session._chain._sets[1].invalidate()
            return original(resolver, version, entity, owner)

        with patch.object(restricted._PinnedResolver, "for_version", revoke):
            with self.assertRaises(AdmissionRejected):
                self.invoke()
        self.assertEqual(count, 2)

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


class ExternalResumptionTests(unittest.TestCase):
    def test_callback_revocation_blocks_warm_resume_without_replay(self):
        from shear import ConstraintResult, External
        from tests import constraint_functions_complete_candidate as candidate

        constraint = External("revoke")
        prepare = candidate._private_dynamic_preparation
        self.addCleanup(prepare.cache_clear)
        executor, deployment, _ = prepare(
            constraint, 1, candidate._PRIVATE_COMPILER_GENERATION,
            candidate._PRIVATE_SEMANTIC_AUTHORITY,
        )
        calls = []

        def callback(subject):
            calls.append(subject)
            if len(calls) == 2:
                executor.invalidate(deployment)
            return ConstraintResult.SATISFIED

        def evaluate():
            return candidate._run_external_continuation(
                constraint, 5, 1, {"revoke": callback},
            ).outcome

        self.assertEqual(evaluate(), "satisfied")
        with patch.object(machine, "run", wraps=machine.run) as vm:
            with self.assertRaises(AdmissionRejected):
                evaluate()
            self.assertEqual(vm.call_count, 1)
        self.assertEqual(calls, [5, 5])


if __name__ == "__main__":
    unittest.main()
