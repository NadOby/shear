"""The table in docs/bytecode.md section 9: which machine runs which instruction.

Each column is compared with the code that decides it, so the table changes
with the code. The native column asks the translator's parser. That needs no
LLVM: a parsed instruction is one that the translator then writes code for,
which ``tests/native_checks.py`` runs.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from experiments import native_functions
from shear import EntityID, machine
from shear.examples import vm
from shear.instructions import COUNT, INSTRUCTIONS, LENGTH
from tests.test_operations import dispatched

DOC = Path(__file__).resolve().parents[1] / "docs" / "bytecode.md"
HEADING = "## 9. Where each instruction runs"
NODE, CHILD = EntityID("node"), EntityID("child")


def documented() -> dict[str, tuple[str, ...]]:
    """Instruction to its answers for the Python machine, the machine in SHEAR and native code."""

    section = DOC.read_text(encoding="utf-8").split(HEADING, 1)[1].split("\n## ", 1)[0]
    found: dict[str, tuple[str, ...]] = {}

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


if __name__ == "__main__":
    unittest.main()
