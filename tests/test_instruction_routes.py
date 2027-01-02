"""The table in docs/bytecode.md section 9: which machine runs which instruction.

Each column is compared with the code that decides it, so the table changes
with the code. The native column asks the translator, which needs no LLVM to
write its code: it refuses each instruction that is not listed, and it translates
``EVERYTHING``, which uses all that are. ``tests/native_checks.py`` runs such code.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from experiments import native_contracts, native_functions, native_programs
from shear import EntityID, bytecode, machine
from shear.examples import vm
from shear.instructions import COUNT, INSTRUCTIONS, LENGTH
from shear.lang import NODE_KINDS, _definition_of, load
from shear.relations import relation_of
from shear.syntax import parse
from tests.native_functions_harness import Program
from tests.test_operations import dispatched

DOC = Path(__file__).resolve().parents[1] / "docs" / "bytecode.md"
HEADING = "## 9. Where each instruction runs"
COLUMNS = ("Python machine", "Machine in SHEAR", "Native code")
EVERYTHING = """
fn double(n: int) -> int:
    n + n
fn everything(a: tuple, n: int) -> tuple:
    let part = (a[0:1] if 0 < n else a)
    if a == [n]:
        [n - 1, n * 2, len(a)]
    else:
        [a[0], ...part, double(n)]
"""
NODE, CHILD = EntityID("node"), EntityID("child")


def documented() -> dict[str, tuple[str, ...]]:
    """Instruction to its answers for the Python machine, the machine in SHEAR and native code."""

    section = DOC.read_text(encoding="utf-8").split(HEADING, 1)[1].split("\n## ", 1)[0]
    found: dict[str, tuple[str, ...]] = {}
    header = next(line for line in section.splitlines() if line.startswith("|"))
    assert tuple(cell.strip() for cell in header.split("|")[2:5]) == COLUMNS, header

    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        names = re.findall(r"`([A-Z]+)`", cells[0])

        if line.startswith("|") and names:
            for name in names:
                assert name not in found, f"{name} is listed twice"
                found[name] = tuple(cells[1:4])

    return found


def chunk_with(op: str) -> tuple:
    """A chunk in which ``op`` finds the values and children that it needs."""

    entry = INSTRUCTIONS[op]
    operands: list = [1] * entry.operands

    for position in entry.names:
        operands[position] = "x"
    for position in (*entry.children, *entry.linked):
        operands[position] = CHILD

    for position, _ in entry.sized:
        operands[position] = ("x",)
    for position in entry.grouped:
        operands[position] = (CHILD,)

    taken = entry.taken + sum(
        {COUNT: lambda at: operands[at], LENGTH: lambda at: len(operands[at])}[how](position)
        for how, position in entry.taken_by
    )
    values = (("LIT", 1),) * taken

    if op == "END":
        return (("LIT", 1), ("END",))
    if op == "LETCHECK":
        return (("LETCHECK", "x"), ("LIT", 1), ("END",))
    if op == "LETBIND":
        return (("LETCHECK", "x"), *values, (op, *operands), ("END",))

    return (*values, (op, *operands), ("END",))


def translated(op: str) -> bool:
    chunks = {NODE: chunk_with(op), CHILD: (("LIT", 1), ("END",))}

    try:
        native_functions.parse(EntityID("f"), chunks, NODE)
    except native_functions.Refused as error:
        if f"unsupported instruction {op}" in str(error):
            return False
        raise

    return True


class InstructionRoutes(unittest.TestCase):

    def column(self, at: int) -> set[str]:
        for name, answers in documented().items():
            self.assertIn(answers[at], ("yes", "no"), name)
        return {name for name, answers in documented().items() if answers[at] == "yes"}

    def test_every_instruction_is_listed(self):
        self.assertEqual(set(documented()), set(INSTRUCTIONS))

    def test_the_python_machine(self):
        self.assertEqual(
            self.column(0), set(INSTRUCTIONS) & dispatched(machine._execute, "op"),
        )

    def test_the_machine_written_in_shear(self):
        self.assertEqual(self.column(1), set(vm._ORDER))

    def test_native_code(self):
        self.assertEqual(self.column(2), {op for op in INSTRUCTIONS if translated(op)})

    def test_native_code_is_written_for_every_listed_instruction(self):
        state = load(parse(EVERYTHING))
        functions = {}

        for name in (EntityID("double"), EntityID("everything")):
            definition = _definition_of(state.values[name])
            functions[name] = tuple(definition.params), definition.body, {
                node: bytecode.lower(relation_of(state.values[node]))
                for node in state.owned_subtree(name) - {name}
                if relation_of(state.values[node]).kind in NODE_KINDS
            }

        # Ordinary code has GOTO only after POP, which is refused. So it is added by hand.
        params, body, chunks = functions[EntityID("everything")]
        chunks[NODE] = (("GOTO", body), ("END",))
        functions[EntityID("everything")] = params, NODE, chunks

        used = {
            step[0] for _, _, chunks in functions.values()
            for chunk in chunks.values() for step in chunk
        }
        self.assertEqual(used, self.column(2))
        native_programs.translate(functions)  # or Refused

    def test_native_code_refuses_calls_that_are_checked_when_they_happen(self):
        text = """
fn g(a: int, b: int) -> int:
    with {
        requires: a < b,
        on_unknown: check,
    }
    1
fn proven(a: int) -> int:
    g(a, a + 1)
fn unknown(a: int, b: int) -> int:
    g(a, b)
fn other(a: int) -> int:
    a
"""
        state = load(parse(text))

        for names in (["g"], ["g", "proven"], ["unknown", "g"]):
            for collect in (Program, lambda state, names: native_contracts.limits(state, [*map(EntityID, names)])):
                with self.assertRaisesRegex(ValueError, "g allows calls that are not proven"):
                    collect(state, names)

        # Native code that calls a function which was left out answers "unsupported" there.
        native_programs.translate(Program(state, ["other"]).functions)


if __name__ == "__main__":
    unittest.main()
