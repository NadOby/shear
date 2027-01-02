"""GH-312: the machine written in SHEAR, with types and conditions."""

import re
import unittest
from pathlib import Path
from unittest import mock

from shear import ContractRejected, EntityID, Runtime, State
from shear.examples import vm
from shear.examples._support import program
from shear.lang import LanguageError, function_at, load, run
from shear.relations import relation_of
from shear.syntax import parse, render_program
from shear.syntax.types import read
from tests import test_closure_self_hosting, test_vm
from tests.test_lang import make_state

FILES = Path(__file__).parents[1] / "experiments"
TEXT = (FILES / "machine.sr").read_text()
FUNCTIONS = "vm", "vm_apply", "vm_bind", "vm_capture", "vm_find", "vm_has", "vm_lookup", "vm_run", "vm_trap"


def with_types(state):
    """A loaded state whose machine is the one with types."""
    loaded = load(state)
    if vm.RUN not in loaded.values:
        return loaded
    others = {entity: value for entity, value in loaded.values.items() if re.split("[./]", entity.value)[0] not in FUNCTIONS}
    return State.create({**others, **load(parse(TEXT)).values}, loaded.ownership)


class SameTests(unittest.TestCase):
    def test_the_code_is_that_of_the_machine(self):
        state = load(parse(TEXT))
        types = {EntityID(name) for name in read(state).types}
        bare = State.create({entity: value for entity, value in state.values.items() if entity not in types
                             and getattr(relation_of(value), "kind", None) not in ("type", "signature")})
        self.assertEqual(render_program(bare), render_program(make_state(vm.vm_entities())))

    def test_the_instructions_are_those_of_the_compiler(self):
        """The compiler does not say what its parts are, because they may be nodes of the graph."""
        ours, theirs = (re.search(r"type Instruction =\n(.*?)\n\n", text, re.S)[1]
                        for text in (TEXT, (FILES.parent / "shear/compiler.sr").read_text()))
        self.assertEqual(ours.replace(": Code", "").replace("params: tuple, captures: tuple", "params, captures"), theirs)


class TypedMachine:
    """Runs the tests of a class with the machine that has types."""

    def setUp(self):
        for patch in (mock.patch.object(test_vm, "load", with_types), mock.patch.object(test_vm, "_BASE", None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.assertTypes)

    def assertTypes(self):
        if test_vm._BASE is not None:
            self.assertIn(vm.RUN, read(test_vm._BASE).signatures)


class TypedMachineTests(TypedMachine, test_vm.InterpreterTests):
    pass


class TypedMachinePropertyTests(TypedMachine, test_vm.InterpreterPropertyTests):
    pass


class TypedBootstrapTests(unittest.TestCase):
    """Compiled code that is written into the program as a literal."""

    def test_a_function_of_the_compiler_runs_on_the_machine(self):
        for name, expression in (("upper", ("add", ("lit", 1), ("arg", "x"))), ("lower_op", ("arg", "x"))):
            with self.subTest(function=name):
                runtime = Runtime(with_types(program(vm.bootstrap_entities())))
                before = run(runtime, vm.LOWER, expression)
                run(runtime, vm._swap_name(name), may_activate=True)
                self.assertEqual(function_at(runtime.active.state, EntityID(name)).body[:2], ("call", "vm"))
                self.assertEqual(run(runtime, vm.LOWER, expression), before)


class TypedClosureTests(test_closure_self_hosting.ClosureSelfHostingTests):
    def setUp(self):
        patch = mock.patch.object(test_closure_self_hosting, "load", with_types)
        patch.start()
        self.addCleanup(patch.stop)


class RefusedTests(unittest.TestCase):
    def test_a_wrong_machine_is_refused(self):
        for right, wrong, function in (
            ("[...env, [params[i], args[i]]]", "[...env, params[i], args[i]]", "vm_bind"),
            ("[...env, [params[i], args[i]]]", "[...env, [params[i]]]", "vm_bind"),
            ("vm_bind(params, args, i + 1,", "vm_bind(params, args, i + 2,", "vm_bind"),
            ("if len(`function`[3]) == len(args):", "if len(`function`[4]) == len(args):", "vm_apply"),
            ("vm_run(ins[2], 0, [], [...env,", "vm_run(ins[1], 0, [], [...env,", "vm_run"),
            ("vm_run(ins[2], 0, [], [...env,", "vm_run(ins[2], 0 - 1, [], [...env,", "vm_run"),
            ("[...acc, [names[i], vm_lookup(env, names[i], 0)]]", "[...acc, names[i]]", "vm_capture"),
        ):
            with self.subTest(wrong=wrong):
                self.assertEqual(TEXT.count(right), 1)
                with self.assertRaises(ContractRejected) as caught:
                    Runtime(load(parse(TEXT.replace(right, wrong))))
                self.assertEqual({failure.where[0] for failure in caught.exception.failures}, {EntityID(function)})

    def test_a_wrong_chunk_is_refused_before_it_runs(self):
        runtime = Runtime(load(parse(TEXT)))
        self.assertEqual(run(runtime, vm.VM, (("LIT", 1), ("END",)), (), (), ()), 1)
        for chunk, params, args, links in (
            ((("LITT", 1), ("END",)), (), (), ()), ((("LIT",), ("END",)), (), (), ()),
            ((("EVAL", (("LIT", 1), "END")), ("END",)), (), (), ()), ((("ARG", "x"), ("END",)), ("x",), (), ()),
            ((("LIT", 1), ("END",)), (), (), (("a",),)),
        ):
            with self.subTest(chunk=chunk, params=params, links=links), self.assertRaises(LanguageError) as caught:
                run(runtime, vm.VM, chunk, params, args, links)
            self.assertEqual(caught.exception.error[1], "contract_rejected")


if __name__ == "__main__":
    unittest.main()
