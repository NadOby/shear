"""Experimental specialization of simple semantic constraints."""

from shear.constraints import AllOf, Constraint, IntRange, IsKind

SAT = ("lit", "satisfied")
NO = ("lit", "violated")
UNK = ("lit", "unknown")
SUBJECT = ("arg", "subject")


def handwritten(constraint: Constraint) -> tuple:
    """Return one of the independently written reference bodies."""
    if constraint == IsKind("int"):
        return (
            "if", ("eq", ("arg", "budget"), ("lit", 0)),
            ("lit", "unknown"),
            (
                "if",
                (
                    "eq",
                    ("item", ("inspect", ("arg", "subject")), ("lit", 0)),
                    ("lit", "int"),
                ),
                ("lit", "satisfied"),
                ("lit", "violated"),
            ),
        )
    if constraint == AllOf(IsKind("int"), IntRange(0, 10)):
        return (
            "if", ("eq", ("arg", "budget"), ("lit", 0)),
            ("lit", "unknown"),
            (
                "if", ("eq", ("arg", "budget"), ("lit", 1)),
                ("lit", "unknown"),
                (
                    "if",
                    (
                        "eq",
                        ("item", ("inspect", ("arg", "subject")), ("lit", 0)),
                        ("lit", "int"),
                    ),
                    (
                        "if", ("eq", ("arg", "budget"), ("lit", 2)),
                        ("lit", "unknown"),
                        (
                            "if", ("lt", ("arg", "subject"), ("lit", 0)),
                            ("lit", "violated"),
                            (
                                "if", ("lt", ("lit", 10), ("arg", "subject")),
                                ("lit", "violated"),
                                ("lit", "satisfied"),
                            ),
                        ),
                    ),
                    ("lit", "violated"),
                ),
            ),
        )
    raise ValueError("unsupported handwritten constraint")


def _guard(index: int, on_charged: tuple) -> tuple:
    return ("if", ("eq", ("arg", "budget"), ("lit", index)), UNK, on_charged)


def _leaf(node: Constraint, index: int, on_success: tuple) -> tuple:
    kind = ("item", ("inspect", SUBJECT), ("lit", 0))
    if isinstance(node, IsKind):
        expected_kind = node.kind
    elif isinstance(node, IntRange):
        expected_kind = "int"
        if node.max is not None:
            on_success = ("if", ("lt", ("lit", node.max), SUBJECT), NO, on_success)
        if node.min is not None:
            on_success = ("if", ("lt", SUBJECT, ("lit", node.min)), NO, on_success)
    else:
        raise ValueError("unsupported specialization constraint")
    return _guard(
        index, ("if", ("eq", kind, ("lit", expected_kind)), on_success, NO),
    )


def specialize(constraint: Constraint) -> tuple:
    """Emit budgeted checks for a primitive or a flat conjunction."""
    if isinstance(constraint, AllOf):
        body = SAT
        for index in reversed(range(len(constraint.parts))):
            body = _leaf(constraint.parts[index], index + 1, body)
        return _guard(0, body)
    return _leaf(constraint, 0, SAT)
