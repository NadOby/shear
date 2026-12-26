# SHEAR language baseline before native compilation

[GH-138](https://github.com/NadOby/shear/issues/138) inventories the
language at `ff0d403`. **The owner has decided batches A and B.**
The [completion gate](#completion-gate) passed for the current executable
subset with #148 at `391b430`. The [#137 experiment](experimental/GH-137-NATIVE.md)
may proceed within that contract. Decimal text limits were resolved in
[#143](https://github.com/NadOby/shear/issues/143). Host effects remain
separate in #57.

## What an implementation must preserve

Compare the same starting graph, runtime contents, grants, evaluation
context and edits. Observe returned values or failures, ordered effects,
resulting state and continuity, and whether later operations succeed.
The following index pairs the governing sections with executable witnesses.
Test names in prose omit the `test_` prefix.

### Program and source

- [Semantic graph](semantic_graph.md), [identity](identity_model.md),
  [state](state_model.md) and [ownership](ownership_model.md)
  distinguish entity identity, content-derived version and immutable
  state identity. Equal values can occupy different entities. Changing
  ownership can change state identity without changing a child's value.
  Ownership is acyclic with at most one parent and deletion cascades.
  Ordinary links may cycle. [Relations](relation_model.md) have identity
  and checked endpoints. See [identity](../tests/test_identity.py),
  [ownership](../tests/test_ownership.py), [lifetime](../tests/test_ownership_lifetime.py)
  and [relations](../tests/test_relations.py).
- [Graph form §§1–6](graph_form.md) distinguishes installed nodes from
  expression data. [Continuity §§2–5](continuity_inference.md) matches
  largest unique unchanged subtrees first, then unmatched same-kind edit
  roots by position. Ambiguity alone gives no continuity. A match can
  change owner within one definition operation. Disjoint edits from a
  common source combine, overlap conflicts, and stale source is distinct.
  See [one_old_node_and_two_equal_new_ones_keep_neither and rebase cases](../tests/test_continuity_inference.py).
- [Local names §2](language_data.md) bind a let value only in its body
  and reject shadowing. [Source resolution §§1–7](name_resolution.md)
  resolves globals against all declarations to entity links.
  [Syntax](syntax.md) is a view. Reconciliation proposes a transformation
  and leaves the input intact on failure. See [let_rejects_shadowing_and_bad_names](../tests/test_data_ops.py)
  and [bare_top_level_rename_replaces_function_entity](../tests/test_reconcile.py).

### Values and execution

- [Data §§1–3](language_data.md) gives strict tuple bounds, integer
  indices excluding booleans and tuple concatenation. Equality respects
  semantic kinds recursively. D123-7c [inspection](semantic_inspection.md)
  extends length, indexing and slicing to strings, bytes, lists, maps
  and specified records. D123-8 [construction](semantic_record_construction.md)
  separately permits pure construction of Cell, Constraint and Relation
  values. Neither exposes closure internals or installs a value.
  See [tuple_errors](../tests/test_data_ops.py), [nested_bool_and_int_are_distinct](../tests/test_identity.py)
  and [complete_frozen_inventory](../tests/test_constraint_functions_complete.py)
  via [T5 coverage](constraint_functions_complete_coverage.md).
- [Calls and closures §§2–7](closures.md) use explicit by-value lexical
  captures. Direct calls follow links. Indirect calls accept callable
  values with individual arguments or an argument tuple and check arity.
  A function definition built as data is an edit operand, not directly
  callable. [Quotation §2](metaprogramming.md) copies templates and
  evaluates holes in the enclosing scope. See [capture_is_by_value](../tests/test_closures.py),
  [application](../tests/test_data_ops.py) and [code generation](../tests/test_metaprogramming.py).
- [Effect order §§4,6](bytecode.md) matters even on failure. Sequence
  returns its last value, a conditional runs only the selected branch,
  and operand kind checks can stop later effects. An invalid callable
  kind prevents argument writes. A missing active target is detected
  **after** those writes. Raise evaluates kind then detail. Tail calls
  replace the live call, while catch must still wrap its body's result.
  See [seq_evaluates_in_order_and_returns_the_last](../tests/test_lang.py)
  and [reference and target ordering](../tests/test_bytecode.py).
- [Errors §§1–6](error_handling.md) wrap success as `("ok", value)` and
  handled failure as `("failed", (origin, kind, detail, where))`.
  Filters match kind across origins. Raise always has program origin.
  Unmatched errors propagate unchanged. A refused write leaves its cell
  intact. Catch keeps earlier writes and successful activations. See
  [a_refused_write_is_a_runtime_error_and_earlier_writes_stay](../tests/test_error_handling.py)
  and [provenance](../tests/test_error_provenance.py).

### Admission and evolution

- [Constraints](constraint_model.md) and [GH-123 T1–T9](constraint_functions_complete_coverage.md)
  distinguish Satisfied, Violated and Unknown. Preserve Strong Kleene
  composition, role and projection semantics, canonical reconstruction,
  semantic budget consumption and ordered external requests. For example,
  zero budget must issue no external call. Machine exhaustion and host
  failures cannot substitute for Unknown. Initial load, write, activation
  and trial must preserve their respective checks and failure outcomes.
  Declaring a cell alone does not validate its initial content.
  See [cells](../tests/test_cells.py), [test_strong_kleene_logic and exact budget](../tests/test_constraint_evaluator.py),
  [boundary acceptance](../tests/test_constraint_function_boundary_acceptance.py)
  and [frozen inventory](../tests/test_constraint_functions_complete.py).
- [Transformation](transformation_model.md) produces a state separately
  from [activation §§2–4,9](activation_model.md). Validate and stage
  transfers before an atomic switch. Preserving an ID alone supplies no
  continuity. Explicit disappearance discards content, fresh cells start
  from initializers and destination content requires Satisfied. Failure
  leaves the runtime unchanged. Returning to an old state requires a new
  activation. See [cell_without_declared_continuity_is_rejected and conversion cases](../tests/test_activation.py).
- [Graph form §6](graph_form.md) and [self-modification §4](metaprogramming.md)
  evaluate replacements before checking distinct function targets against
  the active state. A run needs authority to install changes.
  [Trial §§2–4](language_trials.md) evaluates call arguments before edit
  checks, runs the candidate in isolation and returns its result or
  propagates failure. Candidate effects disappear, including with zero
  edits. Operand effects in the caller are outside that isolation.
  See [trial_without_changes_runs_in_isolation](../tests/test_language_trials.py)
  and [runtime trials](../tests/test_trial_runs.py).
- [Model references](reference_model.md) require the correct source
  state and version. [Activation §§5–8](activation_model.md) transfers
  runtime-held references on unique continuity and otherwise pins them.
  Running frames retain their starting version. The default rejects a
  switch requiring a third running version while the previous one is held.
  A separate trial runtime does not consume that slot. Preserved closure
  owner and body IDs select active code with original captures under
  [graph form §6](graph_form.md). See [reference transfer](../tests/test_reference_transfer.py),
  [existing_closure_uses_the_continued_body_in_the_active_version](../tests/test_closures.py)
  and [old_frame_continues_in_its_version and two_version_bound](../tests/test_live_evolution.py).

## Decisions in dependency order

The gap columns describe the inventory revision. The decisions below
govern the reference profile. Read traces as independent experiments.

### A. Value, source and failure contract

**Decided in [#140](https://github.com/NadOby/shear/issues/140).**
The owner accepted A1–A4 and chose execution configuration for A5.
Compare executions with equal depth limits. The reference default of
100,000 preserves compatibility. The language does not fix that number.
The first column describes gaps at the inventory revision.

The reference witnesses below exercise the Python implementation.
Hosted and self-hosted subsets gain no new syntax or execution options.

| Gap and evidence | Smallest discriminator | Decision and compatibility |
| --- | --- | --- |
| A1. Source scope and edit identity. [Resolution §§1–7](name_resolution.md) is provisional despite reconciler tests. | Declare a caller before its callee. Rename only a standalone declaration. Edit a cell initializer. | Keep one complete global namespace, reject local/global collisions, treat bare rename as replacement and reject cell declaration edits. Declaration-order lookup breaks forward calls. Guessing continuity or resetting cells changes identity or live data. |
| A2. [Quotation §2](metaprogramming.md) leaves nesting provisional. | Place an unquote inside a quoted template inside another quote, with a bound outer argument. | Preserve outer substitution and the existing literal escape. Depth-sensitive holes change generated code. Keep quoted names separate from enclosing bindings except at escapes. |
| A3. The [data spec](language_data.md) fixes index kinds but gives no portable arithmetic width or overflow contract. | Add one to 9223372036854775807 and compare with zero. | Require exact integer results for admitted operands subject to available resources. Wrapping changes branches and trapping adds observable failures. Pin large-value round trips separately from host parser limits. |
| A4. [Error §§2–6](error_handling.md) leaves filter validity, kind checks, detail ordering and attribution partly provisional. | Catch a wrong-arity call and inspect its detail and node. Run a duplicate-kind filter and raise an empty kind. | Adopt the current catalogue, sorted named details for machine errors, caller attribution on failed entry and current malformed-form checks. Looser filters or different attribution change tuple equality and recovery. Keep rendered prose outside the value. |
| A5. [Bytecode §§1,4](bytecode.md) reports 100,000 calls but labels counting provisional. | At the configured maximum of live calls including entry, compare a further waiting call with a tail call. | Preserve the current count and catchable depth failure for the former, constant depth for the latter. Select the maximum per execution. Changing it can change which handlers run. Host recursion, memory failure and execution fuel remain separate. |

#### Reference observations for A

Test names below omit the common `test_` prefix. Each experiment starts
from a fresh fixture unless it explicitly retries on the same state or runtime.

- **A1** — In `test_syntax_units`, `names_may_be_used_before_they_are_declared`
  resolves the later `g` as a call. `name_rules` rejects a parameter or let
  binding that shadows a global cell. In `test_reconcile`,
  `bare_top_level_rename_replaces_function_entity` removes F and creates G
  while retaining the body nodes. `cell_declaration_change_is_rejected`
  changes the initializer from 0 to 1. Reconciliation fails, the state ID
  and rendered source stay unchanged and editing the reader to add 1 succeeds.
- **A2** — In `test_lang`, `outer_quote_fills_nested_hole_and_respects_literal_escape`
  yields a quote containing 7 and the original hole. The escaped copy survives
  while the other hole takes the outer argument.
- **A3** — In `test_lang`, `exact_integer_across_signed_word_boundary` gets
  2⁶³ and a false comparison with zero using `lt`. In `test_syntax`,
  `host_limits_and_recovery` round trips signed decimal values through the
  configured limit, rejects one extra digit and retries with a small value.
- **A4** — In `test_error_handling`, `wrong_arity_is_reported_at_the_call`
  locates the failure at F's call node with details ordered as expected (1),
  function (G), got (2). `a_malformed_catch_fails_closed` raises
  `language/invalid_code` for duplicate kinds even around a literal.
  `empty_raise_kind_is_caught_and_a_valid_kind_still_works` catches
  `language/malformed` then `program/again` on the same runtime.
- **A5** — At limit 2, `test_error_values` case
  `a_call_caught_directly_still_takes_a_call_level` catches
  `limit/depth_limit` on the third entry, leaves no holds and returns
  `("ok", 0)` on a shallower retry. In `test_error_handling`,
  `a_tail_loop_inside_a_caught_call_does_not_grow` reaches `"end"` after
  20 tail steps at limit 1 directly and limit 2 under catch.

### B. Identity and effects across updates

**Decided for [#141](https://github.com/NadOby/shear/issues/141).**
On 2026-12-26 the owner adopted B1–B5 as recommended at `eadaf7b`.
The first column records the original gaps. The last column defines the
reference profile and explains compatibility with existing programs.

A reused ID alone cannot establish continuity across states. For a callable
value, evaluate arguments before looking up its target in the active state.
A missing target fails explicitly. Captures retain their values. A retained
frame keeps its code but calls and cell accesses use the active version.
Trial authority requires an explicit grant for each run and never passes
into a candidate. Each named destination converter runs even on valid
input. Splits and merges require conversion at each affected destination.
Missing converters reject activation.

These rules preserve reference behavior without extending hosted admission
or the self-hosted instruction set. Host side effects remain with #57.

| Gap and evidence | Smallest discriminator | Decision and compatibility |
| --- | --- | --- |
| B1. [Graph form §4](graph_form.md) and [continuity §6](continuity_inference.md) allow label-created IDs to recur. Exact naming and flat ownership are provisional. | Save an error node ID, delete its label-created node and recreate an equal one. Compare IDs and try rebasing another label edit. | Keep current deterministic allocation and ownership for this profile, scope identity comparisons across history by state and declared continuity. Record possible ID reuse explicitly. Reserving every retired name changes state identities and can make disjoint edits conflict. |
| B2. [Data §3](language_data.md) and [closures §§3,6](closures.md) leave callable representation and missing targets provisional. | Store a function reference and a closure, rename the function via host continuity and remove the closure body. Apply each after an argument write. | Keep ordinary entity IDs and explicit capture values, with active lookup and failure on absent IDs after arguments. Retargeting or pinning changes equality, cell constraints and retention. Keep the preserved-body case fixed. |
| B3. [Activation §5](activation_model.md) fixes frame retention but [self-modification §5](metaprogramming.md) provisionally selects subsequent callees. | Replace a callee returning 1 with one returning 2. Call it from the old frame and read a cell. | Keep the old frame's code and use active callees and cells. Snapshot dispatch would return 1 and change live-update programs. Preserve hold release on return and failure. |
| B4. [Trial §3](language_trials.md) leaves grant propagation provisional. | Try an ungranted trial, then a granted trial whose candidate attempts another trial. | Keep the per-run grant requirement and deny it inside candidates. Inheriting it allows nested changes and changes rejection behavior. Grant representation stays internal. |
| B5. [Activation §4](activation_model.md) leaves conversion rules and placement provisional. | Map a cell holding 1 to a compatible cell with a named converter returning 2, then repeat with the converter missing. | Keep explicit per-destination conversion even for valid input, require split and merge converters and reject missing converters. Converting only on failure would retain 1. Keep executable lookup at the host boundary. |

#### B witnesses and route limits

- **B1** — In `test_continuity_inference`, the wrapped raise reports a new node
  ID with program kind `probe` and detail 7. Deleting the wrapper removes
  every new ID and restores result 3. Recreating it restores the same set
  and reports the saved node ID again. Rebasing
  the other label edit in either order produces the same state ID.
- **B2** — In `test_closures`, both the renamed function's old ID and
  the removed closure body fail after the argument writes 7. Applying
  the new ID succeeds with 4. A continued body computes 4 + 2 × 3 = 10
  using its original capture.
- **B3** — In `test_metaprogramming`, self-replacement returns `old`
  then `new`. The caller reads 11 after increments of 1 and 10 across
  activation. The old version retires and no active holds remain.
- **B4** — In `test_update_contract`, a granted outer trial rejects
  the candidate's nested trial without changing state or counter.
  A separately granted dry run returns 1. Repeating without a grant
  rejects and the original counter remains 0.
- **B5** — In `test_activation`, a missing named converter leaves 1
  intact. Registering it produces 2. Unconverted split and merge reject
  with source state and contents intact. Converted retries split 7 into
  3 and 4 and merge 3 and 4 into 7.

### Operation coverage and admitted execution

[Operation tests](../tests/test_operations.py) compare host lowering with
the complete [operation table](../shear/operations.py). The SHEAR compiler's
[node mode](../shear/examples/compiler_source.py) declares every ordinary
node kind. An invalid node raises its recorded problem separately. Expanded
mode accepts the transparent input label but excludes quote, unquote,
function, activate and trial. Thus it cannot stand in for node mode on
A2 or the update workloads. These are checks of declared coverage.
[Instruction tests](../tests/test_instruction_table.py) separately check
emission and the self-hosted VM's omissions (#115).

In [hosted pipeline tests](../tests/test_hosted_pipeline.py), A1
reconciliation stages an edited body without activating it. The source
name rules run before admission. With host lowering forbidden during
execution, `nested_quote_and_exact_integer_on_admitted_route` returns
the same quote with 7 and the escaped hole (A2), 2⁶³ and false (A3).
Decimal parsing is separate. For A4 the hosted catcher observes a
program error with detail 7 and the raiser's body node. The
[live problem forms](../tests/test_live_evolution.py) compare activation
and trial failures with the host. Neither establishes the wrong-arity,
duplicate-filter or empty-kind observations above. HostedSession.run
exposes may_activate but no depth setting for A5.

Host mappings and converter registration are host operations.
On the admitted hosted route, `test_live_evolution` covers
continued frames (MIGRATE), closures (CLOSURES) and moved nodes (MOVE).
The [step tables](../tests/live_support.py) expect (2, 7, "old tail")
then 7 and "migrated" for MIGRATE, 24, 309 and "absent" in separate
closure scenarios, and 11 from whole after MOVE. Moving a node does
not exercise B1 deletion and ID reuse. B5 converter retries remain host tests.

[Admitted recovery tests](../tests/test_admitted_recovery.py) compare
the complete A4 errors for wrong arity, duplicate filters and an empty
kind, then retry with a valid kind. B2 observes the argument write of 7
before both missing-target failures and retries with the renamed function.
Host activation invalidates preparation, so the test prepares a new
session on the same runtime before both failures. B4 checks nested denial,
a granted retry and a fresh ungranted call with unchanged state and counter.
Each route reuses its runtime. Admission failures fail the test outside
the language error comparison.
[Decimal admission](syntax.md#decimal-conversion) follows the reference
host setting (#143). This audit covers the current executable subset.
These comparisons cover the remaining #148 cases within the current
subset. They establish no broader VM or host-effect guarantees.

## Boundaries and dependencies

- Python object identity, serialization layout, exception classes, host
  recursion and diagnostic formatting are implementation evidence. Preserve
  existing host tests separately. [Bytecode §8](bytecode.md) and
  [hosted evolution §§1–2](live_evolution.md) govern derived code and
  admission. Compiler provenance, chunk caching, interpreter coverage,
  machine word size and platform installation policy do not define new
  language operations. Hosted admission rejection stays outside catch.
- [#123](https://github.com/NadOby/shear/issues/123) establishes scoped
  feasibility under frozen evidence. Preserve the observable contract
  regardless of evaluator. [#135](https://github.com/NadOby/shear/issues/135)
  concerns performance and [#136](https://github.com/NadOby/shear/issues/136)
  migration. Neither gates these decisions or permits weakening budgets.
- [#57](https://github.com/NadOby/shear/issues/57) owns the host converter
  that mutates another runtime then raises. Document trusted effects or
  restrict that API before promising broader isolation. Recommend documenting
  the boundary first to preserve host compatibility. Programs cannot supply
  converters. B5 concerns staged content in the receiving runtime.
- Preserve [Later](roadmap.md#later). [#61](https://github.com/NadOby/shear/issues/61)
  waits for records and field layout changes. [#62](https://github.com/NadOby/shear/issues/62)
  follows it before any content refactor. Existing semantic-record operations
  do not require systems records. Distinct continuity-following reference
  values and configurable retention, modules, declared error kinds and
  concurrency remain deferred. General contract refinement, richer capability
  policies, persistence, smarter edit merging and syntax polish are outside
  the current executable subset.

## Completion gate

- [x] Obtain independent review of this inventory against the issue and
      cited revision. Track A then B separately from inventory closure.
- [x] Record owner dispositions for every row, including compatibility
      exceptions and the exact boundary of any further deferral.
- [x] Reconcile the governing sections and operation coverage with those
      dispositions. Resolve contradictory status labels explicitly.
- [x] Map every discriminator to an executable expected observation or add
      a focused witness in the follow-up. Include rejected operations,
      unchanged state and successful retry, comparing host and admitted
      routes where supported. Document unsupported routes.
- [x] Verify against [contributor checks](contributor_reference.md#testing),
      frozen acceptance, probes and goldens without weakening thresholds.
      Independently review the resulting contract and evidence before
      declaring the language finalized and reconsidering #137.
