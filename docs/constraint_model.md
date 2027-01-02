# Constraint Model

This document defines the current semantic model for constraints in SHEAR.

Most of it is implemented. Section 20 says what the Python reference model
provides and what is future work. The types in program text are constraints
([syntax.md](syntax.md)). The types of function calls are proven before a
program runs ([checked_types.md](checked_types.md)). The types of cells are
checked when the program is loaded or activated and when a cell is written.

## 1. Constraints as semantic values

A constraint is an immutable semantic value representing a proposition about
one or more semantic values.

Conceptually:

    Constraint(subject) -> result

The constraint itself does not contain evaluation state.

Types are also semantic values and may participate in constraint-based
reasoning.

Constraints may therefore describe properties of:

- values;
- entities;
- states;
- types;
- relations;
- transformations;
- other semantic values.

A constraint describes validity or knowledge about its subject. It does not
describe an operation that changes the subject.

## 2. Constraint evaluation

Constraint evaluation is an operation that applies a constraint to a subject
under some evaluation context.

Conceptually:

    Constraint
        +
    subject
        +
    evaluation context
        +
    applicable resources
        ->
    ConstraintResult

Evaluation is separate from the constraint itself.

Evaluating a constraint does not mutate the constraint or the subject.

In the reference model the context holds registered evaluators and an optional
budget. The state is a separate argument (section 20). Further evaluation
conditions are not specified.

## 3. Three-valued evaluation

Constraint evaluation has three semantic outcomes:

    Satisfied
    Violated
    Unknown

`Unknown` is a first-class result.

It does not mean that the constraint is false.

It means that the system has not established either satisfaction or violation
under the applicable evaluation conditions.

The three outcomes are semantically distinct:

    Satisfied
        satisfaction has been established

    Violated
        violation has been established

    Unknown
        neither has been established

Unknown must not be silently converted into either of the definitive
outcomes.

## 4. Why Unknown exists

Semantic computation may be:

- expensive;
- incomplete;
- externally dependent;
- resource-bounded;
- dependent on unavailable information;
- dependent on unresolved semantic relationships.

The system must therefore distinguish:

    proven satisfied
    proven violated
    not established

Treating the third case as either success or failure would lose information
about the limits of available knowledge.

Unknown therefore represents an epistemic state, not a third truth value
equivalent to false.

## 5. Evaluation conditions and budgets

Constraint evaluation may depend on explicit evaluation conditions.

Potentially expensive semantic computation may also be subject to explicit
budgets.

Possible budget dimensions include:

- computation steps;
- memory;
- recursion depth;
- graph expansion;
- transformation count;
- optional wall-clock time.

The reference model implements a computation-step budget: each evaluated
constraint node consumes one step. The other dimensions are not specified.

The budget counts constraint nodes only. An External constraint consumes one
step, but the evaluator it calls is not bounded by the budget: an evaluator
that does not terminate prevents evaluation from terminating. Bounding
evaluators needs a cooperative mechanism that the model does not yet define.

Where an applicable evaluation condition or budget prevents a definitive
constraint result from being established, the result is `Unknown`.

A budget does not itself establish violation.

For example:

    evaluation exhausted budget
        ->
    Unknown

not:

    evaluation exhausted budget
        ->
    Violated

## 6. Evidence

Constraint evaluation may rely on evidence such as:

- structural facts;
- computed results;
- previously established constraints;
- metaprogram-generated evidence;
- certificates;
- analysis results;
- transformation references.

Evidence is information used to establish a result.

Evidence is distinct from the result it supports.

Conceptually:

    evidence
        +
    evaluation rules
        ->
    ConstraintResult

The current model does not yet define a canonical evidence representation.

A future evidence model must not make evidence indistinguishable from the
truth or knowledge claim that it supports.

## 7. Constraint identity

A constraint is a semantic value and therefore participates in the SHEAR
identity model.

Constraint identity must be independent of mutable evaluation state.

Evaluation results, caches, resource consumption, and runtime evaluation state
must not change the identity of the constraint.

In the current reference model, a semantic constraint has a tagged canonical
representation. Its identity follows from canonical serialization, like any
other semantic value, so constraints can appear in program state.

