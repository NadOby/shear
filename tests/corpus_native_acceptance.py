"""GH-238 frozen check. Run with python3 -B -m tests.corpus_native_acceptance."""

import unittest

from tests import a3_native_acceptance


A3_NODES = tuple(f"gh66_target/0.{index}" for index in range(14))
CORPUS_NODES = tuple(f"max_of_two/0.{index}" for index in range(6))
SNAPSHOT_FIELDS = {
    "sessions", "loaded_versions", "active_versions", "holds", "cells",
    "production", "artifact_ids", "admission_validity",
}


class CorpusNativeAcceptance(a3_native_acceptance.A3NativeAcceptance):
    def test_native_replay(self):
        from experiments.corpus_native import replay

        evidence = replay()
        quote = ("quote", (7, ("unquote", ("arg", "x"))))
        a3 = (quote, 9223372036854775808, False)
        for key in ("hosted", "native"):
            self.assertExact(evidence[key], (a3, 5, 5, -2))
        self.assertExact(evidence["inputs"], ((7,), (3, 5), (5, 3), (-2, -7)))
        self.assertExact(evidence["corpus_branches"], (True, False, False))
        self.assertEqual(len(set(evidence["corpus_executables"])), 1)
        self.assertEqual(len(evidence["corpus_executables"]), 3)
        a3_admission, corpus_admission = evidence["target_admissions"]
        for admission, nodes in ((a3_admission, A3_NODES), (corpus_admission, CORPUS_NODES)):
            self.assertEqual(set(admission), set(nodes))
            self.assertEqual(len(set(admission.values())), len(nodes))
            for identity in admission.values():
                self.assertRegex(identity, r"^[0-9a-f]{64}$")

        a3_execution, corpus_execution = evidence["comparison_executions"]
        a3_emitters, corpus_emitters = evidence["emitter_admissions"]
        for execution, node, target, emitters in (
            (a3_execution, A3_NODES[9], a3_admission, a3_emitters),
            (corpus_execution, CORPUS_NODES[1], corpus_admission, corpus_emitters),
        ):
            self.assertEqual(execution["source_node"], node)
            self.assertEqual(execution["source_artifact_id"], target[node])
            self.assertIs(execution["completed"], True)
            entity, version = execution["emitter"]
            self.assertTrue(entity)
            self.assertTrue(version)
            self.assertRegex(execution["emitter_artifact_id"], r"^[0-9a-f]{64}$")
            self.assertEqual(execution["emitter_artifact_id"], emitters[entity, version])
        self.assertExact(a3_execution["emitter"], corpus_execution["emitter"])

        a3_mutant, corpus_mutant = evidence["mutants"]
        self.assertExact(a3_mutant["value"], (quote, 9223372036854775808, True))
        self.assertExact(corpus_mutant["value"], 3)
        self.assertExact(a3_mutant["input"], (7,))
        self.assertExact(corpus_mutant["input"], (3, 5))
        self.assertEqual(a3_mutant["position"], "$[2]")
        self.assertEqual(corpus_mutant["position"], "$")
        for mutant in (a3_mutant, corpus_mutant):
            self.assertIs(mutant["verified"], True)

        capacity = evidence["capacity_refusal"]
        self.assertEqual(capacity["stage"], "result-capacity")
        self.assertExact(capacity["input"], (3, 5))
        self.assertExact(capacity["required"], 17)
        self.assertExact(capacity["available"], 16)
        self.assertIs(capacity["guards_intact"], True)
        self.assertIsNone(capacity["accepted_result"])

        binding = evidence["binding_refusal"]
        self.assertEqual(binding["stage"], "pre-native-binding")
        self.assertEqual(binding["node"], CORPUS_NODES[4])
        self.assertEqual(binding["substitute_node"], CORPUS_NODES[5])
        self.assertEqual(binding["expected_artifact_id"], corpus_admission[CORPUS_NODES[4]])
        self.assertEqual(binding["observed_artifact_id"], corpus_admission[CORPUS_NODES[5]])
        self.assertExact(binding["native_entries"], 0)

        original = evidence["corpus_snapshot"]
        self.assertEqual(set(original), SNAPSHOT_FIELDS)
        self.assertEqual(set(original["sessions"]), {"target", "emitter"})
        for field in ("loaded_versions", "active_versions", "production", "artifact_ids"):
            self.assertEqual(set(original[field]), set(original["sessions"]))
            for records in original[field].values():
                self.assertTrue(records)
        for field in ("holds", "cells"):
            self.assertEqual(set(original[field]), set(original["sessions"]))
        self.assertEqual(original["artifact_ids"], {
            "target": corpus_admission, "emitter": corpus_emitters,
        })
        self.assertExact(original["admission_validity"]["target"], True)
        self.assertExact(original["admission_validity"]["emitter"], True)

        for refusal in (capacity, binding):
            self.assertExact(refusal["input"], (3, 5))
            self.assertExact(refusal["retry_input"], (3, 5))
            self.assertExact(refusal["retry"], 5)
            for stage in ("before", "after", "after_retry"):
                snapshot = refusal[stage]
                self.assertEqual(snapshot, original)
                for role, session in original["sessions"].items():
                    self.assertIsNotNone(session)
                    self.assertIs(snapshot["sessions"][role], session)
            self.assertEqual(set(refusal["retry_sessions"]), set(original["sessions"]))
            for role, session in original["sessions"].items():
                self.assertIs(refusal["retry_sessions"][role], session)
            self.assertEqual(refusal["remaining_attempt_resources"], ())
            self.assertEqual(refusal["remaining_retry_resources"], ())
            self.assertEqual(refusal["retry_executable"], evidence["corpus_executables"][0])


if __name__ == "__main__":
    unittest.main()
