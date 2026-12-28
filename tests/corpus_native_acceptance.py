"""GH-238 frozen check. Run with python3 -B -m tests.corpus_native_acceptance."""

import unittest

from tests import a3_native_acceptance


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
        a3_emitter, corpus_emitter = evidence["comparison_emitters"]
        self.assertTrue(a3_emitter)
        self.assertEqual(a3_emitter, corpus_emitter)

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
        self.assertTrue(binding["node"].endswith(".4"))
        self.assertEqual(binding["native_entries"], 0)
        self.assertNotEqual(binding["expected_artifact_id"], binding["observed_artifact_id"])
        for refusal in (capacity, binding):
            self.assertExact(refusal["retry"], 5)
            self.assertEqual(refusal["before"], refusal["after"])
            self.assertEqual(refusal["before"], refusal["after_retry"])
            self.assertEqual(refusal["remaining_attempt_resources"], ())
            self.assertEqual(refusal["remaining_retry_resources"], ())
            self.assertEqual(refusal["retry_executable"], evidence["corpus_executables"][0])


if __name__ == "__main__":
    unittest.main()
