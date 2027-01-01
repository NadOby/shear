# Roadmap

**Status: provisional.** This file retains the Workflow, architectural
decisions and historical task definitions. The current unfinished backlog,
priorities and dependencies are in [Active Roadmap](roadmap_active.md).
GitHub issues track individual tasks; `CHANGES.md` records outcomes.

## Workflow

**Decided.** Tasks have five responsibilities: Plan, Execute, Review,
Resolve and Publish. They are not mandatory separate phases or chats.
Execute is required when substantive work remains after Plan; Resolve
is required when Review findings need correction. Publish can be performed
in the same context as Execute or Plan, or by the owner, once independent
Review accepts the final deliverable. A fresh, independent Review is
mandatory; the context that produced a deliverable cannot certify it.
See AGENTS.md for model guidance and delegation limits.

The owner starts or resumes a role with "Plan task N", "Execute task N",
"Review task N", "Resolve task N" or "Publish task N". For unnumbered
issues, the same roles accept "Plan issue #123" and equivalent commands.
Every context verifies the checkout and reads the task issue and relevant
instructions. Read other files on demand. A fresh context gets a minimal
brief with current SHA, scope, invariants and required verification. The
active roadmap supplies priorities and dependencies when relevant. A handoff
records material decisions, state and next actions, not empty role
transitions; it is a checkpoint of claims, not evidence.

Run the local checks in [AGENTS.md](../AGENTS.md) while iterating.
Batch commits for CI at integration checkpoints. Review can inspect local
commits. Before a merge every CI job must have passed on the last commit, also
those that GitHub does not require.

**Decided.** No role may assume write access to GitHub or to the repository.
A role states in its reply what it needs to write, and when it lacks the
access it delivers the content in that reply instead: the findings, the
`handoff.md` text, the issue or PR title and body. The owner, or a later role
that has the access, records it. A role never reports something as recorded,
opened or pushed unless it checked. Review needs no write access at all: its
findings are its reply.

**Decided.** Work is tracked in GitHub issues. Unfinished numbered
roadmap tasks have issues labelled `task`; selected architectural
follow-ups may also appear in `roadmap_active.md` with their existing
`follow-up` labels. Other changes get an issue before work starts;
newly discovered follow-ups become issues labelled `follow-up`.
The active roadmap holds current priorities and dependencies. This
file retains Workflow, decisions and historical task definitions;
specifications hold design, `CHANGES.md` the log and `handoff.md`
the checkpoint between chats. Commits and PRs name their issue as
AGENTS.md describes.

**Decided.** A ticket updates every document about what it changes, in the same
pull request. Search the documents for the names and the old behaviour, also in
pages of other tickets that say "not yet" or "refused". The PR lists the pages.
Review checks them and searches again, and text that is now false is a finding
like a defect in code. In a record of an earlier ticket, keep the results and
correct only what the page says about the present. The documents are working material, so a separate search for outdated
text should rarely be needed.

**Decided.** Every part of the design and of this process needs a written answer to
"why?". [Questions to ask](questions.md) lists more, also for corner cases. Ask them
in each plan, and with a scan after each step of the order of work.

**Decided.** A Plan that already contains the full proposed deliverable
may go directly to independent Review, then Publish. State briefly why
no Execute work remains and name the reviewed commit. This shortcut is
available for specifications, tests, documentation and other complete
Plan deliverables, not only files of those types. Do not create no-op
implementation commits or handoffs to satisfy a role name. If implementation
or other substantive work remains, Execute must perform it. A skipped
stage does not relax frozen terminal acceptance, Plan-owned specification,
test or golden-record integrity, CI obligations or owner-controlled decisions.

**Decided.** Review takes place in a fresh context independent from the
context that produced the deliverable, whether during Plan or Execute.
It is read-only for that deliverable. The preparer may Resolve findings,
but substantive changes after Review require a new independent Review.
Publish is a finalization action following approval, not a distinct chat
requirement. Publication-only metadata (a changelog entry, handoff or PR
description) may be finalized after Review if it does not modify the
reviewed contract, implementation or evidence. Verify the final diff and
applicable CI before publishing or merging; do not claim unrun checks passed.

**Decided.** Every research, architecture, performance or implementation
task must produce an actionable conclusion, including when its bounded
result is negative or inconclusive. Distinguish the motivating question
from the bounded task contract. A task may satisfy its contract without
resolving the motivating question; neither a valid negative result nor an
inconclusive result is automatically an implementation defect.

Classify obstacles by the evidence that supports them:

- **Proven limitation:** a demonstrated restriction within an explicit
  scope. Do not generalize a bounded counterexample to all designs.
- **Missing capability:** an operation, semantic rule or integration
  facility absent from the tested system. Absence is not impossibility.
- **Architectural obstacle:** a demonstrated conflict with an invariant,
  required behavior or architectural objective. State the assumptions
  under which the conflict holds.
- **Implementation defect:** behavior that violates an applicable
  specification or acceptance contract. Distinguish it from an
  intentionally incomplete prototype and an unsupported experiment.

Hypotheses, untested alternatives and insufficient evidence remain
explicitly uncertain. These classifications supplement, rather than
replace, Review's existing finding categories and defect severities.

An actionable conclusion states what was established, what remains
unresolved, and the next implementation, experiment or owner decision.
Give the next action a priority and name its dependencies, or justify
why no further work should follow. A priority is a proposed ordering of
work, not a defect severity or an authorization to change architecture.
Retain the original falsifiable criteria, independent Review and
historical evidence. Do not require production changes merely to make a
negative experiment actionable, revise frozen acceptance criteria to
obtain a preferred result, or retroactively rewrite evidence.

**Provisional – pending independent Review.** For tasks depending on existing
language or architectural capabilities, Plan must:

- Trace requirements from the original vision through decided
  specifications, earlier experiments and current implementation.
  Vision alone does not establish a binding requirement.
- Identify critical prerequisites and inherited limitations.
  Classify each as demonstrated, exploratory, blocked or
  legitimately out of scope.
- Verify claimed existing capabilities with minimal executable
  witnesses. An unverified prerequisite must become an explicit
  experiment with a stopping condition, not an assumption.
- Check overlapping semantic concepts and operation names for
  human-facing ambiguity: accepted inputs, results, errors,
  effects and identity guarantees.
- Prefer clear names, including renames or prefixes where useful.
  Do not change settled semantics merely for naming consistency.

Plan may combine feasibility experiments with implementation when
that is the shortest decisive route. An unresolved prerequisite
cannot silently support claims of implementation readiness.

Independent Plan Review must check these dispositions against
source documentation, historical negative evidence and executable
behavior. Missing critical evidence blocks implementation approval
unless the Plan explicitly makes obtaining it the experiment.

Execute must return material contradictions to Plan and the owner,
not silently introduce workaround mechanisms or change semantics.

