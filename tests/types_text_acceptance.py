"""The compiler (GH-395) gives the same instructions as the first one. Before that: GH-298, criterion 5.

    python3 -m tests.types_text_acceptance

``shear/compiler.sr`` has types and ``match``, and ``shear/examples/first_compiler.sr`` has neither. Both
compile every recorded input and plausible inputs of every kind, in both modes. All functions of the first
one are proven when the program loads. In mode 0 a child must be a whole expression. For other children the
first compiler fails, and the other one gives code that fails when it is reached.
"""

import random
import re
import sys
import time
from pathlib import Path

from shear import EntityID, Runtime, canonicalize
from shear.constraints import Constraint, ConstraintResult, EvaluationContext, Named
from shear.lang import LanguageError, load, run
from shear.syntax import parse, render_program
from shear.syntax.types import read
from tests import native_compiler_acceptance as native

SOURCE = Path(__file__).resolve().parent.parent / "shear" / "compiler.sr"
FAILS = "an expression is needed here"
LOWER_OP, EXPR = EntityID("lower_op"), EntityID("Expr")


def functions(text):
    """The text of each function of a program."""
    return {re.match(r"fn (\w+)", part)[1]: part for part in re.split(r"\n(?=fn )", text) if part.startswith("fn ")}


def outcome(runtime, e, mode):
    try:
        return canonicalize(run(runtime, LOWER_OP, e, mode))
    except LanguageError as error:
        return "failed", str(error)


def given(e, mode):
    """``e`` as this mode gets it: the host adds to a link what is wrong with it, or None."""
    if e[0] == "label":
        return *e[:2], given(e[2], mode)
    if e[0] not in ("ref", "code", "linksof"):
        return e
    return e[:2] if mode == 0 else (*e, None)[:3]


def reaches(value, wanted):
    """Whether ``wanted`` is somewhere in nested tuples."""
    return value == wanted or isinstance(value, tuple) and any(reaches(one, wanted) for one in value)


def whole(rng, shapes, depth=3):
    """An expression whose children are expressions, made from the declared shapes."""
    shape = rng.choice(shapes if depth else [one for one in shapes if one.name in ("Lit", "Arg", "Read")])
    parts = [shape.tag]
    for field in shape.fields:
        if field.name == "problem" and field.mark:  # only the host gives it, see ``given``
            continue
        for _ in range({"": 1, "?": rng.randrange(2), "...": rng.randrange(4)}[field.mark]):
            if field.constraint == Named(EntityID("Children")):
                parts.append(tuple(whole(rng, shapes, depth - 1) for _ in range(rng.randrange(3))))
                continue
            child = isinstance(field.constraint, Named)
            parts.append(whole(rng, shapes, depth - 1) if child else
                         ("x", "y")[:rng.randrange(3)] if field.constraint else rng.choice((1, "n", None)))
    return tuple(parts)


def main():
    source, typed = native.first_compiler_state(), SOURCE.read_text()
    new = load(parse(typed))
    printed = render_program(new)
    assert render_program(load(parse(printed))) == printed, "the text does not survive printing"
    assert "e[" not in functions(printed)["lower_op"] + functions(printed)["lower_node"], "a part has no name"
    assert all(line in printed for line in typed.splitlines() if line and not line.lstrip().startswith("#")), "a line changed"
    started = time.perf_counter()
    old_runtime = Runtime(source)
    between = time.perf_counter()
    new_runtime = Runtime(new)
    slower = time.perf_counter() - between - (between - started)
    assert slower < 2, f"checking the types takes {slower:.2f} seconds"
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
                results = [outcome(runtime, given(e, mode), mode) for runtime in (old_runtime, new_runtime)]
                if results[0][0] == "failed" and mode == 0:
                    assert reaches(results[1], FAILS), (e, results)
                else:
                    assert results[0] == results[1], (e, mode, results)
                compared += results[0][0] != "failed"
                failed += results[0][0] == "failed"
    print(f"GH-298 lower_op: {recorded} recorded and {fits - recorded} other inputs, "
          f"{compared} equal results, {failed} equal failures")
    assert compared > recorded + 1000 and fits > recorded + 700


if __name__ == "__main__":
    sys.exit(main())
