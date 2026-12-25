"""Opt-in integration checks for the GH-123 specialization scope."""

import unittest
from unittest.mock import patch

from shear import (
    CellDeclaration, ConstraintResult, EntityID, EvaluationContext, Evaluator, External, IntRange, Not,
    IsKind, Relation, RelationConstraintRejected, Role, canonicalize, machine,
)
from shear.examples._support import program
from shear.hosted_bootstrap import AdmissionRejected
from tests import constraint_functions_complete_candidate as candidate
from tests.constraint_function_acceptance import CandidateInput
from tests.constraint_functions_complete_acceptance import (
    EvaluatorMachineFault, candidate_execution_guard,
)
from tests.constraint_functions_specialized_source import ENTRY, entities


INT = ("is_kind", "int")
RANGE = ("int_range", 0, 10)
PAIR = ("all_of", INT, RANGE)


def _semantic(expression=PAIR, subject=5, budget=3, registrations=()):
    return candidate.semantic(
        CandidateInput(expression, subject, budget, registrations),
    ).outcome


class SpecializedScopeChecks(unittest.TestCase):
    def test_explicit_trial_context_keeps_vm_admission(self):
        cell = EntityID("trial.cell")
        state = program({cell: CellDeclaration(IsKind("int"), 5)})
        empty = program({})
        with candidate.specialization_scope():
            runtime = candidate.open_corpus_runtime(empty, EvaluationContext())
            with candidate_execution_guard({ENTRY}) as opened:
                isolated = runtime.trial(empty, context=EvaluationContext())
                trial = isolated.trial(state, context=EvaluationContext(budget=1))
                self.assertEqual(trial.context.budget, 1)
                trial.write(cell, 6)
                self.assertEqual(trial.read(cell), 6)
                self.assertEqual(len(opened), 2)
                self.assertIs(runtime.active.state, empty)

    def test_callback_lookup_waits_for_vm_request(self):
        failure = RuntimeError("callback lookup")

        class FailingLookup(Evaluator):
            @property
            def evaluate(self):
                raise failure

        ctx = EvaluationContext({"policy": FailingLookup(lambda _: ConstraintResult.SATISFIED)})
        cell = EntityID("callback.cell")
        with candidate.specialization_scope():
            plain = program({cell: CellDeclaration(IsKind("int"), 5)})
            self.assertEqual(candidate.open_corpus_runtime(plain, ctx).read(cell), 5)
            requested = program({cell: CellDeclaration(External("policy"), 5)})
            with self.assertRaises(RuntimeError) as caught:
                candidate.open_corpus_runtime(requested, ctx)
            self.assertIs(caught.exception, failure)

    def test_callback_lookup_failure_escapes_language_catch(self):
        from shear import CellContentRejected
        from shear.lang import run
        from tests.constraint_functions_boundary_adapter import _make_state

        failure = CellContentRejected(EntityID("c"), ConstraintResult.VIOLATED, "host")
        enabled = False

        class Delayed(Evaluator):
            @property
            def evaluate(self):
                if enabled:
                    raise failure
                return super().evaluate

        ctx = EvaluationContext({"p": Delayed(lambda _: ConstraintResult.SATISFIED)})
        state = _make_state(
            (("cell", "c", ("external", "p"), 0),), catcher=("catch", "c", 5),
        )
        with candidate.specialization_scope():
            runtime = candidate.open_corpus_runtime(state, ctx)
            enabled = True
            with self.assertRaises(CellContentRejected) as caught:
                run(runtime, EntityID("boundary.run_catch"))
            self.assertIs(caught.exception, failure)
            self.assertEqual(runtime.read(EntityID("c")), 0)
            enabled = False
            runtime.write(EntityID("c"), 5)
            self.assertEqual(runtime.read(EntityID("c")), 5)

    def test_normalized_constraint_reuses_deployment(self):
        with (
            candidate.specialization_scope() as cache,
            candidate_execution_guard({ENTRY}) as opened,
        ):
            self.assertEqual(_semantic(), "satisfied")
            self.assertEqual(len(cache), 1)
            issued = next(iter(cache.values()))
            self.assertEqual(_semantic(subject=11), "violated")
            self.assertEqual(_semantic(budget=2), "unknown")
            self.assertEqual(
                _semantic(("all_of", RANGE, INT, RANGE)), "satisfied",
            )
            self.assertEqual(len(cache), 1)
            self.assertIs(next(iter(cache.values())), issued)
            self.assertEqual(len(opened), 4)
            self.assertEqual(
                {record[0] for record in opened}, {issued[1].source_state_id},
            )

    def test_flat_fold_budget_across_links(self):
        leaves = tuple(("int_range", i, None) for i in range(17))
        self._check_fold(leaves)

    def test_bounded_range_table_budget_and_order(self):
        leaves = tuple(("int_range", i, i + 20) for i in range(17))
        self._check_fold((*reversed(leaves), leaves[0]))

    def test_range_loop_function_count_is_independent_of_table_length(self):
        from shear.lang import Function

        for operation in ("all_of", "any_of"):
            for count in (9, 255):
                leaves = tuple(("int_range", i, i + 20) for i in range(count))
                source = entities(candidate._constraint((operation, *leaves)))
                functions = [item for item in source.values() if isinstance(item, Function)]
                self.assertEqual(len(functions), 2)
                self.assertIn("bounds", next(f for f in functions if f is not source[ENTRY]).params)

    def _check_fold(self, leaves):
        with candidate.specialization_scope() as cache:
            for operation in ("all_of", "any_of"):
                expression = (operation, *leaves)
                constraint = candidate._constraint(expression)
                for subject in (-1, 8, 17, 35, 36, True, "17"):
                    for budget in (0, 1, 8, 9, 10, 16, 17, 18, None):
                        with self.subTest(op=operation, subject=subject, budget=budget):
                            expected = constraint.evaluate(
                                subject, EvaluationContext({}, budget),
                            ).value
                            with candidate_execution_guard({ENTRY}) as opened:
                                self.assertEqual(_semantic(expression, subject, budget), expected)
                            self.assertEqual(len(opened), 1)
            self.assertEqual(len(cache), 2)

    def test_warm_generation_requires_exact_positive_integer(self):
        with candidate.specialization_scope() as cache:
            self.assertEqual(_semantic(INT), "satisfied")
            for generation in (True, 1.0, 0, -1):
                with self.subTest(generation=generation), self.assertRaises(ValueError):
                    candidate._run_scoped_specialized(
                        IsKind("int"), 5, 3, (), generation,
                        candidate._PRIVATE_SEMANTIC_AUTHORITY,
                    )
            self.assertEqual(len(cache), 1)

    def test_capacity_does_not_evict_or_reissue(self):
        with candidate.specialization_scope(max_entries=1) as cache:
            self.assertEqual(_semantic(), "satisfied")
            issued = next(iter(cache.values()))
            with self.assertRaisesRegex(RuntimeError, "capacity"):
                _semantic(INT)
            self.assertEqual(_semantic(subject=11), "violated")
            self.assertIs(next(iter(cache.values())), issued)

    def test_typed_keys_survive_membership_compilation(self):
        shaped = ("__type__", "bytes", "61")
        both = {b"a": 1, shaped: 2}
        expression = ("one_of", (both,))
        with candidate.specialization_scope():
            self.assertEqual(_semantic(expression, both), "satisfied")
            self.assertEqual(_semantic(expression, {b"a": 1}), "violated")
            self.assertEqual(_semantic(expression, {shaped: 2}), "violated")

    def test_negated_leaves_and_short_external_groups(self):
        missing = ("external", "absent")
        known = ("external", "known")
        registrations = (("known", "satisfied"),)
        leaves = (missing, known, *(("int_range", i, i + 10) for i in range(7)))
        expressions = [
            (op, *leaves[:size]) for op in ("all_of", "any_of")
            for size in (1, 2, 8, 9)
        ]
        for leaf in (INT, missing):
            for _ in range(3):
                leaf = ("not", leaf)
                expressions.append(leaf)
        with candidate.specialization_scope():
            for expression in expressions:
                declaration = candidate._constraint(expression)
                for subject in (5, -1, "x"):
                    for budget in (0, 1, 2, 3, 4, 8, 9, 10, None):
                        context = EvaluationContext(
                            {"known": Evaluator(lambda _: ConstraintResult.SATISFIED)},
                            budget,
                        )
                        expected = declaration.evaluate(subject, context).value
                        with self.subTest(expr=expression, subject=subject, budget=budget):
                            self.assertEqual(
                                _semantic(expression, subject, budget, registrations), expected,
                            )

    def test_registered_authorities_partition_the_cache(self):
        expression = ("external", "policy")
        positive = (("policy", "satisfied"),)
        negative = (("policy", "violated"),)
        with (
            candidate.specialization_scope() as cache,
            candidate_execution_guard({ENTRY}) as opened,
        ):
            self.assertEqual(_semantic(expression, registrations=positive), "satisfied")
            self.assertEqual(_semantic(expression, registrations=negative), "violated")
            self.assertEqual(_semantic(expression), "unknown")
            self.assertEqual(
                _semantic(expression, subject=True, budget=1, registrations=positive),
                "satisfied",
            )
            self.assertEqual(len(cache), 3)
            self.assertEqual(len({id(record[1]) for record in cache.values()}), 3)
            self.assertEqual(len(opened), 4)

    def test_malformed_inputs_are_rejected_before_preparation(self):
        with (
            candidate.specialization_scope() as cache,
            candidate_execution_guard({ENTRY}) as opened,
        ):
            malformed = (
                {"expression": ("missing_form",)},
                {"subject": candidate.KindSample("unsupported")},
                {"subject": object()},
                {"budget": True},
                {"budget": -1},
                {"registrations": (("policy", "other"),)},
                {"registrations": (("policy", "satisfied"), ("policy", "violated"))},
            )
            for kwargs in malformed:
                with self.subTest(kwargs=kwargs), self.assertRaises((TypeError, ValueError)):
                    _semantic(**kwargs)
            self.assertEqual(len(cache), 0)
            self.assertEqual(opened, [])

    def test_warm_invocation_uses_machine_result_and_propagates_fault(self):
        with candidate.specialization_scope() as cache:
            self.assertEqual(_semantic(), "satisfied")
            with candidate_execution_guard({ENTRY}, forced="unknown") as opened:
                self.assertEqual(_semantic(), "unknown")
            self.assertEqual(len(opened), 1)
            with (
                candidate_execution_guard({ENTRY}, fault=True) as opened,
                self.assertRaises(EvaluatorMachineFault),
            ):
                _semantic()
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(cache), 1)
            self.assertEqual(_semantic(), "satisfied")

    def test_warm_invalidation_fails_before_machine_entry(self):
        with candidate.specialization_scope() as cache:
            self.assertEqual(_semantic(), "satisfied")
            executor, deployment, entry = next(iter(cache.values()))
            self.assertEqual(entry, ENTRY)
            executor.invalidate(deployment)
            with patch.object(machine, "run") as vm:
                with self.assertRaises(AdmissionRejected):
                    _semantic()
                vm.assert_not_called()
            self.assertEqual(len(cache), 1)

    def test_scope_release_restores_generic_route(self):
        with candidate.specialization_scope() as cache:
            self.assertEqual(_semantic(), "satisfied")
            _, issued, _ = next(iter(cache.values()))
        self.assertEqual(len(cache), 0)
        with candidate_execution_guard({candidate.REGISTERED_ENTRY}) as opened:
            self.assertEqual(_semantic(), "satisfied")
        self.assertTrue(opened)
        with candidate.specialization_scope() as new_cache:
            self.assertEqual(len(new_cache), 0)
            self.assertEqual(_semantic(), "satisfied")
            _, replacement, _ = next(iter(new_cache.values()))
            self.assertIsNot(issued, replacement)

    def test_runtime_initial_admission_and_write_rollback(self):
        cell = EntityID("checked.cell")
        relation = EntityID("checked.relation")
        state = program({
            cell: CellDeclaration(IsKind("int"), 5),
            relation: Relation(
                "checked", {"item": cell}, Role("item", IntRange(0, 10)),
            ),
        })
        with (
            candidate.specialization_scope() as cache,
            candidate_execution_guard({ENTRY}) as opened,
        ):
            runtime = candidate.open_corpus_runtime(state, EvaluationContext())
            self.assertEqual(runtime.read(cell), 5)
            self.assertEqual(len(cache), 2)
            self.assertGreaterEqual(len(opened), 2)
            active = runtime.active
            prior_opens = len(opened)
            with self.assertRaises(RelationConstraintRejected):
                runtime.write(cell, 11)
            self.assertIs(runtime.active, active)
            self.assertEqual(runtime.read(cell), 5)
            self.assertGreater(len(opened), prior_opens)
            runtime.write(cell, 7)
            self.assertEqual(runtime.read(cell), 7)
            self.assertEqual(len(cache), 2)

    def test_scoped_continuation_checks_before_cache_lookup_and_resume(self):
        calls = []
        with candidate.specialization_scope(max_entries=1) as cache:
            with self.assertRaises(TypeError):
                candidate.evaluate_external("policy", object(), 1)
            self.assertEqual(len(cache), 0)
            self.assertEqual(candidate.evaluate_external("policy", 1, 1).outcome, "unknown")
            executor, deployment, _ = next(iter(cache.values()))
            for generation in (True, 1.0, 0, -1):
                with (
                    patch.object(candidate, "_PRIVATE_COMPILER_GENERATION", generation),
                    self.assertRaises(ValueError),
                ):
                    candidate.evaluate_external("policy", 1, 1)
            with self.assertRaisesRegex(RuntimeError, "capacity"):
                _semantic(INT)
            self.assertEqual(len(cache), 1)

            def revoke(subject):
                calls.append(subject)
                executor.invalidate(deployment)
                return ConstraintResult.SATISFIED

            with self.assertRaises(AdmissionRejected):
                candidate.evaluate_external("policy", 2, 1, revoke)
            with self.assertRaises(AdmissionRejected):
                candidate.evaluate_external("policy", 3, 1, revoke)
            self.assertEqual(calls, [2])

    def test_live_leaf_and_nested_programs_keep_distinct_frames(self):
        calls = []

        def observe(subject):
            calls.append(subject)
            return ConstraintResult.SATISFIED

        def nested(budget):
            return candidate._run_external_continuation(
                Not(External("check")), 7, budget, {"check": observe},
            ).outcome

        with candidate.specialization_scope(max_entries=2) as cache:
            self.assertEqual(nested(1), "unknown")
            self.assertEqual(calls, [])
            self.assertEqual(candidate.evaluate_external("check", 7, None, observe).outcome,
                             "satisfied")
            self.assertEqual(nested(2), "violated")
            self.assertEqual(calls, [7, 7])
            self.assertEqual(len(cache), 2)
            self.assertEqual(candidate.evaluate_external("absent", 7, 1).outcome,
                             "unknown")
            with self.assertRaisesRegex(RuntimeError, "capacity"):
                _semantic(INT)
        self.assertFalse(cache)

    def test_dynamic_callbacks_reenter_continuation_and_keep_canonical_subject(self):
        subject = {"payload": [1, True]}
        calls = []

        def observe(value):
            calls.append(value)
            return ConstraintResult.SATISFIED

        with (
            candidate.specialization_scope() as cache,
            candidate_execution_guard({
                candidate.CONTINUATION_START, candidate.CONTINUATION_RESUME,
            }) as opened,
        ):
            self.assertEqual(
                candidate.evaluate_external("dynamic", subject, 0, observe).outcome,
                "unknown",
            )
            self.assertEqual(calls, [])
            self.assertEqual(
                candidate.evaluate_external("dynamic", subject, 1, observe).outcome,
                "satisfied",
            )
            self.assertEqual(calls, [canonicalize(subject)])
            self.assertEqual(
                {record[1] for record in opened},
                {candidate.CONTINUATION_START, candidate.CONTINUATION_RESUME},
            )
            # START and RESUME now share one scope-owned deployment across
            # budgets and names. The global continuation cache stays untouched.
            self.assertEqual(len(cache), 1)
            executor, deployment, entry = next(iter(cache.values()))
            self.assertEqual(entry, candidate.CONTINUATION_START)
            self.assertEqual(
                candidate.evaluate_external("other", 7, 1, observe).outcome, "satisfied",
            )
            self.assertEqual(calls, [canonicalize(subject), 7])
            self.assertEqual(len(cache), 1)
            self.assertIs(next(iter(cache.values()))[1], deployment)
            executor.invalidate(deployment)
            with self.assertRaises(AdmissionRejected):
                candidate.evaluate_external("other", 7, 1, observe)
            self.assertEqual(calls, [canonicalize(subject), 7])
        self.assertEqual(len(cache), 0)


if __name__ == "__main__":
    unittest.main()
