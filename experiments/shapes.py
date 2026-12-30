"""GH-290: names for constraints, to build types from.

See docs/experimental/GH-290-plan.md. A type is ordinary data: a disjunction of
shapes made from constraints on the parts of a tuple. ``bind`` ties each name to one version of its
definition, so equal constraints always mean the same.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

from shear import AllOf, AnyOf, ConstraintResult, Not, Part, Rest
from shear.canonical import canonical_serialize
from shear.constraints import Constraint, Role

DEFINITIONS = {}  # (name, version) -> bound constraint; the version is made from the content


@dataclass(frozen=True, eq=False)
class Named(Constraint):
    """The subject satisfies one version of a named definition. Unknown until bound."""

    name: str
    version: str | None = None
    _name = "named"

    def _payload(self):
        return self.name, self.version

    @property
    def definition(self):
        return DEFINITIONS[self.name, self.version]

    def _check(self, subject, evaluation):
        return ConstraintResult.UNKNOWN if self.version is None else self.definition._evaluate(subject, evaluation)


def inner(constraint):
    """The constraints directly inside, and how to make the same constraint from others."""
    match constraint:
        case AllOf() | AnyOf():
            return constraint.parts, type(constraint)
        case Not(part):
            return (part,), Not
        case Part(at, part):
            return (part,), lambda new: Part(at, new)
        case Rest(start, part):
            return (part,), lambda new: Rest(start, new)
        case Role(name, part):
            return (part,), lambda new: Role(name, new)
    return (), lambda: constraint


def unversioned(constraint):
    """The constraint with its names unbound: what stays the same when a type changes."""
    if isinstance(constraint, Named):
        return Named(constraint.name)
    parts, make = inner(constraint)
    return make(*map(unversioned, parts))


def names(constraint, below=True):
    """The unbound names used, without those below a part unless ``below``."""
    if isinstance(constraint, Named):
        return {constraint.name} if constraint.version is None else set()
    if not below and isinstance(constraint, (Part, Rest)):
        return set()
    return set().union(*(names(part, below) for part in inner(constraint)[0]))


def reachable(start, uses):
    seen, todo = set(), [*start]
    while todo:
        if (name := todo.pop()) not in seen:
            seen.add(name)
            todo += uses[name]
    return seen


def binder(types):
    """A function that binds the names of ``types`` in a constraint. Binding the same
    definitions again gives the same constraint, whatever else ``types`` holds."""
    uses = {name: names(constraint) for name, constraint in types.items()}
    direct = {name: names(constraint, below=False) for name, constraint in types.items()}
    if missing := set().union(*uses.values()) - types.keys():
        raise ValueError(f"no definition of {sorted(missing)}")
    for name in types:
        if name in reachable(direct[name], direct):
            raise ValueError(f"{name} contains itself outside a part")
    versions = {}
    for name in types:
        table = tuple((other, types[other]) for other in sorted(reachable({name}, uses)))
        versions[name] = sha256(canonical_serialize(table)).hexdigest()[:16]

    def bind(constraint):
        if constraint is None:
            return None
        if isinstance(constraint, Named):
            if constraint.version is not None:
                return constraint
            if constraint.name not in types:
                raise ValueError(f"no definition of {constraint.name}")
            return Named(constraint.name, versions[constraint.name])
        if not names(constraint):
            return constraint
        parts, make = inner(constraint)
        return make(*map(bind, parts))

    for name, constraint in types.items():
        if (name, versions[name]) not in DEFINITIONS:
            DEFINITIONS[name, versions[name]] = bind(constraint)
    return bind