## 8. Constraint immutability

Constraints are immutable.

Creating a different constraint produces a different semantic value.

Evaluating a constraint does not modify it.

Updating information relevant to a constraint therefore produces another
semantic object rather than mutating the existing constraint.

This is consistent with the general SHEAR rule that semantic state and
semantic values are immutable by default.

Physical implementations may use:

- structural sharing;
- interning;
- caching;
- lazy evaluation;
- compact representations;

provided that observable semantic behaviour remains equivalent to the
immutable model.

## 9. Constraint composition

Constraints may be composed into larger constraints.

The composition itself is a new immutable semantic value.

The model supports logical composition:

    AND
    OR
    NOT

Composition must preserve the distinction between:

    Satisfied
    Violated
    Unknown

In particular, an implementation must not collapse an unresolved component
into a definitive result merely because a definitive result would be
convenient.

The composition rules are those of strong Kleene logic. A composed result is
definitive only when it holds for every possible resolution of its `Unknown`
components:

    AND (all of)
        Violated   if any component is Violated
        Satisfied  if every component is Satisfied
        Unknown    otherwise

    OR (any of)
        Satisfied  if any component is Satisfied
        Violated   if every component is Violated
        Unknown    otherwise

    NOT
        Satisfied  ↔  Violated
        Unknown    →  Unknown

For example, `Violated AND Unknown` is `Violated`: whatever the unknown
component turns out to be, the conjunction cannot be satisfied. `Satisfied
AND Unknown` stays `Unknown`.

An empty AND is `Satisfied`; an empty OR is `Violated`.

AND and OR are commutative and idempotent, so their components have set
semantics: the order and repetition of components do not affect constraint
identity.

## 10. Constraint dependencies

A constraint may depend on other constraints.

For example:

    ValidOwnership
        depends on
    AcyclicOwnership
    UniqueOwner

Dependencies are semantic relationships.

They must not be confused with evaluation history.

A dependency may be evaluated independently and its result may be used as
evidence for another constraint.

In the reference model a constraint depends on another by containing it or by
naming it with `Named` (section 20). Using the result of one constraint as
evidence for another is not implemented.

## 11. Constraints and types

Types are semantic values.

A type relationship may therefore be expressed through constraints rather than
requiring every type-system rule to be an unrelated primitive mechanism.

Conceptually:

    value
      |
      v
    constraint
      |
      v
    Satisfied / Violated / Unknown

In program text a type is a constraint: `int in 0..` is `IntRange`, and records
and variants are built from `AllOf`, `AnyOf`, `Length`, `Part` and `Rest`. A
declared type is a constraint in the state, and `Named` refers to it.

This does not imply that every type-system operation must be implemented as an
ordinary runtime constraint evaluation. The types of function calls are proven
before the program runs, without evaluating the constraint for each value.

## 12. Constraints and contracts

Contracts may contain requirements and guarantees.

Conceptually:

    Contract
       |
       +--> requirements -> Constraint
       |
       +--> guarantees  -> Constraint

A requirement and a guarantee are contextual roles for constraints. They do
not require two unrelated predicate systems.

A constraint may exist independently of any contract.

Contracts therefore build on the constraint model rather than replacing it.

For functions, the types are constraints. The conditions in a `with` block are
pure expressions instead, because they relate several values.

See the [contract model](contract_model.md).

## 13. Constraints and transformations

Transformations may provide information relevant to constraints.

For example, a transformation may establish structural relationships between
entities that a later constraint evaluation can use as evidence.

Transformation mappings are not themselves automatically truth values.

The semantic meaning of information obtained from a transformation must be
defined by the relevant constraint.

A transformation does not automatically prove that a constraint is preserved.

For example:

    constraint holds in S₀
        +
    transformation S₀ -> S₁
        !=
    constraint holds in S₁

Preservation must be established explicitly by the applicable semantic rules
or analysis.

## 14. Constraint preservation across transformations

A constraint may be evaluated before and after a transformation.

Possible knowledge about preservation includes:

    Preserved
    Broken
    Unknown

