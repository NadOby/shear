# SHEAR language principles

Owner decisions, 2026-12-27, GH-202. These govern future design. The
[executable baseline](language_baseline.md) still specifies today's subset.
Changes to observable behavior require their own decisions and tests.

## A program can understand and change itself

The semantic graph is authoritative. Each standalone program should carry
its full SHEAR compiler, primarily to modify itself and also to compile
other programs and libraries. A library distributed for use by a program
may omit the compiler. Physical packaging remains open.

SHEAR is a language construction environment. Programs can define syntax,
semantic extensions and compilation strategies in SHEAR. Choose forms for
their purpose. Familiarity alone neither selects nor disqualifies a form.
Agents are the primary audience. Humans should find ordinary tasks easy
to learn and read. Reveal complexity as needed.

Every layer must support inspection within the observer's authority,
including the compiler, effective rules, their origins and transformation
evidence. Inspection confers no right to modify. Language defaults must
be explicit. Programs, modules and individual entities can refine them
within their authority and inherited obligations. A default must be
distinguishable from an invariant.

## Contracts and knowledge

Every object and function has a contract. Types are a category of contract.
A programmer need only spell out what the context does not adequately
express. Distinguish declarations, language implications and properties
inferred from a particular implementation. Permit explicit refinement of
defaults. Preserve stronger binding obligations.

For example, declaring two integer inputs and an integer result describes
a successful call. It does not establish that the call always succeeds.
If the body doubles an integer, a caller may depend on evenness. Record
that reliance separately from the evidence. Replacing doubling with
tripling calls for reassessing affected uses. An observation about a
remote provider may have much weaker support than a local proof. Neither
a dependency nor repeated observation creates a provider guarantee.

Contracts can describe structure, behavior, relationships, effects,
authority requirements, resource obligations and continuity. Keep temporal
properties in scope provisionally. Describing an obligation does not prove
it or grant permission. The contract governs when evidence is required
and how uncertainty is handled. An environment may demand more assurance.
Unknown remains distinct from success and failure. Failures should be
inspectable, including their origin, propagation and recovery rules.
Provide predictable defaults even when recovery is impossible.

## Lifetime and deployment

Ownership is structural. Knowing an identity does not keep a resource
alive, transfer ownership or grant access. Reclaim memory deterministically
when no longer in use, without a garbage collector. Ownership governs
release. Contracts may express lifetime obligations and regions may
optimize them. The reclamation algorithm remains open.

Keep historical resources while legitimate users need them, including
operations underway across activation. State additional retention rules
explicitly where needed. Allow independent release where safe. Serialization
is desirable where meaningful. Restoring a description cannot guarantee
restoration of external resources.

Target minimal hosted environments and eventually bare metal, including
RISC-V. Performance is secondary to semantic obligations. A modular standard
library uses the same mechanisms as other libraries. Permissions can differ.
External accelerators, numerical libraries, databases and image libraries
can supply implementations under contracts.

## Execution and evolution

Concurrency is expressible. Parallelism, implementation and execution
location can be selected automatically within effective contracts. A graph
may span machines. Remote control, availability, consistency and recovery
limits must be visible. Require hard distributed atomicity explicitly.
Define predictable defaults before enabling distribution. Existing local
activation guarantees stand.

Optimizers can change derived code while preserving effective contracts
and language invariants. Retain the original semantics and inspectable
justification. Revisit assumptions on change. Passing examples alone
cannot establish equivalence.

Existing rules govern authorization and validation before activation.
A replacement cannot authorize itself. Keep the foundational kernel small.
Some changes may require quiescence, migration or offline reconstruction.
Understanding an older graph need not imply the ability to execute it.
Preserve its semantics until explicit migration. Compatible generations
may interact through contracts.

## Boundaries for development

- Keep an independently reconstructible foundation alongside ordinary
  self-hosting. The [hosted bootstrap](hosted_bootstrap.md) demonstrates
  rebuilding with Python services. Full native reconstruction remains open.
  Follow [D3](roadmap.md#decision-d3-hosted-execution-route) for LLVM first.
- Resolve type satisfaction, refinement and evidence before committing
  to a type system. Parameterized contracts as generics remain a hypothesis.
  Use #195 to examine provider obligations before #194. Keep #57's host
  effects boundary explicit. #135 and #136 cover evaluator cost and adoption.
- Resolve ownership across active versions before choosing a native heap
  model. Revisit #61 and #62 with record layout. No retention duration,
  reference-counting scheme or distributed consistency default is selected.
- Apply inspectability to #199, #192 and #193. No CLI, syntax, permanent
  build interface or new backend follows from these principles.

## Maintaining the decision record

Keep owner decisions here and operational definitions in the relevant
specification. Keep current support in the executable baseline and linked
experiments. Use the active roadmap for dependencies and the handoff for
temporary state. A later direct machine-code producer and SHEAR-authored
build tooling are longer-term goals. Neither selects a new backend or
replaces today's build route.

When a decision or milestone changes, check the README, specification,
roadmap and handoff for contradictory claims. Correct local drift in the
same change when in scope. Alert the owner when conflicting normative
sources, duplicated rules or recurring stale guidance make it difficult
to establish which behavior governs. Give examples and recommend the
smallest useful rewrite before reorganizing the documentation.
