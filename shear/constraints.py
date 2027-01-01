"""Constraint results, semantic constraints, and executable evaluators."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Callable, Generator, Mapping

from .canonical import (
    CanonicalNode,
    SemanticRecord,
    _node,
    canonical_serialize,
    canonicalize,
)
from .identity import EntityID

if TYPE_CHECKING:
    from .state import State
    from .values import Value


# Exceptions that escaped an evaluator during the current language run, by
# identity. The language machine never reports one as a language or runtime
# error, whatever its class (error_handling.md section 1): an evaluator that
# raises is a failure of the model, not of the program. Provenance is kept
# outside the exception, so a host exception is never modified or inspected.
_HOST_FAILURES: ContextVar[dict[int, BaseException] | None] = ContextVar(
    "shear_host_failures",
    default=None,
)


def _record_host_failure(exc: BaseException) -> None:
    failures = _HOST_FAILURES.get()

    if failures is not None:
        failures[id(exc)] = exc


def _is_host_failure(exc: BaseException) -> bool:
    failures = _HOST_FAILURES.get()
    return failures is not None and failures.get(id(exc)) is exc


class ConstraintResult(Enum):
    """Three-valued result of constraint evaluation."""

    SATISFIED = "satisfied"
    VIOLATED = "violated"
    UNKNOWN = "unknown"

    @property
    def is_known(self) -> bool:
        """Return whether the result is decisive."""

        return self is not ConstraintResult.UNKNOWN


ConstraintPredicate = Callable[[Any], ConstraintResult]


@dataclass(frozen=True)
class Evaluator:
    """Executable constraint evaluator.

    The predicate is an executable evaluation mechanism. It is not a semantic
    value: its identity is intentionally not inferred from Python callable
    identity, and it cannot appear in program state. Semantic constraints
    refer to evaluators by name through ``External``.
    """

    predicate: ConstraintPredicate
    description: str = ""

    def __post_init__(self) -> None:
        if not callable(self.predicate):
            raise TypeError(
                "constraint predicate must be callable"
            )

        if not isinstance(self.description, str):
            raise TypeError(
                "constraint description must be a string"
            )

    def evaluate(self, subject: Any) -> ConstraintResult:
        """Evaluate the constraint against a subject.

        The predicate always receives canonical content, the same form as
        ``Value.content``, whether it is called directly or through
        ``External``. A subject that cannot be canonicalized is rejected.
        """

        result = self.predicate(canonicalize(subject))

        if not isinstance(result, ConstraintResult):
            raise TypeError(
                "constraint predicate must return ConstraintResult"
            )

        return result


# ---------------------------------------------------------------------------
# Semantic constraints
# ---------------------------------------------------------------------------

KINDS = frozenset({
    "none",
    "bool",
    "int",
    "str",
    "bytes",
    "entity_id",
    "version_id",
    "state_id",
    "tuple",
    "list",
    "map",
    "cell",
    "constraint",
    "relation",
    "closure",
})


def kind_of(content: Any) -> str:
    """Return the semantic kind of a value's canonical content."""

    content = canonicalize(content)

    if content is None:
        return "none"

    if isinstance(content, bool):
        return "bool"

    if isinstance(content, int):
        return "int"

    if isinstance(content, str):
        return "str"

    if isinstance(content, CanonicalNode):
        return str(content[1])

    raise TypeError(
        f"unsupported canonical content: {type(content).__name__}"
    )


@dataclass(frozen=True)
class EvaluationContext:
    """Conditions under which semantic constraints are evaluated.

    ``externals`` maps ``External`` names to executable evaluators.
    ``budget`` limits the number of constraint nodes evaluated; when it is
    exhausted, the remaining evaluation yields ``UNKNOWN``.
    """

    externals: Mapping[str, Evaluator] = field(default_factory=dict)
    budget: int | None = None

    def __post_init__(self) -> None:
        for name, evaluator in self.externals.items():
            if not isinstance(name, str) or not isinstance(
                evaluator,
                Evaluator,
            ):
                raise TypeError(
                    "externals must map names to Evaluator instances"
                )

        if self.budget is not None and (
            isinstance(self.budget, bool)
            or not isinstance(self.budget, int)
            or self.budget < 0
        ):
            raise ValueError("budget must be a non-negative integer")

        object.__setattr__(
            self,
            "externals",
            MappingProxyType(dict(self.externals)),
        )


