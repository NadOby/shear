"""Lower canonical constraint trees to ordinary, subject-independent SHEAR."""

from shear import EntityID, Relation
from shear.constraints import (
    AllOf, AnyOf, Constraint, External, IntRange, IsKind, Length, Not, OneOf,
    Role,
)
from shear.lang import Function, links
from tests import constraint_functions_complete_candidate as candidate


ENTRY = EntityID("constraint.specialized.entry")
_NODE_PARAMS = ("subject", "remaining", "registrations")
_SUBJECT = ("arg", "subject")
_REMAINING = ("arg", "remaining")
_REGISTRATIONS = ("arg", "registrations")
_BUDGET = ("arg", "budget")
_CHARGED = ("arg", "charged")
_SAT = ("lit", "satisfied")
_NO = ("lit", "violated")
_UNKNOWN = ("lit", "unknown")
_ZERO = ("lit", 0)
_DEFINITE_LEAVES = (IsKind, IntRange, Length, OneOf)


def _kind(subject: tuple) -> tuple:
    return ("item", ("inspect", subject), _ZERO)


def _leaf(constraint: Constraint, targets: dict[str, EntityID]) -> tuple:
    if isinstance(constraint, IsKind):
        return ("if", ("eq", _kind(_SUBJECT), ("lit", constraint.kind)), _SAT, _NO)
    if isinstance(constraint, IntRange):
        verdict = _SAT
        if constraint.max is not None:
            verdict = ("if", ("lt", ("lit", constraint.max), _SUBJECT), _NO, verdict)
        if constraint.min is not None:
            verdict = ("if", ("lt", _SUBJECT, ("lit", constraint.min)), _NO, verdict)
        return ("if", ("eq", _kind(_SUBJECT), ("lit", "int")), verdict, _NO)
    if isinstance(constraint, Length):
        targets["length"] = candidate.PRIMITIVE_LENGTH
        return ("call", "length", _SUBJECT, ("lit", constraint.min), ("lit", constraint.max))
    if isinstance(constraint, OneOf):
        targets["one_of"] = candidate.PRIMITIVE_ONE_OF
        # A decoded container literal can collapse a canonical record and
        # an ordinary tuple with the same shape. Project the typed declaration.
        arguments = ("item", ("lit", constraint), ("lit", "arguments"))
        return ("call", "one_of", _SUBJECT, ("item", arguments, _ZERO))
    if isinstance(constraint, External):
        targets["lookup"] = candidate.REGISTERED_LOOKUP
        return ("call", "lookup", ("lit", constraint.name), _REGISTRATIONS, _ZERO)
    raise TypeError(f"unsupported constraint leaf: {type(constraint).__name__}")


def _charge(body: tuple) -> tuple:
    return (
        "if", ("eq", _REMAINING, _ZERO), ("tuple", _UNKNOWN, _ZERO),
        (
            "let", "charged",
            (
                "if", ("eq", _REMAINING, ("lit", None)),
                ("lit", None), ("sub", _REMAINING, ("lit", 1)),
            ),
            body,
        ),
    )


def _bind_role_child(expression: tuple) -> tuple:
    """Adapt the generic finder to call the statically linked child."""
    match expression:
        case ("call", "evaluate", subject, _, remaining, registrations):
            return ("call", "evaluate", subject, remaining, registrations)
        case ("call", "next", subject, name, _, index, remaining, registrations):
            return ("call", "next", subject, name, index, remaining, registrations)
        case ("lit", _):
            return expression
        case _:
            return tuple(
                _bind_role_child(operand) if isinstance(operand, tuple) else operand
                for operand in expression
            )