1. **Plan** (`Plan task N`). A fresh context, preferably using a strong
   reasoning model. No production changes.
   - Inspect the current repository rather than relying on earlier context;
     read `roadmap_active.md` for unfinished work, the historical roadmap
     entry when relevant, the task issue, applicable specifications,
     AGENTS.md and `handoff.md`.
   - Start with the architectural question, falsifiable decision criteria
     and the shortest high-information experiment. Minimize time and
     implementation to a decision, not merely task size. Prefer decisive
     end-to-end tests of plausible capabilities, even across module
     boundaries, over low-information microtasks. Split only when needed;
     identify dependencies and the immediate successor. Task 32 (#119)
     established integration feasibility; full equivalence remains #123.
   - Treat the roadmap entry as a goal to validate, not a recipe to obey:
     check that its assumptions still hold, and find contradictions,
     underspecified semantics, scope hazards and decisions that need the
     owner. Bring every decision that shapes the language to the owner,
     like D1, with options and a recommendation; make every other choice
     and mark it Provisional.
   - Establish the intended semantics, the exact scope, an implementation
     order where useful, falsifiable acceptance criteria where practical,
     the tests and invariants that must not change, and the decisions
     Execute must not make alone. A new layer gets an acceptance test that
     runs the existing corpora through it. Golden records the task
     intends to change are declared in `tests/golden_changes/GH-<n>.txt`.
   - Separately state the motivating question and the bounded acceptance
     or adoption criteria. Define what a positive, negative or
     inconclusive outcome can establish, what evidence distinguishes
     those outcomes, and which broader questions may remain unanswered.
     Pre-register discriminators and predictions where applicable.
     Do not make a negative result depend on completing an unlimited
     implementation, or let a bounded failure imply universal
     impossibility.
   - Name the important claims Review must verify independently, and keep
     required work apart from useful follow-ups.
   - Find the task's issue or provide its details for the owner to create.
     Numbered tasks use the `task` label; follow-ups retain `follow-up`.
     Update `roadmap_active.md` only when priorities or dependencies change.
     Do not duplicate authoritative issue specifications in the index.
   - Write the spec and acceptance tests on a branch `task/<n>-<name>`,
     and record the frozen Plan head and Plan-owned files in `handoff.md`.
     This is the contract for any later Execute and Review. Plan owns the
     acceptance tests, the specifications and the golden declarations as
     of that commit.
   - State whether substantive Execute work remains. When the Plan already
     contains the complete proposed deliverable, provide its evidence and
     request independent Review directly. Plan may not self-certify that
     its deliverable meets terminal acceptance.
2. **Execute** (`Execute task N`). An implementation-capable context,
   required when substantive work remains beyond Plan.
   - Implement the Plan contract, committing coherent steps, preserving
     settled semantics and the acceptance tests.
   - Make provisional choices only where the plan permits them. If the work
     shows the plan is materially wrong, do not redesign around it: return
     the decision to the owner or to a new Plan pass.
   - Report the bounded outcome separately from the status of the
     motivating question. Distinguish demonstrated limitations,
     missing capabilities, architectural obstacles and implementation
     defects. Identify unsupported or unexecuted acceptance scenarios
     instead of treating their rejection as successful execution.
     Record concrete evidence, unresolved hypotheses, candidate next
     actions and their prerequisites. Do not invent a replacement
     architecture or change frozen criteria to force a positive result.
   - Record in `handoff.md` the implementation state, provisional choices,
     verification performed, known limitations, mutation-survivor decisions
     and the claims Review must verify.
   - Execute does not certify its own implementation as correct.
3. **Review** (`Review task N`). A fresh context independent of the
   deliverable's preparer. Adversarial and read-only for the deliverable.
   - Fetch the current repository before judging anything. Read
     `handoff.md` as claims to check, not as evidence.
   - Verify the important claims independently against code, tests, docs,
     git history and diff, and CI, and check conformance with the Plan
     contract.
   - Verify the baseline, frozen Plan head and reviewed head against git
     history. When Execute occurred, diff the Plan head with the
     implementation head over Plan-owned files: acceptance tests,
     specifications and `tests/golden_changes/`. Every difference must
     be called out and justified against the Plan; an unexplained one is
     a blocking defect. When Execute was skipped, inspect the complete
     Plan deliverable against the baseline and frozen terminal acceptance;
     no implementation diff is required. In either path, check that:
     acceptance tests were not weakened, removed or bypassed; assertions and
     expected values were not relaxed to fit the implementation; production
     code has no special case that only satisfies the acceptance tests;
     specifications were not changed afterwards to legitimize the behaviour;
     golden declarations contain only the semantic changes Plan intended; and
     a material error in the Plan went back through Plan instead of being
     absorbed by Execute.
   - Look actively for false confidence: weakened or changed acceptance
     tests; test gaming or task-specific special cases in production code;
     self-referential or non-independent oracles; golden changes declared
     in `tests/golden_changes/` without a reason in the plan; incorrect
     mutation-survivor carry-over; CI gaps; accidental semantic or
     public-API changes; replay or reduction mistakes; documentation drift.
   - When `tests/mutation.py` or `tests/mutation_catalog_data/` changes,
     require a successful mutation campaign on the reviewed head.
     Verify that every affected classified survivor was selected,
     actually executed and survived; an engine change affects all
     classifications. Skipped survivors, timeouts, sampled coverage
     and ordinary green CI do not establish revalidation.
     Missing evidence blocks Review approval.
   - Classify each observation as a verified defect, a limitation, a
     hypothesis or documentation drift. Give each verified defect a severity
     from P0 to P3, its exact location, why it is a defect, a concrete
     failure mode or counterexample, and the smallest valid fix. Do not turn
     suspicion into a defect, and do not re-raise historical issues that the
     current code has fixed.
   - Independently check what each bounded outcome establishes and whether
     the motivating question remains open. Do not mistake missing
     functionality, absent integration or unexecuted scenarios for proof
     of architectural impossibility. Verify the evidence classification,
     proposed next action and its connection to the unresolved question.
     An unsupported conclusion or absent required disposition is a
     workflow finding; do not demand a production change solely to turn
     a valid negative result into a positive one.
   - Do not repair production code, tests or specifications. The findings
     are the reply; the owner or Resolve records them in `handoff.md` if
     they should outlive the chat.
4. **Resolve** (`Resolve task N`). An execution-capable context,
   needed only when Review identifies findings requiring correction.
   - Handle the findings one by one: fix a verified defect with the smallest
     valid change, or rebut it with concrete repository evidence.
   - Do not change Decided semantics, acceptance expectations or
     specifications to make a finding disappear; escalate such decisions to
     the owner.
   - Correct unsupported conclusions or missing actionable dispositions
     using the available evidence, or identify the additional evidence
     required. Do not alter historical experimental results.
   - Record the findings (from the Review's reply), fixes, rebuttals and
     unresolved findings in `handoff.md`.
   - A fresh Review pass follows every Resolve. Review and Resolve repeat
     until Review has no unresolved blocking finding.
5. **Publish** (`Publish task N`). Only after an independent Review has
   accepted the final deliverable. It may be performed in the same
   context as Execute or Plan, or by the owner, without a separate
   Publish chat.
   - Fetch current `main` and rebase the task branch if needed. Check
     that the reviewed contract, implementation and evidence have not
     changed substantively since the accepted Review; any such change,
     including a Plan-owned acceptance edit, requires renewed independent
     Review. Publication-only metadata may be added after Review when it
     does not alter the reviewed deliverable. Verify the final diff and
     applicable CI, reporting missing or pending checks accurately, and
     check that every finding is resolved or explicitly accepted as a
     non-blocking limitation.
   - For mutation-engine or survivor-catalog repins, verify that the
     accepted revalidation campaign matches the final PR head and
     covers every affected classified survivor. A later substantive
     change invalidates earlier evidence. Without sufficient evidence,
     do not merge.
   - An actionable conclusion does not replace terminal acceptance.
     A negative or inconclusive result may conclude a task only if it
     satisfies the frozen Plan's terminal acceptance criteria. Otherwise
     the task remains incomplete and returns to Plan for an explicitly
     revised contract, preserving the original criteria and evidence.
     An implementation task cannot be completed merely by reporting a
     useful failure or proposing further work.
   - State the bounded result, whether the motivating question is
     resolved, and the evidence supporting that distinction. If it
     remains open, identify the next concrete implementation, experiment
     or owner decision, its priority, dependencies and expected
     discriminator. Link an existing issue when it tracks that action;
     create a new `follow-up` issue only for genuinely new work.
     If a decision or prerequisite prevents scheduling, say so
     explicitly. Stopping or indefinitely deferring a substantive
     unresolved architectural question requires the owner's explicit
     approval; Publish may recommend that disposition.
     Publish cannot close with an unexamined capability gap or a merely
     descriptive negative verdict.
   - Open a ready PR (without PR access, give the owner its title and
     description) whose description closes the task's issue
     (`Closes #<n>`). GitHub issues and PRs are authoritative for task
     status and completion. Do not edit either roadmap merely to record
     completion; update the active index only when the actual backlog,
     priorities or dependencies change. Historical task definitions and
     frozen evidence remain unchanged. The PR states intentionally
     deferred limitations and follow-ups separately from defects;
     each follow-up links an existing tracking issue or receives a new
     `follow-up` issue.

The owner may explicitly delegate publication. Whoever publishes must
verify independent acceptance, required CI and feedback on the reviewed
head and report the outcome. Without delegated authority the owner
decides whether to merge.

A chat whose context grows heavy records the material state needed for
continuation in `handoff.md`. The next context starts from AGENTS.md,
this section and `handoff.md`. No handoff update is required merely
because a role label changes. Mutation campaigns run in CI, not in a chat.

## Decision D1: graph form is canonical

**Decided.** Code is stored as graph form: each expression node is a
relation entity owned by its function. Tuple bodies with links remain an
input format that converts into it.

The spike showed that code as graph works over the unchanged core. Editing
one node leaves every other node's `EntityID` and `VersionID` alone.
Renames come free from relation endpoint continuity, and the links relation
becomes redundant. The spike recommended a hybrid because installing code
was slower in a state with 3-5x more entities. That cost comes from `State`
re-serializing every entity's content to derive `StateID`, a core scaling
problem task 2 fixes. A hybrid would have meant two representations, two
interpreters and conversions in both directions, against a vision whose
first line is that the graph is the source of truth.

## Decision D2: compile to bytecode

**Decided.** Task 7 lowers graph form to a small bytecode, plain tuples of
instructions such as `ARG x`, `MUL`, `CALL f`, run by a VM with its own
explicit stack, rather than to Python closures. A SHEAR program can emit
bytecode as data, which the self-hosting milestone (task 8) needs; it
cannot emit Python closures. An explicit stack also removes the recursion
limit the corpus found (about 200 levels of non-tail recursion). The
bytecode is the executable IR layer of the syntax notes and the shape an
MLIR dialect could later map from.

## Decision D3: hosted execution route

**Decided** (task 29, PR #91). Adopt a hybrid architecture. The primary
hosted route executes authenticated, SHEAR-compiled per-node derived artifacts
on the existing host machine (route B), with compiler provenance, node/version
binding, structural admission and fail-closed execution. Retain the
SHEAR-written VM (route A) as an alternative implementation, independent
correctness reference and possible bootstrap component; full feature parity
and concurrent development of two production executors are not required.

Share the underlying semantic contracts, operation metadata, compiler pipeline
and executable IR where practical, plus runtime services such as identity,
version handling and activation. Keep route-specific execution machinery
separate. The shared layer must not make differential correctness checks
self-referential: retain independent behavioral oracles, including existing
host lowering in tests. Exact IR/adapter design and VM refactoring are
provisional; no broad VM rewrite is part of task 30 by default.

The semantic hypergraph remains canonical; executable forms are derived.
D3 selects the execution architecture, not the task-29 prototype. The current
Python machine, bytecode layout, admission implementation, caches and hashes
are replaceable, subject to preservation of SHEAR semantics, integrity,
provenance, identities and version-lifetime/activation guarantees. Keep future
coexistence and live replacement of runtimes possible; no concrete handover
mechanism is decided here. Admission authenticates origin and structure, not
arbitrary compiler correctness.

Task 29 did not demonstrate satisfactory route-B performance or complete
hosted bootstrap: its fixed cold-cost prediction failed at 179.126317 times
ordinary host execution, and compiler rebuilding was blocked at generation 0.
These measured limitations remain Task 30 inputs, not accepted operating costs.

**Long-term direction, not task-30 scope:** Linux-native code using LLVM as
the initial machine-code producer, with the possibility of compiling the
SHEAR VM itself. A custom MLIR dialect is optional, not required or selected.
Native execution and removal of Python are later milestones.

## Decision D4: hosted-bootstrap workload and boundary

**Decided** (owner, 2026-10-10; issue #92). Hosted bootstrap is staged.
Task 30 proves source-preserving compiler self-rebuilding and admitted
execution of a declared non-evolution subset of the existing corpus.
Task 31 completes the remaining self-modification and error canaries
and sustained live evolution. The compiler and the SHEAR-written VM may
continue evolving in task 31; full VM feature parity is not required.
Controlled host-orchestrated compiler generation changes in task 30
do not substitute for program-driven trial and activation in task 31.

Python may provide explicitly contracted, replaceable host services for
parsing and reconciliation, graph construction, `define` and continuity
inference, canonicalization, ownership, state/entity/version identity,
reflection, primitive data and callable operations, cells and constraints,
candidate trials, activation, error handling and version lifetime.
Fixed execution machinery remains hosted. This is an incremental path
toward a minimal host kernel, not a requirement to rewrite the semantic
runtime during tasks 30–31. Python may form compiler node descriptors
and generically decode compiler output, but may not synthesize instructions
attributed to SHEAR compilation.

A finite, inventoried bootstrap seed and its declared dependencies may
be host-lowered. Thereafter every executed program-code artifact must
originate in an observed SHEAR compiler invocation, be bound to its
semantic node and version, and pass D3's host-internal, fail-closed
admission. Transitive calls, indirect calls and closures cannot evade
provenance. No undeclared host lowering, compiler-shaped Python fallback
or arbitrary program-supplied bytecode is permitted. Fixed host machinery
and seed code must be identifiable; per-function wrappers are program
code, never exempt machinery.

Reuse existing per-node bytecode as provisional shared executable IR;
share concrete compiler/IR and semantic-runtime implementation where
practical, while preserving independent correctness oracles. Derived
chunks use explicit child `EntityID` references. Trusted artifact
metadata binds each node's `VersionID`, producer compiler generation,
artifact and relevant dependencies. No program-visible authority to
install chunks is added. `code` continues to observe the active version;
compilation uses explicitly pinned source-node descriptors. Reuse across
states is permitted only while node versions and dependencies remain
valid. Task 30 establishes safe invalidation; task 31 tests reuse across
activation, held frames, closures and retirement. The exact IR encoding,
dependency representation, verifier and cache layout remain provisional.
Host lowering stays a differential test oracle, not an admission check;
admission authenticates origin and structure, not semantic correctness.

**Provisional soft performance targets**, measured on named hardware:
compiler rebuild at most 10 s per generation (aspiration 1 s), and
small edit through preparation, admitted compilation and activation at
most 50 ms (aspiration 10 ms). Neither is a task acceptance gate.
Record initialization, production, admission, execution, verification,
activation, cold/warm conditions and untraced repeated observations
separately. Task 23's 0.510425 ms ordinary-host edit, task 29's
25.010713 ms non-equivalent candidate pipeline, and route-A rebuilds
of about 7.42–7.47 s are evidence anchors, not route-B predictions;
route B did not complete a compiler rebuild. Retain task 29's
falsified 179.126317-times cold-cost observation unchanged.

D4's staged task-30 workload differs from task 29's recommended full
workload. Plan Task 30 must therefore validate route B on its exact
declared workload, and task 31 must validate the live-evolution workload
before claiming the final milestone. Revisit D3 only if equivalent-work
evidence undermines its architecture. Canonical source, separate
candidate construction and activation, independent behavioral oracles,
and complete producer provenance remain mandatory.

## Decision D5: live candidates on the hosted route

**Decided** (owner, 2026-10-12; issue #67). Applied by task 31
(live_evolution.md section 3).

1. A candidate built by a running program is compiled by the image's
   retained compiler when the program runs `activate` or `trial`: after the
   host stages the candidate and before the switch, or before any candidate
   code runs in a trial. Unchanged nodes reuse their artifacts. A candidate
   becomes active only when every code node is admitted. The program does
   not install chunks (D4). Lazy or tiered production is Open: it is
   compatible with this rule if everything that can make a node fail to
   compile is decided before the switch.
2. A candidate that cannot be compiled or admitted is not activated or
   trialled. The runtime is unchanged and the run ends with
   `AdmissionRejected`, a host failure that `catch` cannot see.

Owner's direction for the same task: one instruction table shared as
metadata by admission, the host machine's tests and the SHEAR-written VM;
new VM instructions are follow-up #115.

Decided since: constraint relations see an owner endpoint with its owned
subtree (relation_model.md §7).

## A. Foundations

### 1. Canary corpus, tier 1 (handoff, independent)

**Done** (#20).

A library of small programs with expected results, in
`shear/examples/`. Every interpreter and representation must run them
unchanged, so the corpus gives differential tests when there are two.
Each program is data: a program state, an entry, and cases
`(args, expected result, expected cells)`. A self-modifying program may
also carry a scenario of runs and checks.

Tier 1 is what the current language can express: arithmetic and recursion
(factorial, fibonacci, gcd), side effects (a counter, an accumulator with a
constrained cell), control (if, seq, early rejection by a cell
constraint), and self-modification (compile and activate, trial before
activate, rename under continuity).

Programs the language cannot express yet are listed with the feature they
need. That list is the input for task 6.

Done when: the corpus runs under `lang.py` in one test module, with at
least 10 programs and a list of the missing features.

### 2. Cheap StateID (handoff)

**Done** (#19).

Derive `StateID` from each entity's `VersionID` (cached per `Value`) plus
ownership, instead of re-serializing every entity's content. `StateID`
stays derived from content and cannot be supplied; only its hash input
changes.

Done when: equal content gives an equal `StateID` and different content a
different one (seeded property test); the spike's `COMPILE(12)` install on
graph form is no slower than on `lang.py`; the full suite passes.

### 3. Creation places entities under an owner (handoff)

**Done** (#21).

Answers ownership_model.md §13, "how creation places a new entity under its
owner". The owner leans towards a guarantee of the transformation. A
transformation declares placements (new entity → owner) instead of
restating the whole destination ownership map, and removing an owner
removes what it owns. The spike needed this for every install.

Done when: `ownership_model.md` §13 marks the answer Decided, and
transformations can create and delete owned groups without supplying the
full ownership map.

## B. Code as graph

### 4. Adopt graph form (one session)

**Done** (#22).

Code is stored as graph form (D1). Tuple bodies with links become the input format
that converts into it, so `test_first_program.py`,
`test_metaprogramming.py` and `test_language_trials.py` keep running,
through the converter. The spike's leaf-node `self` role is replaced by
something the core supports directly. Operations on tuple values stay
available, while operations on code move to nodes. One interpreter
remains.

Done when: one interpreter runs the three acceptance suites and the tier 1
corpus; PR #17 is closed in favour of this task.

### 5. Node-level self-modification (handoff)

**Done** (#24).

`activate` and `trial` can target a single node, so hot swapping at the
language level has the same granularity as identity. This is the piece
the spike did not build.

Done when: a program replaces one subexpression of a running function, and
only that node's version changes.

### 6. Canary corpus, tier 2: data and higher order (handoff)

**Done** (#25).

Add what task 1 found missing, probably: taking tuples apart, local
bindings, and applying a function value. Then add programs for map, fold
and sort, plus a canary that swaps the sort implementation between two
runs while the data stays in a cell.

Done when: the tier 2 programs run, and the list of missing features is
updated.

## C. The payoff

### 7. Incremental compilation to bytecode (one session)

**Done** (#26). The design is in bytecode.md, which also records the answer to
the last question below: per-node caching is simpler than re-pointing
dependents and more precise, so per-node identity is paying for itself.

Lower graph form to bytecode (D2) and run it on a VM with an explicit
stack. The bytecode is cached as a derived artifact keyed by node version,
so after a self-modification only changed nodes are lowered again. The
corpus and the acceptance suites run unchanged on the VM, and the
non-tail recursion entry leaves `MISSING`. If caching per node version is
not simpler and more precise than re-pointing dependents per function,
record that per-node identity is not paying for itself.

### 8. Self-hosting milestone (one session)

**Done** (#30). The design is in self_hosting.md. The owner chose the scope:
the compiler emits bytecode as data and is checked against the host's;
what it emits is not run yet (task 10).

First, an operation that reads a function's code as data (input form or
nodes), so a program can see the code it compiles; today only the host has
`function_at`. Then write the lowering pass from task 7 in SHEAR itself:
a program recompiles and hot swaps part of itself with its own compiler.

### 9. A compiler pass that keeps continuity (one session)

**Done** (#31). The design is in constant_folding.md.

For example, constant folding written as a graph transformation that
declares its merges. Optimised, hot-swapped code keeps a mapping to its
source nodes, which a test checks. Independent of task 8.

### 10. A bytecode interpreter in SHEAR (one session)

**Done** (#32). The design is in vm_in_shear.md.

Owner's direction after task 8: "probably". A small VM written in the
language runs the chunks the compiler of task 8 emits, so a program compiles
itself and swaps in a function that runs its own emitted chunk. Needs a way
to call a function chosen at run time and to read a function by reference
(self_hosting.md sections 5 and 6).

## D. Human source

### 11. Text syntax, version 0 (handoff)

**Done** (#34). The design is in syntax.md.

A parser from text (syntax_notes.md, Direction A) into the input format and
a printer from graph form, import-only (syntax.md). Done when the corpus
round-trips through text by behaviour and by text, and the examples not
tagged self-modification render without `raw`.

## E. Continuity

After an outside review (owner-relayed): the project's distinctive claim is
semantic continuity, and continuity is specified where a transformation
declares it but not where it must be inferred, as in ordinary edits. So
the next wave makes continuity explicit before the reconciler.

### 12. Continuity corpus (handoff)

**Done** (#35). The design is in continuity_corpus.md; 11 cases
hold and 10 are gaps.

Cases with expected continuity for rename, move, insert, delete, split,
merge, fold, activate and upgrade (continuity_corpus.md). Cases that hold
today pin the current rules; cases that do not are recorded as gaps, and
become the input of task 13.

### 13. Continuity inference (one session)

**Done** (#36). The design is in continuity_inference.md; all 21
corpus cases hold.

Deterministic rules for continuity nobody declares: keeping unchanged
descendants in an edit, matching a new tree against an old one (an
ambiguous match gets a new identity, never a guess), moves across
functions, and merging or rejecting two transformations of the same state.
Done when the gaps of task 12 hold.

### 14. Where the graph earns its keep (one session)

**Done** (#37).

A short ledger comparing each capability of graph form with what an AST,
a symbol table and a dependency index would need, with the measurements
of tasks 7, 9, 12 and 13. Weak rows are recorded as such.

### 15. Reconciler (one session)

**Done** (#38). The name-resolution rules are in
name_resolution.md.

Text edits become transformations with continuity (task 13's rules), so
editing text keeps the identity of everything the edit does not touch.
Lexical and module name resolution are specified first.

### 16. Documentation coherence (one session)

**Done** (#40).

Correct mechanical documentation drift without changing semantics. Normalize
standalone `Decided`, `Provisional`, and `Open` status markers; check internal
Markdown links and numbered section references; and catch stale roadmap PR
markers. Documentation-only changes run the coherence checks in CI.

Substantive documentation/code mismatches are reported rather than silently
resolved.

Done when: the coherence tests pass, affected status markers are normalized,
and `CHANGES.md` records the sweep.

### 17. Closures (handoff)

**Implemented** (PR #41). The design is in closures.md.

Close the last remaining corpus gap: anonymous callable values with lexical
captures.

Keep `Function` as code-as-data for program construction and activation.
Introduce a distinct executable closure value containing code and its captured
lexical environment. `apply` and `applyv` accept closures as well as existing
function references.

Captures are by value when the closure is created and do not depend on the
caller's scope. A returned closure remains callable after its creating frame
has finished. Creating or calling a closure requires no activation capability.

`make_adder` and `compose` are corpus examples; closures can be passed,
returned, stored and captured as ordinary values; closure calls obey ordinary
arity and tail-call rules; continuity keeps closure code identities meaningful
across activation; the host and self-hosted compilers agree on closure
lowering; the SHEAR VM runs the emitted closure bytecode; and `MISSING` is
empty.

## F. Verification and architecture

### 18. Verification hardening (handoff)

**Implemented** (PR #42). The verification design and policy are in
verification_hardening.md; execution evidence is recorded in `CHANGES.md`
and the PR.

Strengthen the evidence that the semantic model is correct before changing
its architecture. This is broader than adversarial testing: combine
cross-boundary, differential, malformed-input, metamorphic, stateful,
bounded-exhaustive and mutation testing, with failure reduction into permanent
regressions.

Split the ordinary test suite, currently about 27–40 seconds, into meaningful
parallel CI lanes. Keep the full deterministic suite on every PR; give heavier
stateful, fuzzing and mutation campaigns separate budgets while keeping every
failure reproducible.

Done when: the verification boundaries are documented and exercised,
important independent implementations are differentially checked over
generated cases, malformed and stateful testing attack semantic boundaries,
at least one small domain is exhaustively explored, mutation coverage is
substantially broader with survivors classified, generated failures can be
reproduced and minimized, and ordinary CI is split and parallelized with its
before/after wall time recorded.

### 18a. Verification infrastructure follow-up (one session)

**Implemented.**

Improve the verification harness itself before task 19 changes the language
architecture. This task changes test infrastructure and CI only, not production
semantics or the verification policy established by task 18.

Mutation work is now sharded at the individual-mutant level. The complete work
set selected by the existing per-target budget, seed and batch semantics is
built first and deterministically shuffled from the seed. Individual mutants
are then distributed round-robin across shards, so shard count does not change
selection, the shard union is exactly the unsharded work set with no
duplicates, and shard sizes differ by at most one mutant. Timing measurements
remain diagnostic only and do not affect assignment.

Mutation campaigns are observable while they run. The start event records the
mutation-engine version, target-source versions, campaign inputs and selected
mutation keys. Flushed progress reports completed and total mutants, killed
mutants, classified and unclassified survivors, elapsed time and a current
target; a time-based heartbeat continues even when no mutant finishes.
Survivors are reported immediately, while ordinary killed mutants remain
suppressed from the human log.

Completion reports are grouped by target and mutation kind and include elapsed
time and per-target timing statistics. The same event source is written as
JSONL machine-readable evidence containing exact selected keys and every
outcome. Manual mutation shards publish these reports as CI artifacts even when
the shard fails because an unclassified survivor was found.

An exact reported mutation can be replayed directly under its recorded
target-source and mutation-engine pins without reconstructing its seed, batch or
shard. Completed shard reports can also be supplied to `replay-failures`, which
runs one semantic baseline and then replays only their recorded unclassified
survivors.

The mutation subprocess semantic oracle is centralized in
`tests/mutation_oracle.py`. Harness-integrity and survivor-catalog checks remain
mandatory in the ordinary mutation CI lane but cannot become mutation-kill
oracles. Regression tests pin that baseline and mutant subprocesses use the same
semantic oracle.

Done when: for a fixed source tree, budget, seed and batch, mutant-level shards
are deterministic, disjoint and exhaustive and differ in selected mutant count
by at most one; campaigns provide useful live progress and immediate survivor
reporting; machine-readable results are emitted even on failure; any reported
mutation key can be replayed directly and failed reports can replay only their
unclassified survivors; mutation-oracle selection is centralized and
regression-tested; and no production file or intended semantic behaviour
changes.

### 19. Language architecture hardening (handoff)

**Implemented** (PR #45).

Refactor the language implementation against the stronger verification
baseline from task 18, without intentionally changing semantics.

The immediate targets are the accidental duplication and weak boundaries
exposed by task 17: operation structure is described independently in several
tables and switch statements; `syntax.py` and `lang.py` have accumulated
multiple responsibilities; and bytecode lowering and machine execution still
have an avoidable dependency seam.

Prefer one declarative source for mechanical operation shape – arity, code
children and structural roles – while keeping genuinely different semantics
explicit in the parser, runtime, compiler and self-hosted implementations.
Split large modules only where those boundaries are demonstrated by the code
and tests, not merely because a file is large.

Done when: mechanical operation metadata has one authoritative definition,
syntax responsibilities are separated behind the existing public API,
bytecode/machine dependency direction is clean, remaining `lang.py` boundaries
are made explicit where justified, and the task changes no intended language
behaviour.

## G. Errors

### 20. Error handling (handoff)

**Implemented** (PR #55). The design is in error_handling.md.

Today every failure ends the whole run. A candidate that crashes under
`trial` stops the program deciding about it, `account` cannot report a
refused withdrawal, and the interpreter written in SHEAR fakes its own errors
by indexing an empty tuple. Add `catch`, which turns a failure into
`("ok", value)` or `("failed", error)` and can accept only listed kinds, and
`raise`, which fails with a program's own error. An error is
`(origin, kind, detail, where)`; the scope is every failure the language
reports, including the call-depth limit; nothing is rolled back.

Done when: `tests/test_error_handling.py` passes unchanged; the `errors`
examples run in the corpus and round-trip through text; every program of
main keeps its StateID, text and bytecode, so `tests/language_golden.json`
is re-recorded only to add entries; existing failures keep their classes and
messages; the language docs name the new operations; and survivors of edited
mutation targets are carried or dropped by the task 19 rule.

## Later

This list is from before the hosted bootstrap, which is done. Since then records, types,
contracts and native code have begun. What comes next is in the
[order of work](roadmap_active.md#order-of-work).

- Systems data: structs, arrays and references between cells, with layout
  changes handled by converters. Postponed by the owner; records would come
  first.
- References held as data follow continuity (language_data.md §3).
  Owner's direction from task 20 planning: `ref` makes a distinct reference
  value, so only references follow declared continuity at activation and
  plain entity ids stay data; a reference whose target disappears pins the
  old version, which needs the two-version bound to become a setting rather
  than a rule. reference_model.md section 14 lists what this design decides
  about the version in a reference.
- Declared error kinds: program entities, like cells, naming a kind and
  constraining its detail (error_handling.md section 13).
- Syntax and tooling notes (syntax_notes.md): graph and IR views next to
  the source view of task 11, and a language server built on the compiler and
  VM (corpus.md section 8), evaluated first as a tool powered by SHEAR. Part
  of the IDE tooling deferred below; Provisional research only.
- The program root and modules (ownership_model.md §13), when explicit
  modules or libraries need them.
- No Python at runtime: the milestone after section I. It lists the runtime
  services that are still Python's and the evidence needed to replace each.
  Self-hosting does not imply it, and it does not require rewriting platform
  services in SHEAR.
- After hosted bootstrap, not before it (2026-10-08 review): removing
  Python, native code generation, the final memory manager, concurrency, the
  full systems-data model, records unless the workload needs them, package
  management, the final module system, polished final syntax, IDE tooling,
  complete formal semantics, general theorem proving, a second compiler
  implementation, a new review workflow, and redesign of identity,
  continuity or retirement without a concrete counterexample.
- Concurrency starts with a semantic spike, not with thread safety added to
  the current path: two computations reading and writing cells, activation
  while other computations run old code, capability authority across
  computations, holds and retirement, failure during concurrent activation or
  trial, and the order of externally visible effects.
- Long-term direction (README, "Design philosophy"): DSLs and malleability,
  compiling new language structures at run time, composing libraries, and
  applications as libraries. Not scheduled. The design canaries
  (corpus.md section 8) identify the prerequisites that block each probe and
  when those probes become relevant; the owner and this roadmap decide
  whether and when a prerequisite is due.

## H. After the semantic-core experiment

The experiment (identity_model.md §10) killed one simplification strategy
and left narrower ones. Two rules apply to this section: a simplification
names the concrete mechanism it intends to delete, and a research task names
the concrete requirement that could falsify the current architecture.
Predictions are recorded before a run; an experiment gets one revision.

These tasks follow task 20 (error handling, `task/20-error-handling`).
Task 21 is independent of it; tasks 23 and 24 should start only after task
20 is merged, because it changes the machine substantially.

### 21. Endpoint arity audit (one session)

**Implemented** (PR #112). The classification is in relation_model.md §2.

`Relation` distinguishes a single endpoint from a one-element tuple. For
code relations `shear/operations.py` already determines which roles hold
ordered tuples. Check every relation kind, code and non-code, for anything
that observes the distinction.

Done when: the distinction is classified as redundant, semantically
required, or retained deliberately for engineering reasons, with the
evidence. No refactor in this task.

### 22. Reference version audit (one session)

**Implemented** (PR #114). The classification is in reference_model.md §14.

`Reference(StateID, EntityID, VersionID)`: `State.resolve` and reference
transfer check `StateID` first, so `StaleReference` is reachable only for a
malformed or forged reference. Determine whether a valid reference can
distinguish anything with `VersionID` that `(StateID, EntityID)` cannot.

Take the planned `ref` values into account (the "references held as data
follow continuity" item under Later): a reference that pins an old version
when its target disappears, and transfer that need not preserve the source
version, may give `VersionID` a role today's code does not show. Run this
audit before or as part of planning that item, not after it.

Done when: `VersionID` in `Reference` is classified as redundant,
semantically required, or retained deliberately (integrity witness, cache
key, offline validation), and the reason is documented in
reference_model.md. No refactor in this task.

### 23. Content duplication baseline (one session)

**Implemented** (PR #88).

Measure the machinery that handles semantic content in several forms:
conversion sites between host values and canonical content, `Value` content
versus `Relation` records and payloads, mutation survivors in
`canonical.py`, `values.py` and `relations.py`, and content handling in the
self-hosted compiler and VM. Taken after task 20, which changes the machine,
and before tasks 24 and 25 change the code again.

Section I adds bootstrap costs to the same pass, kept apart from the
duplication counts: on named hardware, native and SHEAR-VM time for the
compiler compiling itself, peak memory, chunk and image sizes, and one small
edit end to end through `define`, lowering and activation. No benchmark
framework; timings stay diagnostic and outside ordinary CI.

Done when: the measurements, bootstrap costs included, are recorded. No
refactor.

### 24. Constraints as functions (handoff)

**Completed – bounded negative experiment.** After task 20. Issue #56.

Falsification experiment: can the constraint algebra (`constraints.py`, its
own evaluator, budget and three-valued result) be expressed through the
existing computation model with fewer total mechanisms? Task 20's `catch`
and its `limit` errors are the natural candidates for the one generic budget
and the failure boundary; using them is part of the experiment, not
assumed.

Kill criterion: it succeeds only if the mechanism count drops. Cost side:
new VM operations, runtime-only semantic cases, special Unknown or budget
machinery, constraint-only environment interfaces. Removed side: the
constraint evaluator, constraint node semantics, constraint-specific
recursion and control, the duplicate `External` path. Success allows at most
one generic boundary for external authority and one generic execution
budget; strong-Kleene behaviour comes from functions and data.

Done when: the experiment is run against recorded predictions and the
result – adopt or kill – is recorded.

### 25. Field identity under layout change

Definition, experimental controls and current status:
[Issue #61](https://github.com/NadOby/shear/issues/61).

### 26. Content consolidation decision

Decision criteria, dependencies and current status:
[Issue #62](https://github.com/NadOby/shear/issues/62).

## I. Hosted bootstrap

**Provisional.** Adopted from the bootstrap delivery review
([reviews/bootstrap_delivery.md](reviews/bootstrap_delivery.md)), which stays
as the dated input for this section. Issue #69; the tasks are grouped in the
GitHub milestone "Hosted bootstrap".

The destination of the work after task 20 is SHEAR bootstrapped from the
Python model, with its distinctive capability on the same path. Four stages
are kept apart:

1. **Python seed.** The Python model runs the compiler written in SHEAR.
   Done by tasks 8 and 10.
2. **Self-rebuild.** The compiler's own output compiles the next generation
   of the compiler, and the record shows that no host fallback did.
3. **Hosted bootstrap**, this section's milestone. The rebuilt compiler
   handles a declared subset, the corpus and live evolution, using explicitly
   permitted Python services at a recorded cost.
4. **No Python at runtime.** A later, separate milestone (Later).

Tasks 8 and 10 reached stage 1 and a fixpoint check: `swap_all` replaces
each compiler function with a call to the SHEAR VM holding a chunk that the
host-run compiler produced, and the swapped compiler compiles `lower` to the
same chunk. Three facts shape this section:

- The swap replaces the compiler's functions in the active state with
  wrappers whose literal chunks become their code, so the executable form
  displaces the semantic one, against the first point of the vision. Task 27
  keeps the source as never-swapped twins, and generations 2 and 3 are
  compiled by the previous generation's chunks on the SHEAR VM; the wrappers
  remain.
- The SHEAR compiler does not cover `quote`, `unquote`, `function`,
  `activate`, `trial`, `catch` or `raise` (self_hosting.md section 2,
  vm_in_shear.md). These are mostly the live-evolution operations, so the
  bootstrap route cannot compile a self-modifying program yet.
- Before D3, program-produced chunks ran only on the SHEAR VM
  (bytecode.md section 8), at about 150x the host machine for one layer:
  `lower(lower)` took 0.04 s natively and 5.9 s on the SHEAR VM
  (2 cores, best of 3). D3 subsequently permits authenticated,
  compiler-produced artifacts through host-internal admission.

The acceptance anchors are the review's section 4: the semantic graph stays
canonical and executable forms stay derived; an image keeps the compiler
machinery that regenerates its execution; producing a candidate stays
distinct from activating it; continuity alone does not establish
preservation. A task here that would trade one of them for speed brings
the trade to the owner.

Order: task 27 is done; then task 23 with its bootstrap costs, tasks 28 and
29, decisions D3 and D4, and tasks 30 and 31.
Tasks 21 and 22 are independent of this section, and tasks 24 to 26 keep
their own conditions; neither side waits for the other.

### 27. Rebuild the compiler with its own output (one session)

**Implemented** (PR #82). The design is in vm_in_shear.md section 7.

Keep the compiler's source as data across swaps. Generation 1 is today's
`swap_all`; generation 2 is compiled by the swapped generation-1 compiler on
the SHEAR VM and installed; generation 3 compiles again. Record which
generation produced each installed chunk.

Done when: generations 2 and 3 agree with generation 1 and with the host
expansion over the compiler and the curated expressions; a test fails if a
generation-2 chunk came from the host-run compiler or from host lowering;
time and peak memory per generation are recorded.

### 28. Bootstrap boundary (one session)

**Implemented** (PR #90).

For every operation in `shear/operations.py`, a bootstrap matrix declares
its status on four routes, host lowering, host execution, SHEAR lowering and
SHEAR-VM execution, as supported, explicitly rejected or deferred. A test
checks each declaration against behaviour: a deferred operation fails
explicitly, never by falling back to the host. The supported entries are
derived from the code where it exists (host lowering's dispatch,
`self_hosting.LOWERED`, the SHEAR VM's instruction set); only rejected or
deferred is declared, in the test. `operations.py` keeps operation shapes
only. A new `docs/bootstrap.md` inventories the host
services the compiler workload uses (parsing, `define` and continuity
inference, state and identity derivation, canonicalization, activation,
reflection, data operations), each with its contract, implementation,
whether the hosted bootstrap permits it, and the test that covers it.

Done when: the matrix test passes and the inventory is written, as input to
D4.

### 29. Execution route for compiler-produced chunks (one session)

**Implemented** (PR #91). Issue #65. A spike for D3.

Compare the SHEAR VM with host execution of the SHEAR compiler's chunks as
derived artifacts of the nodes they compile, behind a verifier and with
recorded provenance. The second needs the compiler to see node identities
(self_hosting.md section 6) and keeps the source canonical, which the swap of
task 27 does not. Predictions are recorded before the run; one revision;
costs by task 23's method. If the route adds a machine boundary, weigh
extracting one run-context component from `machine.py` first (review
section 8).

**Historical Plan contract, not a claim of demonstrated workload coverage:**

The routes are compared on D4's recommended workload with task 28's matrix,
not on the compiler alone. For the SHEAR VM that includes the instructions it
does not run (`READ`, `WRITE`, `CODE`, `LINKS`, `QUOTE`, `FUNCTION`,
`ACTIVATE`, `TRIAL`, `CATCH`, `FAIL`, `RAISE`); those that name an entity
through the
running function's links, such as `READ`, `WRITE`, `CODE` and `ACTIVATE`,
would need it chosen by value in interpreted code (vm_in_shear.md section 8).
It also includes that the VM's `CALL` runs the callee as installed, so every
function the workload reaches needs a wrapper, and the wrappers displace
the semantic source. The spike establishes whether the SHEAR-VM route has a form
that keeps the source canonical and executable forms derived; if it has none,
that route stays a candidate only if the owner explicitly changes the first
acceptance anchor. For host execution, the verifier's admission rule is
stated: what it checks for a chunk of node N at version V, and who may assert
that a compiler generation produced that chunk and why program code cannot
forge the assertion. Host lowering is not part of admission; it stays a test
oracle. If D4 settles on a workload that differs materially from the
recommended one, the comparison is redone for it before D3 is accepted.

Done when: the results and a recommendation are recorded, with the admission
rule and the Provisional items the recommended route makes expensive to
change (the instruction set, which version `code` reads, node identities in
its output), and the owner decides D3.

**Post-spike disposition:** Task 29 demonstrated bounded route witnesses,
not a full equivalent-workload comparison. The owner selected the hybrid
architecture as D3, explicitly superseding the Plan's timing gate. The
obligation to validate a materially different D4 workload survives, as
specified under D4 above. The original predictions and failed P4 result
remain unchanged in the spike report.

### 30. Hosted-bootstrap pipeline (handoff)

**Implemented** (PR #98). Issue #66. After D3 and D4.

Integrate D3 route B, replacing or explicitly promoting the task-29
spike without its experimental process-global interception. Use
authenticated SHEAR-compiled per-node chunks with canonical graph source
unchanged. Define one reproducible command from source text through
host parsing, reconciliation/`define`, SHEAR compilation and admitted
execution. Declare a finite host-lowered bootstrap seed and fixed
machinery; unsupported operations fail explicitly without host fallback.

Rebuild the compiler through generations 1, 2 and 3 on the admitted path,
with each post-seed generation compiled by its predecessor. Run a
**declared non-evolution subset** of the existing corpus through that
same route: ordinary arithmetic, control, data, recursion, higher-order
functions, closures and ordinary cell behavior as supported by the
explicit Plan contract. Plan Task 30 must name the exact corpus cases,
their required operations and excluded cases; self-modification and
error canaries needing full live evolution are deferred to task 31,
not silently claimed as covered. Host-orchestrated compiler generation
changes do not establish language-driven live evolution.

Done when the declared subset and source-preserving rebuild pass;
every executed program-code node, including transitively reached calls,
has authenticated node/version/compiler-generation provenance; no
undeclared host lowering or program-code wrapper exemption occurs;
the operation matrix and costs are updated; and the shared compiler/IR
and runtime components and independent behavioral oracles are identified.
Safe artifact invalidation is required; complete reuse across live
activation is tested in task 31. Performance targets in D4 are diagnostic,
not acceptance gates. Where the task-30 workload differs from task-29
witnesses, validate the chosen route on equivalent work.

**D3 scope clarification:** Route B is primary. The SHEAR VM and task-27
literal-chunk wrappers remain alternative/reference scaffolding; wrappers
cannot replace active canonical source in the hosted pipeline. Share
concrete compiler/IR and runtime implementation where practical, but
retain independent behavioral tests. No broad VM rewrite or full feature
parity is a task-30 prerequisite.

### 31. Live evolution on the bootstrap route (handoff)

**Implemented.** Issue #67. After task 30. The Plan contract is in
live_evolution.md, under D5.

Complete the corpus cases deferred by task 30, including self-modification
and error-handling canaries, with every executed program-code artifact
produced by the SHEAR compiler and admitted through route B. Extend the
compiler and, where useful, the SHEAR-written VM to support the remaining
operations; full VM parity is not required. Exercise a persistent running
image that reads and changes its canonical program, compiles a candidate
with its retained compiler, trials and activates it with declared
continuity and live data, and rejects bad candidates by the language's
failure semantics. Cover an old frame or closure across activation,
dependency-safe artifact reuse, repeated updates and version retirement.

Done when these cases run through the admitted path without host-lowering
fallback, with update latency and retained states recorded. D4's soft
budgets are diagnostic. This completes the hosted-bootstrap milestone.

### 32. Generic restricted execution and SHEAR-defined constraints

**Implemented** (PR #125). Issue #119. After Task 31.
The Plan contract is in `restricted_execution.md`.

Demonstrate ordinary SHEAR functions acting as named `External`
constraint evaluators through authenticated hosted execution. Reuse
one generic restricted-execution mechanism rather than introducing
a constraint-specific interpreter.

Preserve immutable constraint identity independently of executable
deployment. Pin semantic state, node versions, compiler generation
and artifact lifetimes. Enforce generic capability/effect restrictions
before execution, including transitive calls and indirect dispatch.
Resolve initial admission without circular bootstrap or host fallback.

Exercise genuine positive and negative SHEAR predicates during
initial admission, writes, activation and trials. Preserve three-valued
results, host-error provenance, atomicity, existing golden records and
Task 24's frozen negative evidence.

Prove non-constraint reuse, independently verify execution and effect
isolation, and account for all added, retained, shared and genuinely
removed mechanisms.

This task demonstrates integration feasibility, not net mechanism
savings or complete replacement of the incumbent evaluator.
Generic canonical-content inspection, generic resource budgets and
full Task 24 B/C replacement remain separate work.

Investigate #107 and #110 as correctness dependencies without
silently expanding scope. Escalate language-shaping decisions to
the owner.

Done when the frozen executable acceptance suite establishes
genuine admitted execution at every required boundary, generic
reuse, pre-execution isolation, version-safe replacement, independent
anti-fallback verification and an audited mechanism inventory.
A negative or inconclusive result requires reproducible evidence,
the smallest missing generic capability and an actionable successor;
it does not establish successful integration.