These are statements about knowledge of the relationship between the
constraint and the transformation.

They are not replacements for the ordinary constraint results:

    Satisfied
    Violated
    Unknown

The exact preservation relation remains to be specified.

In particular, the current transformation model must not be extended with
implicit constraint-preservation semantics until those semantics are defined.

## 15. Constraint composition versus transformation composition

Constraint composition and transformation composition are different operations.

Constraint composition combines propositions.

Transformation composition combines explicit continuity information.

For example:

    Constraint A
    AND
    Constraint B

produces a constraint describing both propositions.

Whereas:

    A -> B
    B -> C

produces composed transformation continuity information:

    A -> C

The two forms of composition must not be conflated.

## 16. Constraints and semantic state

A constraint may describe a property of a semantic state.

For example:

    ValidState(S)

may establish that the values and ownership relation of `S` satisfy a
specified invariant.

Evaluation of the constraint does not alter `S`.

A state may satisfy a constraint independently of whether the state is
currently active.

State identity remains determined by semantic state content rather than by
constraint evaluation history.

## 17. Constraints and references

A constraint may describe properties involving references.

Reference validity itself is defined by the reference model.

A constraint may use that validity as a semantic fact, but constraint
evaluation must not silently alter reference semantics.

In particular:

    EntityID reuse
    state adjacency
    structural similarity

must not manufacture continuity merely because a constraint refers to related
entities.

Reference transfer remains an explicit transformation operation.

## 18. Constraint evaluation and ordinary computation

Not every semantic computation necessarily produces a three-valued result.

An ordinary semantic computation may produce:

- a semantic value;
- an explicitly defined error;
- another operation-specific result.

The three-valued constraint model is primarily relevant when the semantic
question is whether a proposition has been established.

Therefore:

    ordinary computation failure
        != automatically Unknown

and:

    constraint evaluation Unknown
        != ordinary execution failure

The semantics of ordinary computation errors belong to
[error_handling.md](error_handling.md). An effect model does not exist yet.

In the current reference model, an exception raised by an evaluator therefore
propagates out of constraint evaluation. It is an ordinary computation
failure, not `Unknown`.

## 19. Soundness principle

A system must not report `Satisfied` or `Violated` merely because an answer
could theoretically be obtained with unlimited computation.

A definitive result must be supported by the applicable evaluation rules and
available evidence.

The implementation may be incomplete while remaining semantically sound.

In particular:

    insufficient evidence
        ->
    Unknown

must be preferred to an unsupported definitive result.

## 20. Current implementation status

The Python reference model currently provides:

    ConstraintResult
        Satisfied, Violated, Unknown, and whether a result is decisive
        (is_known)

    Constraint
        base of all constraints, which are semantic values:
        IsKind, IntRange, Length, OneOf       primitive constraints
        AllOf, AnyOf, Not                     composition (section 9)
        Role                                  one role of a role map
        Part, Rest                            the parts of a tuple (below)
        Named                                 the constraint that an entity
                                              holds in the state (below)
        External                              a named constraint evaluated
                                              by an Evaluator

    EvaluationContext
        registered evaluators for External constraints and an optional
        computation-step budget

    Evaluator
        an executable evaluator wrapping a Python predicate; it is not a
        semantic value and is referenced by name through External

Constraints are semantic values with canonical identity and can appear in
program state. An External constraint without a registered
evaluator evaluates to Unknown, as does evaluation that exhausts its budget.

`Part(at, C)` holds if the subject is a tuple with a part at position `at`
that satisfies C. Any other kind, or a missing part, violates it.
`Rest(start, C)` holds if the subject is a tuple and every part from `start`
on satisfies C. It is a conjunction over the parts in order, so it is
Satisfied without parts, stops at the first Violated part and otherwise is
Unknown if any part is. A shape of a tuple is a conjunction of these with
`Length`, and a type is a disjunction of shapes:

    ("lit", value)    AllOf(Length(2, 2), Part(0, OneOf("lit")))
    ("sum", int...)   AllOf(Part(0, OneOf("sum")), Rest(1, IsKind("int")))

