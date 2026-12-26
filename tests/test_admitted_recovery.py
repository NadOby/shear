"""Compare reference and admitted failure and recovery observations."""

import unittest
from functools import partial

from shear import ActivationRejected, CellDeclaration, EntityID, IntRange, Runtime
from shear.hosted_bootstrap import HostedSession
from shear.lang import Function, LanguageError, define, links, run
from shear.transforms import transform_with_mapping
from tests.live_support import admitted_run
from tests.test_closures import APPLY, CELL, MAKE, loaded, make_adder_body
from tests.test_error_handling import F, G, node
from tests.test_language_trials import COUNTER, DRY_INCREMENT, runtime_for, with_function


def admitted(runtime):
    session = HostedSession(runtime)
    session.prepare(compiler_generation=1)
    return partial(admitted_run, session)


class RecoveryTests(unittest.TestCase):
    def compare(self, scenario):
        reference = scenario(lambda runtime: partial(run, runtime))
        self.assertEqual(scenario(admitted), reference)

    def test_errors(self):
        self.compare(self.errors)

    def errors(self, prepare):
        bad = EntityID("bad")
        raiser = EntityID("raiser")
        runtime = Runtime(loaded({
            F: Function((), ("catch", ("call", "g", ("lit", 1), ("lit", 2)))),
            EntityID("f.links"): links(F, g=G),
            G: Function(("x",), ("arg", "x")),
            bad: Function((), ("catch", ("lit", 1), ("a", "a"))),
            raiser: Function(("kind",), ("catch", ("raise", ("arg", "kind"), ("lit", ())))),
        }))
        execute = prepare(runtime)
        state = runtime.active.state
        arity = execute(F)
        self.assertEqual(arity, ("failed", (
            "language", "arity", (("expected", 1), ("function", G), ("got", 2)),
            (F, node(runtime, F, "call")),
        )))
        with self.assertRaises(LanguageError) as failure:
            execute(bad)
        self.assertEqual(failure.exception.error[:2], ("language", "invalid_code"))
        empty = execute(raiser, "")
        self.assertEqual(empty[1][:2], ("language", "malformed"))
        self.assertEqual(runtime.active.state, state)
        retry = execute(raiser, "again")
        self.assertEqual(retry[1][:2], ("program", "again"))
        return arity, failure.exception.error, empty, retry

    def test_targets(self):
        self.compare(self.targets)

    def targets(self, prepare):
        state = loaded({
            MAKE: Function(("n",), make_adder_body()),
            F: Function(("x",), ("arg", "x")),
            CELL: CellDeclaration(IntRange(0, 10), 0),
            APPLY: Function(("target",), (
                "apply", ("arg", "target"),
                ("seq", ("write", "cell", ("lit", 7)), ("lit", 4)),
            )),
            EntityID("apply.links"): links(APPLY, cell=CELL),
        })
        runtime = Runtime(state)
        execute = prepare(runtime)
        closure = execute(MAKE, 3)
        renamed = EntityID("renamed")
        mapping = {entity: entity for entity in state.values}
        mapping[F] = renamed
        runtime.activate(transform_with_mapping(
            state, {renamed: state.values[F].content}, mapping,
        ))
        runtime.activate(define(runtime.active.state, {
            MAKE: Function(("n",), ("lit", 0)),
        }))

        # Host activation invalidates the previously prepared session.
        execute = prepare(runtime)
        errors = []
        for target in (F, closure):
            with self.subTest(target=target):
                runtime.write(CELL, 0)
                with self.assertRaises(LanguageError) as failure:
                    execute(APPLY, target)
                errors.append(failure.exception.error)
                self.assertEqual(runtime.read(CELL), 7)
                self.assertEqual(execute(APPLY, renamed), 4)
        return errors

    def test_trial(self):
        self.compare(self.trial)

    def trial(self, prepare):
        runtime = runtime_for(with_function(
            "outer", ("trial", ("call", "inner")), inner=DRY_INCREMENT,
        ))
        execute = prepare(runtime)
        state = runtime.active.state
        with self.assertRaises(ActivationRejected) as failure:
            execute(EntityID("outer"), may_activate=True)
        denial = failure.exception.error

        self.assertEqual(runtime.read(COUNTER), 0)
        self.assertEqual(runtime.active.state, state)

        self.assertEqual(execute(DRY_INCREMENT, may_activate=True), 1)
        with self.assertRaises(ActivationRejected) as failure:
            execute(DRY_INCREMENT)
        self.assertEqual(runtime.read(COUNTER), 0)
        self.assertEqual(runtime.active.state, state)
        return denial, failure.exception.error


if __name__ == "__main__":
    unittest.main()
