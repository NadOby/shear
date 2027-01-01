# SHEAR language principles

Owner decisions, first written down on 2026-12-27 (GH-202) and extended on
2027-01-01 (GH-339). These govern future design. The
[executable baseline](language_baseline.md) still specifies today's subset.
Changes to observable behavior require their own decisions and tests.

## A program can understand and change itself

The semantic graph is authoritative. Each standalone program should carry
its full SHEAR compiler, primarily to modify itself and also to compile
other programs and libraries. Physical packaging remains open.

A program can be stripped, so that it lacks the means to modify itself.
Examples are distributed libraries and modules that a larger program loads.
Stripping has levels, as in ordinary low-level development: without the
compiler, without comments, without debug information. A stripped program or
library can still be inspected.

- The contracts of the functions that others may call stay at every level.
  Without them nothing that a caller relies on could be proven.
- A module without a compiler can still be updated from outside, by a program
  that compiles the new version.
- A module can keep only the small proof checker. Then it can check the proofs
  of an update itself and does not have to trust the program that made it.

Which levels there are is open ([#341](https://github.com/NadOby/shear/issues/341)).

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

## The graph and its text

- The graph is the baseline. Text is only a view of it, in both directions.
  Each text form has one meaning in the graph, and the printer can choose the
  form from the graph alone. Text never adds or loses meaning.
- Lists are written `[a, ...b, c]` and instructions in capitals, such as
  `EVAL(x)`. More short forms may follow if they keep this rule.
- Comments will be kept in the graph ([#307](https://github.com/NadOby/shear/issues/307)).
  A comment belongs to what follows it.
- The language has no loop construct. A function whose last step calls itself
  is a loop.
- Division and remainder stay outside the core for now. They are
  [SHEAR functions](experimental/GH-317.md) with a proven result.
- Source files end in `.sr`.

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

How contracts work today is in [checked types and conditions](checked_types.md).
It follows these decisions:

- For now contracts are checked before a program runs. A check while it runs is for
  values that nobody can see earlier, such as those from outside, or where a
  function asks for it.
- What cannot be proven is refused by default. If a contract cannot be proven, write a
  weaker one that can and say what is missing.
- Every clause has a sane default. What is written replaces the default or is
  combined with it. A program may tighten or loosen a default for its own functions.
- A contract is an enriched composition of constraints. Both share their logic and its
  three results: Satisfied, Violated and Unknown.
- A violation is a structured error. It says which claim failed, where, and who
  must fix it.
- The compiler can [print every contract](checked_types.md#8-explaining-a-program)
  that it assumes, written or default, and how each claim was established.
- Types are data beside the code. Adding them leaves the code unchanged.
- Contracts do not become a language of their own inside SHEAR. Conditions are
  ordinary expressions, and new contract words need a real use.
- Later, finding a proof and checking it will be separate. A small checker written in
  SHEAR confirms the steps, so the search need not be trusted.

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

### Native code

- Native code should do without a heap. Memory use is worked out before a program
  runs where that is possible. Today the caller provides all storage, and its
  size is known before the call.
- If a size cannot be worked out, native compilation refuses the function unless
  a limit is declared or proven. The function still runs on the Python machine.
- The depth of a recursion is treated the same. It must be
  [proven](experimental/GH-359.md), or native code refuses the function.
- A program that builds a list of unknown size takes a limit from its caller and
  returns an ordinary result when it reaches it.
- A call from outside is checked once at the entrance and gives the same
  structured error as the hosted machine. Today this check runs in Python, and the
  caller must ask for it. The caller also
  [measures nested data](experimental/GH-359.md) there. Native code does not skip proven checks until a
  measurement shows that they matter.
- The change to native code is gradual. Python may translate the compiler ahead of
  time, and it stays to compare with. In the end
  native code should be able to do all that the routes on the Python machine can.
  [Which machine runs which instruction](bytecode.md#9-where-each-instruction-runs)
  shows the gaps.
- Programs that start by themselves wait until SHEAR makes them without Python.

### Targets and libraries

Target minimal hosted environments and eventually bare metal, including
RISC-V. Performance is secondary to semantic obligations. A modular standard
library uses the same mechanisms as other libraries. Permissions can differ.
It grows from use: a function enters it when at least two programs need it.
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
- The first user of SHEAR is SHEAR itself. Ordinary programs that run natively
  come before independence from Python. See the
  [order of work](roadmap_active.md#order-of-work).
- An idea for later and not a decision: SHEAR is in good shape when an agent, also a
  small one, can write a program of moderate size with only the compiler, its
  help, its errors and its tools.
- Types of parameters and results and conditions between them are decided
  and implemented. Refinement between contracts and types of function values are
  still open. Parameterized contracts as generics remain a hypothesis.
  Use #195 to examine provider obligations before #194. Keep #57's host
  effects boundary explicit. #135 and #136 cover evaluator cost and adoption.
- Resolve ownership across active versions before choosing a native heap
  model or letting native code replace its own functions. Revisit #61 and
  #62 with record layout. No retention duration, reference-counting scheme
  or distributed consistency default is selected.
- Apply inspectability to #199, #192 and #193. No CLI, further syntax, permanent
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
