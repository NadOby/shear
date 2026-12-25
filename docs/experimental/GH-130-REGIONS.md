# GH-130 — Authenticated bytecode regions

**Provisional design · baseline ab09d21.** A frame could follow local
instruction offsets through several expressions if admission already proved
each transition and execution still observes every logical opening. That
removes repeated graph resolution within the region. It leaves authority
checks, source attribution and observable work in place.

**Recommendation.** Keep A as the execution contract. If a separate experiment
is approved, try B first with local offsets into original admitted chunks,
without inlining. It tests the resolution hypothesis with one existing
ownership boundary. Defer C until there is evidence that rebuilding whole
functions or crossing calls matters. The GH-123 review at `e03dae1` found
amplified execution work. It did not isolate dispatch cost. This proposal
changes no acceptance criteria and makes no performance prediction.

## Decided — compatibility floor

- [D4, hosted pipeline §§3, 6–7](../hosted_pipeline.md) separates compiler
  source from target state. A host observes the SHEAR compiler invocation
  and exact return, validates structure and links, and privately admits that
  output. Admission does not prove compiler correctness. Neither host lowering
  nor a digest supplies production evidence. The graph remains canonical.
- [D5, live evolution §§3–5](../live_evolution.md) requires language checks
  before candidate compilation, then complete admission before activation
  or trial. Use the retained generation. On host failure discard all staged
  admissions, holds and sets, retain only diagnostic events and raise
  uncatchable `AdmissionRejected`. Preserve existing language failures and
  their precedence. Trial sets are private and released on exit.
  **Provisional behavior (§4.3).** Outside a run, host API
  activation still requires fresh preparation.
- [Activation §§5–7](../activation_model.md) and [closures §6](../closures.md)
  pin executing frames to loaded versions. Later calls, including from old
  frames, select active code. Application resolves closure owner and body
  there. Preserve captures, cell and reference semantics, tail transfer,
  handler scope and version holds. A cached executable cannot keep a version
  runnable after retirement.
- [Task 32 §§4–5, 8, 10](../restricted_execution.md) pins evaluator selection
  across the whole operation, including nested work. This is separate from
  ordinary program activation. Enforce capability isolation and policy over
  both source and actual executable closure before execution. Preserve
  runtime effect checks. No unrestricted retry, fallback verdict or program
  catch on authority failure.

## Provisional — common representation and protocol

The following host-private immutable records describe required evidence.
Fields may refer to already verified records by exact identity.

| Record | Bound contents |
| --- | --- |
| Member | Source StateID, owning function entity and version, node EntityID and VersionID, exact admitted artifact and chunk, producer compiler source StateID, entity, version, producing generation, observed invocation/result and admission record, authenticated reuse ancestry if any |
| Region | Format and transformation version, entry points, ordered member occurrences, executable instructions and operands, allowed exits, control edges, stack and handler contracts, source map, dependency manifest and effect summary |
| Dependency | Use site, role and kind, expected link and owner, exact version and authority for incorporated code or constants, resolution rule for dynamic values and targets, guards for any assumptions |
| Grant | Exact loaded version or trial owner, region and corresponding member admissions, live issuer and producer bindings, dispatch entries, invalidation state. Restricted grants also bind deployment, selected evaluator name and entry, source, policy and proved transitive closure |
| Invocation | Pinned grant set, frame and continuation state, operation snapshot, constrained target StateID and admission operation where applicable, live budget and callback context |

A StateID or a hash is never a grant. Keep compiler generation provenance
(`produced_by`) distinct from a compiler artifact's own `generation`.
Keep evaluator source distinct from the state being constrained.

1. Admit every original member through D4. Verify exact immutable objects,
   integrity, owner, descriptors, operands, child and link roles against
   the pinned graph. Reject stale, missing or substituted bindings even on
   warm entry. A decoded memo cannot confer authority.
2. For B and C, start with a checked layout over those same objects. For
   each occurrence verify that local successors reproduce the admitted
   instruction's transitions, including child entry and return, branch
   targets, environment, stack shape, tail flag and exception edges.
   Resolve external exits through the normal resolver. Reject missing,
   ambiguous or extra entries, operand changes and jumps past guards.
   A layout cannot invent instructions. Actual rewritten bytecode would
   additionally require an observed authorized SHEAR production of that
   exact output, a specified structural validator and independent checking
   of the transformation against its inputs. Until then reject such output.
