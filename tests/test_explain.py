"""GH-331: the explanation of a program says what the checker did with each claim."""
import contextlib
import io
import os
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from shear import EntityID
from shear import contracts
from shear import explain as module
from shear.contracts import check_state
from shear.explain import (
    BY_RELATIONS, BY_TYPE, CHECKED, NEVER, PROVEN, REFUSED, explain, main, text,
)
from shear.lang import load
from shear.syntax import parse
from tests import test_programs

ROOT = Path(__file__).resolve().parents[1]
GRAPH = str(ROOT / "programs/graph.sr"), str(ROOT / "programs/shared/graphs.sr")

MIXED = """\
cell total: int in 0.. = 0

fn take(n: int in 0.., m: int) -> int:
    with { requires: n < m, on_unknown: check }
    m - n

fn strict(n: int in 0..) -> int in 1..:
    with { guarantees: result == n + 1 }
    n + 1

fn helper(x):
    x

fn main(x: int, y: int) -> any_result:
    let a = take(x, y)
    let b = strict(helper(x))
    let c = strict(5)
    let d = strict(total)
    let g = closure(z) captures(): strict(z)
    if x < y and 0 < x:
        strict(y - x)
    elif y < x and x < y:
        strict(y - x)
    else:
        strict(c - 7)
""".replace(" -> any_result", "")


def program(source):
    return load(parse(source))


def shown(state, *names):
    return text(explain(state, [EntityID(name) for name in names] or None))


def answers(one):
    """What was claimed at each place, without the node numbers."""
    return [(claim.code, claim.parameter, claim.gets, claim.answer, claim.why) for claim in one.claims]