# Asks for the result of a constraint on a part, and returns its own result.
_Parts = Generator[tuple["Constraint", Any], ConstraintResult, ConstraintResult]


class _Evaluation:
    def __init__(
        self,
        context: EvaluationContext,
        state: State | None = None,
    ) -> None:
        self.context = context
        self.remaining = context.budget
        self.state = state
        self._definitions: dict[EntityID, Constraint | None] = {}
        # Results of names on parts of the subject. A part is known by its
        # Python identity: the subject keeps all of them alive, and equal
        # content is not enough, because Python's True equals 1.
        self._known: dict[tuple[EntityID, int], ConstraintResult] = {}
        self._visited: set[tuple[EntityID, int]] = set()

    def run(self, constraint: Constraint, subject: Any) -> ConstraintResult:
        """Evaluate in passes until a pass learns nothing.

        A pass evaluates each name at most once on each part of the subject
        and counts it as ``UNKNOWN`` where it is met again. A decisive result
        stays right when more becomes known, so it is kept. The last pass has
        learned nothing more, so its ``UNKNOWN`` is final.
        """

        while True:
            learned = len(self._known)
            self._visited.clear()
            result = self.evaluate(constraint, subject)

            if result.is_known or len(self._known) == learned:
                return result

    def evaluate(self, constraint: Constraint, subject: Any) -> ConstraintResult:
        """Evaluate once.

        The constraints that wait for the result of a part are kept in a
        list, so nested data does not use the host's stack.
        """

        waiting: list[_Parts] = []

        while True:
            found = constraint._evaluate(subject, self)
            result = None

            if isinstance(found, ConstraintResult):
                result = found
            else:
                waiting.append(found)

            while waiting:
                try:
                    constraint, subject = waiting[-1].send(result)
                    break
                except StopIteration as finished:
                    waiting.pop()
                    result = finished.value
            else:
                assert result is not None
                return result

    def named(self, entity: EntityID, subject: Any) -> _Parts:
        key = entity, id(subject)

        if key in self._known:
            return self._known[key]

        definition = self.definition(entity)

        if definition is None or key in self._visited:
            return ConstraintResult.UNKNOWN

        self._visited.add(key)
        result = yield definition, subject

        if result.is_known:
            self._known[key] = result

        return result

    def step(self) -> bool:
        if self.remaining is None:
            return True

        if self.remaining == 0:
            return False

        self.remaining -= 1
        return True

    def definition(self, entity: EntityID) -> Constraint | None:
        """The constraint that ``entity`` holds in the state, if any."""

        if entity not in self._definitions:
            value = None if self.state is None else self.state.values.get(entity)
            self._definitions[entity] = None if value is None else constraint_of(value)

        return self._definitions[entity]