3. For restricted entry, traverse canonical operations and links plus
   original and final instructions, including untaken arms, handlers and
   transitive static callees. Visit cycles to closure. Check each link,
   instruction and required capability against the pinned policy. Deny
   unknown effects and unresolved indirect dispatch. Recompute summaries
   from evidence. Optimization cannot erase a denial.
4. Publish only after rechecking live bindings. Index dependencies back to
   grants for retirement and explicit invalidation. For candidate reuse
   take only active-version inputs satisfying D5 §4.3, revalidate against
   the candidate, record the authentic source artifact and issue fresh
   state-specific admissions and owner-specific grants. Recheck all
   incorporated dependencies transitively. Share immutable storage only.
   Drop failed constructions and release indexes with their owners.
5. On entry verify the selected grant and full binding snapshot. At every
   region transfer, logical node opening (including handlers), call, return
   to suspended code, callback resume and before effects or result publication,
   check continued authority for the relevant pinned execution. A local
   offset may replace lookup only if these checks still work. Retain any
   stricter incumbent checks. Assume serialized invalidation at VM or host
   boundaries. No new per-instruction polling inside uninterrupted pure
   sequences. Concurrent revocation would require synchronization with
   check and use before adopting this assumption.

**Replacement rule for A, B and C.** A new artifact set, generation, policy
or evaluator selection requires fresh compatible grants for future selection.
Normal publication preserves legitimately held snapshots. An in-place
binding substitution is a fault. Explicit invalidation of a grant, artifact,
issuer or generation poisons every dependent use, including cached and
suspended ones, without redirecting it. Retirement removes the retiring
owner's authority even when bytes are shared. Reuse ancestry is evidence,
not a requirement to keep a retired source version loaded. Distinguish
retirement from revoking the underlying production evidence. Independent
replacement grants survive unless they share the revoked dependency.

## Provisional — alternatives under that protocol

### A. Expression chunks

[bytecode.lower](../../shear/bytecode.py) emits child IDs. In
[machine._execute](../../shear/machine.py), EVAL saves the caller context
and opens a child through `_child_chunk`. Use one member per region with
the original chunk, links and effect checks. Cache verified bindings by
owner and entry where possible. Each opening still checks authority and
selects in the frame version. Calls leave through active dispatch. A changed
child can leave the parent's bytes reusable after link validation. Recompile
moved or changed nodes and rebuild affected policy proofs. Preserve existing
current-node and execution events directly. Generated specializations
are separately admitted graphs subject to the same rules. Lowest change
risk, repeated child dispatch and guard cost remain.

### B. Function regions

Bind the entire owned body, including handlers, to a function entry and
member table. Give closure body entries explicit environment contracts.
Map EVAL to a checked local entry plus return offset. Shared nodes can have
multiple incoming continuations. Keep calls, application, activation and
trial as VM exits with normal selection and checked continuation. Never
embed a mutable cell value. A body edit or ownership change rebuilds the
affected function layouts, retaining eligible member chunks. A dynamically
resolved callee edit requires link and policy revalidation without copying
its body into callers. Old frames keep old offsets. Logical openings still
guard and emit member events inside the function. Specialize only separately
produced functions. Fewer lookups are possible at the cost of larger
validation units and source maps.

### C. Basic blocks and optional inlining

Split at entries, joins, branches, handler boundaries and calls or host
transfers. Bind straight-line occurrences and typed exits to expected
successor entries within the frame's grant set. Check each block transfer
as well as interior logical openings. Rebuild edited blocks and predecessors
whose exit contracts change, then revalidate reachability and policy.
More edges mean more guards and opportunities for inconsistent maps.

An inline copy adds the exact callee body, owner, transitive assumptions
and call-site chain to the manifest. Invalidate dependent layouts for new
selection on any incorporated change. At the logical call perform active
selection and acquire the ordinary callee hold even from old code. Enter
the copy only on exact match. On a legitimate version mismatch dispatch
the already selected admitted call before doing any callee work. Authority
failure always aborts. Preserve logical stack depth, tail behavior, traces,
exceptions and release timing. Exclude inline sites that cannot do so.
Block specialization also binds all data assumptions described below.
This permits narrower edits but expands the trusted validation problem.

## Provisional — worked traces and rejection cases

These are design predictions. Linked tests constrain observable behavior
today and do not establish that a region implementation passes.

1. **Run and edit.** In loaded V1, F adds literals L=2 and R=3. Open F's
   add node, L, then R, restore the add context and return 5. A resolves
   each child, B follows two offsets, C follows local entries and checked
   exits. Stage R=4 under the same entity with a new version. After language
   checks compile R, readmit eligible unchanged chunks, rebuild F's layout
   or affected blocks and proofs, then publish V2. A new F returns 6.
   A stale embedded 3 fails dependency validation. Failure halfway leaves
   V1 usable. See [live artifact tests](../../tests/test_live_artifacts.py)
   for changed nodes, moves, whole admission and partial failure.