`Named(entity)` holds if the subject satisfies the constraint that is the
value of `entity` in the state of the evaluation. Its identity is the name.
Each state gives the name a meaning, so a new version of a definition never
changes what the name meant in an earlier state. A definition may name itself
in a part, which describes nested data:

    Tree = AnyOf(IsKind("int"), AllOf(IsKind("tuple"), Rest(0, Named(Tree))))

`Constraint.evaluate` takes the state as an optional argument. A runtime
supplies the state that it loads, writes to, tries or activates. Activation
checks all cells and constraint relations against the destination state, so a
changed definition rejects an update whose content no longer fits.

A name is Unknown

- without a state, or if the state holds no constraint for the entity. A
  cell is not a definition: its content is not part of the state;
- where it depends only on itself: `T = AnyOf(IsKind("int"), T)` is
  Satisfied by 1 and Unknown for "a". The result is the least fixed point in
  the order of information, where Unknown lies below both answers.

Evaluation runs in passes. A pass evaluates a name at most once on each part
of the subject and counts it as Unknown where it is met again. A Satisfied or
Violated result is kept, and another pass follows only if the last one added
such a result and the answer is still Unknown. Evaluation therefore always
ends, and shapes that share a recursive part cost no more than separate ones.
A part that the subject uses in several places is one part, so the definition
of a name is evaluated on it once and the answer holds for all places. With a
budget, a subject that shares its parts can therefore get an answer where an
equal one without sharing stays Unknown.
Every use of a name takes one budget step, and so does every constraint of a
definition each time it is evaluated. An External evaluator may be called again
in a later pass.

A name is not a relation. An update that renames or removes a definition does
not rewrite the constraints that name it. The name is then Unknown, and the
update is rejected if a cell or constraint relation depends on it.

The reference model keeps the constraints that wait for a part in a list, not
on the host's stack. So data may be nested as deeply as memory allows, such as
a linked list with thousands of items.

The evaluators written in SHEAR are functions without access to the state.
They answer Unknown for every name, so an admission authority built on them
refuses such content.

Every subject is canonicalized before evaluation. Executable evaluators
therefore always receive canonical content, the same form as `Value.content`,
whether they are called directly or through External.

The following remain future work:

- constraint primitives over role maps beyond `Role` and `External`
  (constraints relating several entities are constraint relations; see
  relation_model.md section 7);
- evidence representation;
- evaluation conditions beyond registered evaluators;
- budget dimensions beyond computation steps;
- dependency evaluation;
- preservation analysis.

The absence of implementation must not be interpreted as an absence of the
semantic concept.

## 21. Unresolved areas

Decided since the first version of this document:

| Question | Answer |
| --- | --- |
| representation and identity | a tagged canonical value (sections 7 and 20) |
| composition and its three-valued rules | strong Kleene logic (section 9) |
| interaction with contracts of functions | types are constraints, conditions in a `with` block are pure expressions ([checked_types.md](checked_types.md)) |
| caching | the answers of `Named` are remembered within one evaluation, and arguments that fit their type normally also between calls ([checked_types.md](checked_types.md#3-values-from-outside)). A result is never part of the identity |

**Open:**

- evidence representation;
- evaluation conditions and budgets beyond those of section 20;
- implication between constraints as a semantic operation. The checker proves
  that what is known about a value implies a type, but a program cannot ask it;
- incremental constraint evaluation;
- interaction with equality;
- interaction with effects and capabilities;
- interaction with transformation preservation;
- formal soundness rules.

The constraint model does not currently require a separate first-class
predicate object. Whether predicates eventually become independently
represented semantic values remains open.

## 22. Design principles

The constraint system represents knowledge explicitly.

In particular:

    Unknown != Violated
    Unknown != Satisfied

A constraint is an immutable semantic value.

Constraint evaluation is separate from the constraint.

Evaluation state and cached results do not become part of constraint identity.

Evidence is distinct from the result established from that evidence.

Constraints may be reused by contracts and other semantic mechanisms.

Constraints do not automatically establish properties of future states or
transformations.

The language should preserve these distinctions rather than silently
converting lack of knowledge into a definitive semantic result.