class Constraint(SemanticRecord):
    """A constraint represented as a semantic value.

    Semantic constraints have canonical identity, so they can appear in
    program state. Equality and hashing use canonical serialization.
    """

    _name = ""

    def evaluate(
        self,
        subject: Any,
        context: EvaluationContext | None = None,
        state: State | None = None,
    ) -> ConstraintResult:
        """Evaluate against a subject, which is canonicalized first.

        ``state`` gives names their meaning (``Named``).
        """

        return _Evaluation(context or EvaluationContext(), state).run(
            self,
            canonicalize(subject),
        )

    def _evaluate(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult | _Parts:
        if not evaluation.step():
            return ConstraintResult.UNKNOWN

        return self._check(subject, evaluation)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult | _Parts:
        """The result, or a generator that asks for the results of parts."""

        raise NotImplementedError

    def _payload(self) -> tuple[Any, ...]:
        raise NotImplementedError

    def canonical_node(self) -> CanonicalNode:
        return _node("constraint", (self._name, *self._payload()))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Constraint):
            return NotImplemented

        return canonical_serialize(self) == canonical_serialize(other)

    def __hash__(self) -> int:
        return hash(canonical_serialize(self))

    @staticmethod
    def from_content(content: Any) -> "Constraint":
        """Rebuild a semantic constraint from its canonical content."""

        if not (
            isinstance(content, CanonicalNode)
            and content[1] == "constraint"
        ):
            raise ValueError("content is not a semantic constraint")

        name, *payload = content[2]

        if name == "is_kind":
            return IsKind(*payload)

        if name == "int_range":
            return IntRange(*payload)

        if name == "length":
            return Length(*payload)

        if name == "one_of":
            return OneOf(*payload[0])

        if name == "all_of":
            return AllOf(
                *(Constraint.from_content(part) for part in payload[0])
            )

        if name == "any_of":
            return AnyOf(
                *(Constraint.from_content(part) for part in payload[0])
            )

        if name == "not":
            return Not(Constraint.from_content(payload[0]))

        if name == "role":
            return Role(payload[0], Constraint.from_content(payload[1]))

        if name == "part":
            return Part(payload[0], Constraint.from_content(payload[1]))

        if name == "rest":
            return Rest(payload[0], Constraint.from_content(payload[1]))

        if name == "external":
            return External(*payload)

        if name == "named":
            if len(payload) != 1 or kind_of(payload[0]) != "entity_id":
                raise ValueError("a constraint is named by one entity")

            return Named(EntityID(payload[0][2]))

        raise ValueError(f"unknown semantic constraint: {name}")


def constraint_of(value: Value) -> Constraint | None:
    """The constraint a value holds, or None. The record is kept with the
    value, like the decoded relation (relations.relation_of): values are
    immutable, so it can never disagree with the content."""

    if kind_of(value.content) != "constraint":
        return None

    found = value.__dict__.get("_constraint")

    if found is None:
        found = Constraint.from_content(value.content)
        object.__setattr__(value, "_constraint", found)

    return found


def _result(condition: bool) -> ConstraintResult:
    return (
        ConstraintResult.SATISFIED
        if condition
        else ConstraintResult.VIOLATED
    )


def _check_bound(value: Any, name: str) -> None:
    if value is not None and (
        isinstance(value, bool) or not isinstance(value, int)
    ):
        raise TypeError(f"{name} must be an integer or None")


@dataclass(frozen=True, eq=False)
class IsKind(Constraint):
    """The subject has the given semantic kind (``bool`` is not ``int``)."""

    kind: str
    _name = "is_kind"

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown kind: {self.kind!r}")

    def _payload(self) -> tuple[Any, ...]:
        return (self.kind,)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult:
        return _result(kind_of(subject) == self.kind)


@dataclass(frozen=True, eq=False)
class IntRange(Constraint):
    """The subject is an integer within inclusive bounds."""

    min: int | None = None
    max: int | None = None
    _name = "int_range"

    def __post_init__(self) -> None:
        _check_bound(self.min, "min")
        _check_bound(self.max, "max")

        if (
            self.min is not None
            and self.max is not None
            and self.min > self.max
        ):
            raise ValueError("min must not exceed max")

    def _payload(self) -> tuple[Any, ...]:
        return (self.min, self.max)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult:
        if kind_of(subject) != "int":
            return ConstraintResult.VIOLATED

        return _result(
            (self.min is None or subject >= self.min)
            and (self.max is None or subject <= self.max)
        )


@dataclass(frozen=True, eq=False)
class Length(Constraint):
    """The subject's length is within inclusive bounds.

    Length applies to text (code points), bytes, tuples, lists, and maps
    (entries). Other kinds violate the constraint.
    """

    min: int = 0
    max: int | None = None
    _name = "length"

    def __post_init__(self) -> None:
        _check_bound(self.min, "min")
        _check_bound(self.max, "max")

        if self.min is None or self.min < 0:
            raise ValueError("min must be a non-negative integer")

        if self.max is not None and self.min > self.max:
            raise ValueError("min must not exceed max")

    def _payload(self) -> tuple[Any, ...]:
        return (self.min, self.max)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult:
        kind = kind_of(subject)

        if kind == "str":
            length = len(subject)
        elif kind == "bytes":
            length = len(subject[2]) // 2
        elif kind in ("tuple", "list", "map"):
            length = len(subject[2])
        else:
            return ConstraintResult.VIOLATED

        return _result(
            length >= self.min
            and (self.max is None or length <= self.max)
        )