2. **Overlapping versions.** A V1 caller activates V2 while retaining its
   frame. Its next local child uses V1. Its next call to F sees V2 and
   returns 6 to V1. An old inline copy cannot win selection. With V1 held,
   default activation of V3 yields catchable `activation_rejected` before
   compilation, even for a broken compiler. Once the last V1 hold ends,
   retire V1 and retry normally. Even identical StateIDs need distinct
   owner sets. See [D5 §3.2, bound_first](../live_evolution.md) and
   [held and same-state cases](../../tests/test_live_artifacts.py).
3. **Mid-run revocation.** Operation O pins evaluator E1. Publishing E2
   during a callback alone lets O resume E1. Explicitly invalidate E1
   before resume and O instead fails with `AdmissionRejected` before
   another VM entry. Do not replay the callback or switch to E2. A fresh
   operation can select valid E2. Revoking the shared producer instead
   blocks both at their next checks, even before a local child opening.
   See [lifecycle](../../tests/test_restricted_execution_lifecycle.py)
   and [execution proof tests](../../tests/test_execution_proof.py),
   especially `test_callback_revocation_blocks_warm_resume_without_replay`.
4. **Two independent attacks.** Substitute a structurally valid changed
   literal and recompute every digest and claimed reuse ID. Exact observed
   production and private admission no longer match. Reject before entry.
   Separately, let a permitted read source produce a structurally valid
   WRITE through genuine observed production using a valid cell link in
   an untaken callee arm. Restricted preflight rejects before the first
   evaluator instruction even if fusion would omit it. A forbidden source
   arm also fails with harmless output. See [forgery tests](../../tests/test_restricted_execution_lifecycle.py)
   and [emitted WRITE and structural controls](../../tests/test_restricted_execution_boundaries.py).
5. **Failure inside fusion.** Suppose a parent P calls F whose child N
   executes ARG with a name absent from the environment. At the failing
   offset the authenticated map identifies F, N, their versions, member
   artifact, original PC, and logical call site P. Restore that context
   before executing ARG. Preserve the machine's `language/unknown_name`
   detail and normal handler unwind. A shared or inlined occurrence uses
   the actual continuation chain. Emit logical opening events in order,
   including repeated visits, with owner, source, producer and invocation
   evidence. Map every potentially failing substep separately. Missing
   coverage rejects admission. A host fault stays outside language handlers
   and trace failure cannot mask it. See [machine._execute](../../shear/machine.py)
   and [authenticated failure traces](../../tests/test_execution_proof.py).
6. **Specialized evaluation.** Bind normalized typed declaration bytes,
   generator and generated source versions, actual specialized entry and
   artifacts, registration assumptions, compiler and semantic authority,
   policy and evaluator selection. Record derivation from the requested
   operation without claiming the generic function executed. Pass subject,
   remaining budget and live callbacks at runtime. For normalized AllOf
   of External a_vio and z_sat with budget 2, spend one on the root and
   one on a_vio. Suspend, invoke a_vio once, authenticate resume and
   short-circuit on Violated. Never invoke z_sat. A standalone External
   with zero budget returns Unknown without callback. Nested folds pass
   actual remaining budget. Preserve callback ordering, exceptions and
   host failures, including failed resume. A changed declaration or assumed
   registration requires new admission. Writes, trials and activation must
   retain the same acceptance, rejection, atomicity and observable callback
   behavior. Never cache verdicts or replay effects. See [budget vectors](../../tests/constraint_function_oracle.py),
   [specialization scope](GH-123-AUTOMATIC-SPECIALIZATION.md) and
   [runtime boundary tests](../../tests/test_restricted_execution_boundaries.py).

## Open — owner decisions

- Should a follow-up authorize B's checked layout, and which route may use
  it? Keep original chunk identity and existing VM opening evidence until
  an owner approves any revised execution interface and independent oracles.
- Is serialized boundary observation sufficient for future concurrent
  invalidation, or must individual instructions be interruptible? Keep
  concurrency outside the proposal pending that decision.
- Should transformed instructions, inlining or specialized evaluator
  selection become supported production paths? Require a separate decision
  on transformation authority, validation, provenance and equivalence
  evidence before enabling them.

The Plan supplies the entire design deliverable. No Execute work remains
within GH-130. Independent Review must assess the committed proposal before
publication.
