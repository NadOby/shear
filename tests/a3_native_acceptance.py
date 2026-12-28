"""GH-235 frozen LLVM acceptance. Run with python3 -m tests.a3_native_acceptance."""

import unittest

from experiments.a3 import replay


class A3NativeAcceptance(unittest.TestCase):
    def assertExact(self, actual, expected):
        self.assertIs(type(actual), type(expected))
        if isinstance(expected, tuple):
            self.assertEqual(len(actual), len(expected))
            for item, wanted in zip(actual, expected, strict=True):
                self.assertExact(item, wanted)
        else:
            self.assertEqual(actual, expected)

    def test_native_replay(self):
        evidence = replay()
        quote = ("quote", (7, ("unquote", ("arg", "x"))))
        expected = (quote, 9223372036854775808, False)
        for key in ("hosted", "native", "retry"):
            self.assertExact(evidence[key], expected)
        self.assertExact(evidence["wrapping"], (quote, -9223372036854775808, True))
        self.assertIs(evidence["wrapping_rejected"], True)
        self.assertEqual(len(set(evidence["target_artifact_ids"])), 14)
        self.assertEqual(evidence["retry_artifact_ids"], evidence["target_artifact_ids"])
        refusal = evidence["refusal"]
        self.assertEqual(refusal["stage"], "pre-native-binding")
        self.assertTrue(refusal["node"])
        for key in ("expected_artifact_id", "observed_artifact_id"):
            self.assertIn(refusal[key], evidence["target_artifact_ids"])
        self.assertNotEqual(refusal["expected_artifact_id"], refusal["observed_artifact_id"])
        self.assertEqual(refusal["native_entries"], 0)
        self.assertEqual(evidence["before_refusal"], evidence["after_refusal"])
        self.assertEqual(evidence["remaining_attempt_resources"], ())


if __name__ == "__main__":
    unittest.main()