class Explaining(unittest.TestCase):
    def setUp(self):
        self.state = program(MIXED)

    def function(self, name, state=None):
        return explain(state or self.state, [EntityID(name)]).functions[0]

    def test_every_answer_has_its_reason(self):
        self.assertEqual([
            ("take(x, y)", "n", "int", CHECKED, ""),
            ("take(x, y)", "m", "int", PROVEN, BY_TYPE),
            ("take(x, y)", None, "", CHECKED, ""),
            ("strict(helper(x))", "n", "anything", REFUSED, ""),
            ("strict(5)", "n", "5", PROVEN, BY_TYPE),
            ("strict(total)", "n", "int in 0..", PROVEN, BY_TYPE),
            ("strict(z)", "n", "anything", CHECKED, ""),
            ("strict(y - x)", "n", "int", PROVEN, BY_RELATIONS),
            ("strict(y - x)", "n", "int", PROVEN, NEVER),
            ("strict(c - 7)", "n", "-1", REFUSED, ""),
        ], answers(self.function("main")))

    def test_a_proven_condition_in_a_closure_is_checked_too(self):
        state = program("""\
fn below(n: int, m: int) -> bool:
    with { requires: n < m }
    true

fn main():
    closure() captures(): below(1, 2)
""")
        self.assertEqual([("below(1, 2)", "n", "1", CHECKED, ""), ("below(1, 2)", "m", "2", CHECKED, ""),
                          ("below(1, 2)", None, "", CHECKED, "")], answers(self.function("main", state)))
        self.assertEqual((), check_state(state))

    def test_a_certain_violation_is_refused_also_with_on_unknown(self):
        state = program("""\
fn take(n: int in 0.., m: int) -> int:
    with { requires: n < m, on_unknown: check }
    m - n

fn main():
    take(3, 2)
""")
        found = self.function("main", state)
        self.assertEqual([PROVEN, PROVEN, REFUSED], [claim.answer for claim in found.claims])
        self.assertEqual(found.failures, check_state(state))

    def test_a_guarantee_that_is_not_proven_is_refused(self):
        state = program("fn f(n: int) -> int:\n    with { guarantees: result == n }\n    n + n\n")
        found = self.function("f", state)
        self.assertEqual([("n + n", None, "int", PROVEN, BY_TYPE), ("n + n", None, "", REFUSED, "")], answers(found))
        self.assertEqual(["guarantees"] * 2, [claim.clause for claim in found.claims])
        self.assertIn("    REFUSED: f promises result == n, but", shown(state))

    def test_a_condition_in_a_place_that_is_never_reached(self):
        state = program("""\
fn below(n: int, m: int) -> bool:
    with { requires: n < m }
    true

fn main(n: int, m: int):
    below(n, m) if n < m and m < n else below(1, 2)
""")
        self.assertEqual([NEVER, ""], [
            claim.why for claim in self.function("main", state).claims if claim.condition is not None])

    def conditions(self, state, name="main"):
        return [(claim.code, claim.condition, claim.answer)
                for claim in self.function(name, state).claims if claim.condition is not None]

    def test_each_part_of_a_condition_has_its_own_answer(self):
        state = program("""\
fn take(n: int, m: int) -> int:
    with { requires: 0 < n and n < m and 0 < m }
    m - n

fn main(x: int):
    take(1, x)

fn both(n: int) -> int:
    with { guarantees: result == n + 1 and result == n and n < result + 1 }
    n + 1
""")
        # 0 < m follows from the two before it, as if they held.
        self.assertEqual([PROVEN, REFUSED, PROVEN], [one[2] for one in self.conditions(state)])
        self.assertEqual([PROVEN, REFUSED, PROVEN], [one[2] for one in self.conditions(state, "both")])
        self.assertIn("""\
        0 < n  proven
        n < m  refused
        0 < m  proven
""", shown(state, "main"))

    def test_a_part_that_contradicts_the_others_is_not_assumed(self):
        source = """\
fn take(n: int, m: int) -> int:
    with { requires: n < m and m < n and n == 5POLICY }
    n

fn main(x: int, y: int):
    take(x, y)

fn sure():
    take(1, 2)

fn both(n: int) -> int:
    with { guarantees: result < n and n < result and result == 7 }
    n
"""
        state = program(source.replace("POLICY", ""))
        for name, first in (("main", REFUSED), ("sure", PROVEN), ("both", REFUSED)):
            self.assertEqual([first, REFUSED, REFUSED], [one[2] for one in self.conditions(state, name)])
        self.assertNotIn(NEVER, shown(state))
        state = program(source.replace("POLICY", ", on_unknown: check"))
        self.assertEqual(1 + 1, len([one for one in check_state(state) if one.where[0].value != "both"]))
        self.assertEqual([CHECKED, REFUSED, CHECKED], [one[2] for one in self.conditions(state)])
        state = program("""\
fn take(n: int) -> int:
    with { requires: 5 < n and n < 10 and n == 100 }
    n

fn main():
    take(1)
""")
        self.assertEqual([REFUSED, PROVEN, REFUSED], [one[2] for one in self.conditions(state)])

    def test_an_accepted_program_has_no_refused_part(self):
        source = """\
fn take(a: int, b: int):
    with { requires: a < a and b == 1POLICY }
    true

fn main(x):
    CALL
"""
        for policy, call in ((", on_unknown: check", "take(x, 2)"), ("", "closure() captures(x): take(x, 2)")):
            state = program(source.replace("POLICY", policy).replace("CALL", call))
            self.assertEqual((), check_state(state))
            self.assertEqual([CHECKED] * 2, [one[2] for one in self.conditions(state)])

    def test_a_part_may_rely_on_the_cases_of_a_guarantee(self):
        state = program("""\
fn less(x: none | int) -> none | int:
    with { guarantees: result == none if x == none else result <= x }
    x

fn take(x: none | int, y: none | int) -> bool:
    with { requires: (y == none if x == none else y <= x) and x != none }
    true

fn main(x: none | int):
    take(x, less(x))
""")
        self.assertEqual([PROVEN, REFUSED], [one[2] for one in self.conditions(state)])

    def test_an_unproven_condition_in_a_closure_is_checked(self):
        state = program("""\
fn below(n: int, m: int) -> bool:
    with { requires: n < m }
    true

fn main(x: int):
    closure(y) captures(x): below(x, y)
    closure() captures(x): below(x, 2)
""")
        self.assertEqual([CHECKED] * 2, [one[2] for one in self.conditions(state)])
        self.assertEqual((), check_state(state))

    def test_a_call_and_a_result_at_one_place_are_shown_apart(self):
        said = shown(program("fn f(n: int) -> int:\n    f(n)\n"))
        self.assertIn("""\
    call f(n)  (at f/0.0)
        n: int  gets int  proven by its type
    result f(n)  (at f/0.0)
        result: int  gets int  proven by its type
""", said)

    def test_calls_of_functions_that_are_values_are_named(self):
        state = program("""\
fn strict(n: int in 0..) -> int:
    n

fn plain():
    apply(ref(strict), [-1])

fn main(x: int):
    strict(1)
    apply(ref(strict), [x])
""")
        for name, code in (("plain", "apply(ref(strict), [-1])"), ("main", "apply(ref(strict), [x])")):
            found = self.function(name, state)
            self.assertEqual([code], [one[1] for one in found.unseen])
            said = shown(state, name)
            self.assertIn(f"    call {code}  (at ", said)
            self.assertIn("calls a function that is a value: if what is called has a contract, its arguments are checked when this happens", said)
        self.assertEqual((), self.function("strict", state).unseen)
        tried = program("""\
fn one():
    1

fn strict(n: int in 0..) -> int:
    n

fn main(x: int):
    trial(strict(x), one = fn(): 2)
""")
        self.assertIn("tries a call with other definitions: if what is called has a contract, its arguments are "
                      "checked when this happens",
                      shown(tried, "main"))
        self.assertIn("    nothing to prove before it runs", shown(state, "plain"))

    def test_text_from_the_program_stays_on_its_line(self):
        said = shown(program("""\
fn `my fn`(`a name`: str) -> str:
    `my fn`("x\\nREFUSED: y")
"""))
        self.assertFalse([line for line in said.splitlines() if line.startswith("REFUSED")])
        self.assertIn("fn `my fn`(`a name`)\n", said)
        self.assertIn("        `a name`: str  gets ", said)
        self.assertIn("        `a name`: str  written\n", said)
        self.assertIn("        `my fn`  returns str\n", said)
        self.assertEqual("a\\nb\\x1b", module._printable("a\nb\x1b"))

    def test_places_name_the_argument_and_the_call(self):
        claim = self.function("main").claims[3]
        self.assertEqual(("requires", "strict"), (claim.clause, claim.contract.value))
        failure = check_state(self.state)[0]
        self.assertEqual(failure.where, (EntityID("main"), claim.node))
        self.assertNotEqual(claim.node, claim.place)

    def test_what_it_relies_on(self):
        found = self.function("main")
        self.assertEqual(["take", "helper", "strict"], [one.value for one in found.uses])
        self.assertEqual([EntityID("total")], list(found.cells))
        said = shown(self.state, "main")
        self.assertIn("""\
    relies on
        take    returns int
        helper  returns anything
        strict  returns int in 1..; result == n + 1
        total   a cell that holds int in 0..
""", said)

    def test_the_text_of_a_function(self):
        self.assertEqual("""\
1 function(s) shown. Their claims: 1 proven, 0 checked when it happens, 0 refused.
The program is REFUSED for 2 reason(s).
Arguments from outside are checked when a function is called.
REFUSED: n of strict needs int in 0.. and gets anything (at main/0.6)
REFUSED: n of strict needs int in 0.. and gets -1 (at main/0.45)

fn take(n, m)
    requires
        n: int in 0..  written
        m: int         written
        n < m          written
    guarantees
        result: int  written
    policies
        an unknown claim about a call       check                           written
        a violation                         a structured error              default
        an update that breaks running code  refused, the old version stays  default
    result m - n  (at take/0.0)
        result: int  gets int  proven by its type
""", shown(self.state, "take"))

    def test_the_text_of_a_call(self):
        said = shown(self.state, "main")
        self.assertIn("""\
    call take(x, y)  (at main/0.1)
        n: int in 0..  gets int  checked when it happens
        m: int         gets int  proven by its type
        n < m  checked when it happens
""", said)
        self.assertEqual(1, said.count("REFUSED: n of strict needs int in 0.. and gets anything"))

    def test_defaults_are_named(self):
        plain = program("fn f(x):\n    x\n")
        self.assertFalse(self.function("f", plain).concerned)
        self.assertIn("""\
The program is accepted.
Arguments from outside are checked when a function is called.

fn f(x)
    requires
        nothing, any argument  default
    guarantees
        nothing, any result  default
    policies
        an unknown claim about a call       refuse                          default
        a violation                         a structured error              default
        an update that breaks running code  refused, the old version stays  default
    nothing to prove before it runs
""", shown(plain))

    def test_a_list_says_what_is_in_it(self):
        state = program("""\
record Ints(items: int in 0.. ...)
fn f(a: Ints, b: tuple) -> tuple:
    if len(a) == 2:
        f([], a)
    elif len(a) == 1:
        f([7], b)
    elif 0 < len(b):
        f([1, 7], b)
    else:
        f([1, ...a], a)
""")
        gets = [claim.gets for claim in self.function("f", state).claims if claim.clause == "requires"]
        self.assertEqual(["[]", "tuple of int in 0.. (2 items)", "tuple of 7 (1 item)",
                          "tuple", "tuple of 1 | 7 (2 items)",
                          "tuple of anything (1 or more items)", "tuple of int in 0.. (1 or more items)", "Ints"], gets)

    def test_long_code_is_cut(self):
        state = program("fn f(n: int) -> int:\n    f(" + " + ".join(["n"] * 40) + ")\n")
        line, = [line for line in shown(state).splitlines() if line.startswith("    call")]
        self.assertIn(" ...  (at ", line)
        self.assertEqual(72, len(line.partition("call ")[2].partition("  (at")[0]))

    def test_an_explanation_cannot_be_changed(self):
        found = explain(self.state)
        for one, name in ((found, "failures"), (found.functions[0], "failures"), (self.function("main").claims[0], "answer")):
            with self.assertRaises(FrozenInstanceError):
                setattr(one, name, ())

    def test_the_observed_walk_finds_the_same_checks(self):
        found = contracts.program_of(program("""\
fn take(n: int in 0..) -> int:
    with { on_unknown: check }
    n

fn main(x: int):
    take(x)
"""))
        entity = EntityID("main")
        observed, plain = module._Observed(found, entity), contracts._Walk(found, found, entity)
        self.assertEqual(plain.run(), observed.run())
        self.assertEqual(1, len(plain.checks))
        self.assertEqual(plain.checks, observed.checks)

    def test_a_call_of_something_that_is_not_a_function(self):
        from shear import State

        state = program("fn other(n: int) -> int:\n    n\n\nfn f(n: int) -> int:\n    other(n)\n")
        other = EntityID("other")
        values = {**state.values, other: program("cell other: int = 1\n\nfn f():\n    0\n").values[other]}
        state = State(values, {name: owned for name, owned in state.ownership.items() if name != other})
        self.assertIn("        other  not a function\n", shown(state, "f"))

    def test_a_contract_that_cannot_be_read(self):
        from shear import Relation, State, Value

        state = program("fn f(n: int) -> int:\n    n\n")
        broken = EntityID("other")
        values = {**state.values, broken: Value.create(broken, Relation("signature", {"function": broken}, 5))}
        state = State(values, state.ownership)
        self.assertEqual(1, len(check_state(state)))
        self.assertIn("REFUSED: other has a contract that cannot be read", shown(state, "f"))

    def test_code_that_is_nested_too_deeply_is_refused_alike(self):
        state = program("fn f(n: int) -> int:\n    f(n)\n")
        original = module._Observed.run

        def run(_walk):
            raise RecursionError

        module._Observed.run = run
        try:
            found = self.function("f", state)
        finally:
            module._Observed.run = original
        self.assertEqual((), found.claims)
        self.assertEqual((), found.failures)  # the checker itself was not disturbed

    def test_what_the_checker_refuses_is_kept_when_the_explanation_fails(self):
        state = program("fn f(n: int) -> str:\n    n\n")
        with mock.patch.object(module._Observed, "run", side_effect=RecursionError):
            found = self.function("f", state)
        self.assertEqual(1, len(found.failures))
        self.assertEqual(check_state(state), found.failures)

    def test_only_functions_can_be_explained(self):
        for name in ("total", "nobody"):
            with self.assertRaisesRegex(ValueError, f"{name} is not a function"):
                explain(self.state, [EntityID(name)])


