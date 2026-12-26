"""Observations for identity and effects across updates."""

import unittest

from shear import ActivationRejected, EntityID
from shear.lang import run
from tests.test_language_trials import COUNTER, DRY_INCREMENT, runtime_for, with_function


class TrialGrantTests(unittest.TestCase):
    def test_candidate_cannot_start_a_trial_and_grants_expire(self) -> None:
        runtime = runtime_for(with_function(
            "outer", ("trial", ("call", "inner")), inner=DRY_INCREMENT,
        ))
        state = runtime.active.state
        with self.assertRaises(ActivationRejected):
            run(runtime, EntityID("outer"), may_activate=True)

        self.assertEqual(runtime.read(COUNTER), 0)
        self.assertEqual(runtime.active.state, state)

        self.assertEqual(run(runtime, DRY_INCREMENT, may_activate=True), 1)
        with self.assertRaises(ActivationRejected):
            run(runtime, DRY_INCREMENT)
        self.assertEqual(runtime.read(COUNTER), 0)
        self.assertEqual(runtime.active.state, state)