def _set_of_contents(values: tuple[Any, ...]) -> tuple[Any, ...]:
    unique = {
        canonical_serialize(canonical): canonical
        for canonical in (canonicalize(value) for value in values)
    }

    return tuple(unique[key] for key in sorted(unique))


def _outline(content: Any) -> tuple[str, int]:
    """The kind and the number of parts, which equal contents share."""

    nested = isinstance(content, CanonicalNode) and isinstance(content[2], tuple)
    return kind_of(content), len(content[2]) if nested else 0


@dataclass(frozen=True, eq=False, init=False)
class OneOf(Constraint):
    """The subject is semantically equal to one of the given values."""

    values: tuple[Any, ...]
    _name = "one_of"

    def __init__(self, *values: Any) -> None:
        object.__setattr__(self, "values", _set_of_contents(values))

    def _payload(self) -> tuple[Any, ...]:
        return (self.values,)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult:
        # Most answers need no serialization, which would read all of a
        # nested subject again at each of its levels.
        outline = _outline(subject)
        alike = [value for value in self.values if _outline(value) == outline]

        if not alike:
            return ConstraintResult.VIOLATED

        encoded = canonical_serialize(subject)

        return _result(
            any(
                canonical_serialize(value) == encoded
                for value in alike
            )
        )


def _set_of_constraints(
    parts: tuple[Constraint, ...],
) -> tuple[Constraint, ...]:
    for part in parts:
        if not isinstance(part, Constraint):
            raise TypeError("components must be semantic constraints")

    unique = {
        canonical_serialize(part): part
        for part in parts
    }

    return tuple(unique[key] for key in sorted(unique))


@dataclass(frozen=True, eq=False, init=False)
class AllOf(Constraint):
    """Conjunction under strong Kleene logic (constraint_model.md §9)."""

    parts: tuple[Constraint, ...]
    _name = "all_of"

    def __init__(self, *parts: Constraint) -> None:
        object.__setattr__(
            self,
            "parts",
            _set_of_constraints(parts),
        )

    def _payload(self) -> tuple[Any, ...]:
        return (
            tuple(
                part.canonical_node()
                for part in self.parts
            ),
        )

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        unknown = False

        for part in self.parts:
            result = yield part, subject

            if result is ConstraintResult.VIOLATED:
                return result

            if result is ConstraintResult.UNKNOWN:
                unknown = True

        return (
            ConstraintResult.UNKNOWN
            if unknown
            else ConstraintResult.SATISFIED
        )


@dataclass(frozen=True, eq=False, init=False)
class AnyOf(Constraint):
    """Disjunction under strong Kleene logic (constraint_model.md §9)."""

    parts: tuple[Constraint, ...]
    _name = "any_of"

    def __init__(self, *parts: Constraint) -> None:
        object.__setattr__(
            self,
            "parts",
            _set_of_constraints(parts),
        )

    def _payload(self) -> tuple[Any, ...]:
        return (
            tuple(
                part.canonical_node()
                for part in self.parts
            ),
        )

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        unknown = False

        for part in self.parts:
            result = yield part, subject

            if result is ConstraintResult.SATISFIED:
                return result

            if result is ConstraintResult.UNKNOWN:
                unknown = True

        return (
            ConstraintResult.UNKNOWN
            if unknown
            else ConstraintResult.VIOLATED
        )


@dataclass(frozen=True, eq=False)
class Not(Constraint):
    """Negation: swaps Satisfied and Violated; Unknown stays Unknown."""

    part: Constraint
    _name = "not"

    def __post_init__(self) -> None:
        if not isinstance(self.part, Constraint):
            raise TypeError("component must be a semantic constraint")

    def _payload(self) -> tuple[Any, ...]:
        return (self.part.canonical_node(),)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        result = yield self.part, subject

        if result is ConstraintResult.SATISFIED:
            return ConstraintResult.VIOLATED

        if result is ConstraintResult.VIOLATED:
            return ConstraintResult.SATISFIED

        return result