class EveryProgram(unittest.TestCase):
    def test_programs_on_disk(self):
        paths = [path for place in ("programs", "shear/examples", "experiments") for path in (ROOT / place).glob("*.sr")]
        self.assertGreater(len(paths), 25)
        for path in sorted(paths):
            with self.subTest(path=path.name):
                on_disk = path.parent == test_programs.PROGRAMS
                state = test_programs.program(path.stem) if on_disk else program(path.read_text(encoding="utf-8"))
                found = explain(state)
                expected = check_state(state)
                self.assertEqual(expected, found.failures)
                self.assertEqual(expected, tuple(one for each in found.functions for one in each.failures))
                self.assertEqual(0, found.count(REFUSED))
                self.assertIn("The program is accepted.", text(found))

    def test_graph_is_proven_throughout(self):
        found = explain(test_programs.program("graph"))
        self.assertEqual({PROVEN}, {claim.answer for each in found.functions for claim in each.claims})
        self.assertEqual(4, len(found.functions))


class Command(unittest.TestCase):
    def run_(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main([*arguments])
        return status, out.getvalue(), err.getvalue()

    def test_status(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.sr"
            path.write_text(MIXED, encoding="utf-8")
            status, out, err = self.run_(str(path))
            self.assertEqual((1, ""), (status, err))
            self.assertEqual(shown(program(MIXED)), out)
            self.assertEqual(1, self.run_(str(path), "take")[0])  # the program is refused all the same
            self.assertEqual((2, ""), self.run_(str(path), "nobody")[:2])
            path.write_text("fn f(:", encoding="utf-8")
            status, out, err = self.run_(str(path))
            self.assertEqual((2, ""), (status, out))
            self.assertIn("mixed.sr: line 1", err)
            path.write_text("fn f():\n" + "".join(f"    let a{i} = {i}\n" for i in range(3000)) + "    0\n", encoding="utf-8")
            status, out, err = self.run_(str(path))
            self.assertEqual((2, ""), (status, out))
            self.assertRegex(err, r"mixed\.sr: line \d+, column \d+: the program is nested too deeply")
            status, out, err = self.run_(str(Path(directory) / "missing.sr"))
            self.assertEqual((2, ""), (status, out))
        status, out, _ = self.run_(*GRAPH, "contains", "reachable")
        self.assertEqual(0, status)
        self.assertEqual(["contains", "reachable"], [
            line[3:].partition("(")[0] for line in out.splitlines() if line.startswith("fn ")])

    def test_it_runs_as_a_module(self):
        done = subprocess.run([sys.executable, "-B", "-m", "shear.explain", *GRAPH, "contains"], cwd=ROOT,
                              env={**os.environ, "PYTHONPATH": str(ROOT)}, capture_output=True, text=True, timeout=120)
        self.assertEqual((0, self.run_(*GRAPH, "contains")[1], ""), (done.returncode, done.stdout, done.stderr))

    def test_without_a_file_it_prints_its_use(self):
        for arguments in ((), ("--help",)):
            status, out, err = self.run_(*arguments)
            self.assertEqual((2, ""), (status, out))
            self.assertIn("python3 -m shear.explain FILE.sr", err)


if __name__ == "__main__":
    unittest.main()