def entities(constraint: Constraint) -> dict[EntityID, Function | Relation]:
    """Build a restricted program whose entry takes subject, budget and registrations."""
    definitions = candidate._registered_entities()
    generated = 0

    def new_entity() -> EntityID:
        nonlocal generated
        generated += 1
        return EntityID(f"{ENTRY.value}.node.{generated}")

    def define(
        entity: EntityID,
        params: tuple[str, ...],
        body: tuple,
        targets: dict[str, EntityID],
    ) -> None:
        definitions[entity] = Function(params, body)
        if targets:
            definitions[EntityID(f"{entity.value}.links")] = links(entity, **targets)

    def range_fold(constraint: AllOf | AnyOf) -> None:
        # Preserve canonical visit order. Charge each leaf before reading
        # its bounds. A decisive leaf returns without visiting the next.
        bounds = tuple((part.min, part.max) for part in constraint.parts)
        step = new_entity()
        index = ("arg", "index")
        table = ("arg", "bounds")
        pair = ("arg", "pair")
        following = ("arg", "following")
        conjunction = isinstance(constraint, AllOf)
        decisive, neutral = (_NO, _SAT) if conjunction else (_SAT, _NO)
        proceed = (
            "if", ("eq", following, ("lit", len(bounds))), neutral,
            ("call", "next", _SUBJECT, _BUDGET, table, following),
        )
        inside, outside = (proceed, decisive) if conjunction else (decisive, proceed)
        check = (
            "if", ("lt", _SUBJECT, ("item", pair, _ZERO)), outside,
            ("if", ("lt", ("item", pair, ("lit", 1)), _SUBJECT), outside, inside),
        )
        body = (
            "let", "following", ("add", index, ("lit", 1)),
            ("if", ("eq", _BUDGET, following), _UNKNOWN,
             ("let", "pair", ("item", table, index),
              ("if", ("eq", _kind(_SUBJECT), ("lit", "int")), check, outside))),
        )
        define(step, ("subject", "budget", "bounds", "index"), body, {"next": step})
        entry = (
            "if", ("eq", _BUDGET, _ZERO), _UNKNOWN,
            ("call", "first", _SUBJECT, _BUDGET, ("lit", bounds), _ZERO),
        )
        define(ENTRY, ("subject", "budget", "registrations"), entry, {"first": step})

    def flat_fold(constraint: AllOf | AnyOf) -> None:
        # Keep each function shallow. The original budget passes unchanged
        # across links because each visited leaf consumes exactly one unit.
        decisive, neutral = (_NO, _SAT) if isinstance(constraint, AllOf) else (_SAT, _NO)
        width = 8
        params = ("subject", "budget", "registrations")
        entity = ENTRY
        for start in range(0, max(1, len(constraint.parts)), width):
            stop = min(start + width, len(constraint.parts))
            targets = {}
            body = neutral
            if stop < len(constraint.parts):
                targets["next"] = new_entity()
                body = ("call", "next", _SUBJECT, _BUDGET, _REGISTRATIONS)
            for index in reversed(range(start, stop)):
                leaf = _leaf(constraint.parts[index], targets)
                body = (
                    "if", ("eq", _BUDGET, ("lit", index + 1)), _UNKNOWN,
                    ("if", ("eq", leaf, decisive), decisive, body),
                )
            if start == 0:
                body = ("if", ("eq", _BUDGET, _ZERO), _UNKNOWN, body)
            define(entity, params, body, targets)
            if stop < len(constraint.parts):
                entity = targets["next"]

    def fold(constraint: AllOf | AnyOf, targets: dict[str, EntityID]) -> tuple:
        decisive, empty = (_NO, _SAT) if isinstance(constraint, AllOf) else (_SAT, _NO)
        if not constraint.parts:
            return ("tuple", empty, _CHARGED)
        seen = ("arg", "seen_unknown")
        child = ("arg", "child")
        verdict = ("item", child, _ZERO)
        child_remaining = ("item", child, ("lit", 1))
        next_step = None
        for part in reversed(constraint.parts):
            step = new_entity()
            step_targets = {"child": compile_node(part)}
            next_seen = ("if", ("eq", verdict, _UNKNOWN), ("lit", True), seen)
            if next_step is None:
                proceed = ("tuple", ("if", next_seen, _UNKNOWN, empty), child_remaining)
            else:
                step_targets["next"] = next_step
                proceed = (
                    "call", "next", _SUBJECT, child_remaining, _REGISTRATIONS, next_seen,
                )
            step_body = (
                "let", "child", ("call", "child", _SUBJECT, _REMAINING, _REGISTRATIONS),
                ("if", ("eq", verdict, decisive), child, proceed),
            )
            define(step, (*_NODE_PARAMS, "seen_unknown"), step_body, step_targets)
            next_step = step
        targets["first"] = next_step
        return ("call", "first", _SUBJECT, _CHARGED, _REGISTRATIONS, ("lit", False))

    def compile_node(constraint: Constraint) -> EntityID:
        entity = new_entity()
        targets = {}
        if isinstance(constraint, (AllOf, AnyOf)):
            body = fold(constraint, targets)
        elif isinstance(constraint, Not):
            targets["child"] = compile_node(constraint.part)
            targets["negate"] = candidate.LOGIC_NOT
            child = ("arg", "child")
            body = (
                "let", "child", ("call", "child", _SUBJECT, _CHARGED, _REGISTRATIONS),
                (
                    "tuple", ("call", "negate", ("item", child, _ZERO)),
                    ("item", child, ("lit", 1)),
                ),
            )
        elif isinstance(constraint, Role):
            finder = new_entity()
            target = compile_node(constraint.part)
            generic_finder = definitions[candidate.REGISTERED_FIND]
            define(
                finder, tuple(param for param in generic_finder.params if param != "part"),
                _bind_role_child(generic_finder.body), {"next": finder, "evaluate": target},
            )
            targets["find"] = finder
            body = (
                "if", ("eq", _kind(_SUBJECT), ("lit", "map")),
                ("call", "find", _SUBJECT, ("lit", constraint.name),
                 _ZERO, _CHARGED, _REGISTRATIONS),
                ("tuple", _NO, _CHARGED),
            )
        else:
            body = ("tuple", _leaf(constraint, targets), _CHARGED)
        define(entity, _NODE_PARAMS, _charge(body), targets)
        return entity

    def short_fold(group: AllOf | AnyOf, targets: dict[str, EntityID]) -> tuple:
        # A flat group fits one function. Carry Unknown forward in a local
        # until a decisive result overrides it. Each leaf runs at most once.
        decisive, neutral = (_NO, _SAT) if isinstance(group, AllOf) else (_SAT, _NO)
        body = ("arg", f"result{len(group.parts)}")
        for index in reversed(range(len(group.parts))):
            leaf = _leaf(group.parts[index], targets)
            value = ("arg", f"value{index}")
            prior = ("arg", f"result{index}") if index else neutral
            body = (
                "if", ("eq", _BUDGET, ("lit", index + 1)), _UNKNOWN,
                ("let", f"value{index}", leaf,
                 ("if", ("eq", value, decisive), decisive,
                  ("let", f"result{index + 1}",
                   ("if", ("eq", value, _UNKNOWN), _UNKNOWN, prior), body))),
            )
        return ("if", ("eq", _BUDGET, _ZERO), _UNKNOWN, body)

    targets = {}
    part = constraint
    depth = 0
    while isinstance(part, Not):
        depth += 1
        part = part.part
    if depth and isinstance(part, (*_DEFINITE_LEAVES, External)):
        # A chain of negations has exactly one path. Exhaustion anywhere
        # yields Unknown. Only odd parity changes the leaf verdict.
        verdict = _leaf(part, targets)
        if depth % 2:
            targets["negate"] = candidate.LOGIC_NOT
            verdict = ("call", "negate", verdict)
        exhausted = ("if", ("eq", _BUDGET, ("lit", None)), ("lit", False),
                     ("lt", _BUDGET, ("lit", depth + 1)))
        body = ("if", exhausted, _UNKNOWN, verdict)
    elif (
        isinstance(constraint, (AllOf, AnyOf))
        and len(constraint.parts) <= 8
        and any(isinstance(p, External) for p in constraint.parts)
        and all(isinstance(p, (*_DEFINITE_LEAVES, External)) for p in constraint.parts)
    ):
        body = short_fold(constraint, targets)
    elif isinstance(constraint, (AllOf, AnyOf, Not, Role)):
        if (
            isinstance(constraint, (AllOf, AnyOf))
            and all(isinstance(part, _DEFINITE_LEAVES) for part in constraint.parts)
        ):
            if len(constraint.parts) > 8 and all(
                isinstance(part, IntRange) and part.min is not None and part.max is not None
                for part in constraint.parts
            ):
                range_fold(constraint)
            else:
                flat_fold(constraint)
            return candidate._projection_static_closure(definitions, ENTRY)
        else:
            targets["root"] = compile_node(constraint)
            body = ("item", ("call", "root", _SUBJECT, _BUDGET, _REGISTRATIONS), _ZERO)
    else:
        body = ("if", ("eq", _BUDGET, _ZERO), _UNKNOWN, _leaf(constraint, targets))
    define(ENTRY, ("subject", "budget", "registrations"), body, targets)
    return candidate._projection_static_closure(definitions, ENTRY)
