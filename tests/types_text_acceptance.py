"""GH-298, criterion 5: the compiler's ``lower_op`` written with types and ``match``.

    python3 -m tests.types_text_acceptance

``experiments/lower_op.shear`` replaces the function in today's compiler. Both versions
compile every recorded input and plausible inputs of every kind, in both modes. In mode
0 a child must be a whole expression; for other children both must fail in the same way.
"""

import random
import re
import sys
from pathlib import Path

from shear import EntityID, Runtime, canonicalize
from shear.constraints import Constraint, ConstraintResult, EvaluationContext, Named
from shear.lang import LanguageError, load, run
from shear.syntax import parse, render_program
from shear.syntax.types import read
from tests import native_compiler_acceptance as native

SOURCE = Path(__file__).resolve().parent.parent / "experiments" / "lower_op.shear"
LOWER_OP, EXPR = EntityID("lower_op"), EntityID("Expr")


def functions(text):
    """The text of each function of a program."""
    return {re.match(r"fn (\w+)", part)[1]: part for part in re.split(r"\n(?=fn )", text) if part.startswith("fn ")}


def outcome(runtime, e, mode):
    try:
        return canonicalize(run(runtime, LOWER_OP, e, mode))
    except LanguageError as error:
        return "failed", str(error)


def whole(rng, shapes, depth=3):
    """An expression whose children are expressions, made from the declared shapes."""
    shape = rng.choice(shapes if depth else [one for one in shapes if one.name in ("Lit", "Arg", "Read")])
    parts = [shape.tag]
    for field in shape.fields:
        for _ in range({"": 1, "?": rng.randrange(2), "...": rng.randrange(4)}[field.mark]):
            child = isinstance(field.constraint, Named)
            parts.append(whole(rng, shapes, depth - 1) if child else
                         ("x", "y")[:rng.randrange(3)] if field.constraint else rng.choice((1, "n", None)))
    return tuple(parts)


def main():
    source = native.compiler_source_state()
    today, typed = functions(render_program(source)), SOURCE.read_text()
    new = load(parse(typed + "\n" + "\n".join(part for name, part in today.items() if name != "lower_op")))
    printed = render_program(new)
    assert render_program(load(parse(printed))) == printed, "the text does not survive printing"
    assert "e[" not in functions(printed)["lower_op"] + functions(printed)["lower_node"], "a part has no name"
    assert all(line in printed for line in typed.splitlines() if line and not line.startswith("#")), "a line changed"
    old_runtime, new_runtime = Runtime(source), Runtime(new)
    expr = Constraint.from_content(new.values[EXPR].content)

    inputs = [row[1][0] for row in native.seed_descriptors(source)]
    recorded = len(inputs)
    rng = random.Random(298)
    inputs += [whole(rng, read(new).types["Expr"].shapes) for _ in range(600)]
    inputs += [args[0] for name, args, *_ in native.operation_cases(rng, 12) if name == "lower_op"]
    compared = failed = fits = 0
    for index, e in enumerate(inputs):
        fit = expr.evaluate(e, EvaluationContext(), new) is ConstraintResult.SATISFIED
        assert fit or index >= recorded, f"a recorded input is not an Expr: {e}"
        fits += fit
        if fit:
            for mode in (0, 1):
                results = [outcome(runtime, e, mode) for runtime in (old_runtime, new_runtime)]
                assert results[0] == results[1], (e, mode, results)
                compared += results[0][0] != "failed"
                failed += results[0][0] == "failed"
    print(f"GH-298 lower_op: {recorded} recorded and {fits - recorded} other inputs, "
          f"{compared} equal results, {failed} equal failures")
    assert compared > recorded + 1000 and fits > recorded + 700


if __name__ == "__main__":
    sys.exit(main())