@dataclass(frozen=True, eq=False)
class Role(Constraint):
    """The content of one role in a role map satisfies a constraint.

    The subject of a constraint relation maps role names to endpoint content
    (relation_model.md section 7). A subject that is not a map, or has no
    such role, violates the constraint.
    """

    name: str
    part: Constraint
    _name = "role"

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise TypeError("role name must be a non-empty string")

        if not isinstance(self.part, Constraint):
            raise TypeError("component must be a semantic constraint")

    def _payload(self) -> tuple[Any, ...]:
        return (
            self.name,
            self.part.canonical_node(),
        )

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        if kind_of(subject) != "map":
            return ConstraintResult.VIOLATED

        for key, content in subject[2]:
            if key == self.name:
                return (yield self.part, content)

        return ConstraintResult.VIOLATED


@dataclass(frozen=True, eq=False)
class External(Constraint):
    """A named constraint evaluated by an executable evaluator.

    The evaluator is looked up in the evaluation context and receives the
    canonical subject. Without a registered evaluator the result is
    ``UNKNOWN``: the constraint is meaningful, but nothing available can
    establish it.
    """

    name: str
    _name = "external"

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise TypeError(
                "external constraint name must be a non-empty string"
            )

    def _payload(self) -> tuple[Any, ...]:
        return (self.name,)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> ConstraintResult:
        evaluator = evaluation.context.externals.get(self.name)

        if evaluator is None:
            return ConstraintResult.UNKNOWN

        # The host boundary is the call into the evaluator, whatever its
        # Evaluator subtype implements: an exception escaping it is a failure
        # of the model, never of the program (_HOST_FAILURES).
        try:
            return evaluator.evaluate(subject)
        except BaseException as exc:
            _record_host_failure(exc)
            raise


def _check_position(value: Any, part: Any) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("a tuple position must be an integer")

    if value < 0:
        raise ValueError("a tuple position must not be negative")

    if not isinstance(part, Constraint):
        raise TypeError("component must be a semantic constraint")


@dataclass(frozen=True, eq=False)
class Part(Constraint):
    """The part of a tuple at one position satisfies a constraint.

    A subject that is not a tuple, or has no such part, violates the
    constraint. Positions count from zero.
    """

    at: int
    part: Constraint
    _name = "part"

    def __post_init__(self) -> None:
        _check_position(self.at, self.part)

    def _payload(self) -> tuple[Any, ...]:
        return (self.at, self.part.canonical_node())

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        if kind_of(subject) != "tuple" or self.at >= len(subject[2]):
            return ConstraintResult.VIOLATED

        return (yield self.part, subject[2][self.at])


@dataclass(frozen=True, eq=False)
class Rest(Constraint):
    """Every part of a tuple from one position on satisfies a constraint.

    It is a conjunction over the parts, in order: the first violated part
    decides. A tuple without such parts satisfies it, and a subject that is
    not a tuple violates it.
    """

    start: int
    part: Constraint
    _name = "rest"

    def __post_init__(self) -> None:
        _check_position(self.start, self.part)

    def _payload(self) -> tuple[Any, ...]:
        return (self.start, self.part.canonical_node())

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        if kind_of(subject) != "tuple":
            return ConstraintResult.VIOLATED

        unknown = False

        for item in subject[2][self.start:]:
            result = yield self.part, item

            if result is ConstraintResult.VIOLATED:
                return result

            if result is ConstraintResult.UNKNOWN:
                unknown = True

        return (
            ConstraintResult.UNKNOWN
            if unknown
            else ConstraintResult.SATISFIED
        )


@dataclass(frozen=True, eq=False)
class Named(Constraint):
    """The constraint that an entity holds in the state of the evaluation.

    The name is the identity; each state gives it a meaning, so one version
    of a definition is never confused with another. The result is
    ``UNKNOWN`` without a state, without such a definition, and where it
    depends only on itself.
    """

    entity: EntityID
    _name = "named"

    def __post_init__(self) -> None:
        if not isinstance(self.entity, EntityID):
            raise TypeError("a constraint is named by an EntityID")

    def _payload(self) -> tuple[Any, ...]:
        return (canonicalize(self.entity),)

    def _check(
        self,
        subject: Any,
        evaluation: _Evaluation,
    ) -> _Parts:
        return evaluation.named(self.entity, subject)
