# GH-123 scoped execution and resource audit

Independent source audit at `5f9ba38aa7e4b08fadc2a17db777a55a4cf32156` against
`f994a2d59b0f6f890f4800effe209d88e1c838c1`. The ledger below incorporates the follow-up changes through
`c1702576c4b4a93aeac1e71f370d65a84a20b210`. Test references identify checks to maintain.
They do not certify a fresh run of those suites. The accounting follows
`docs/spikes/constraints_as_functions_mechanisms.md` and section 8 of
`docs/constraint_functions_complete_benchmarks.md`. GH-123 tests sufficiency.
No migration or net-savings score is assumed.

## Follow-up through 636795c

See the [case-level route audit](GH-123-ROUTES.md) and
[qualification measurements](GH-123-QUALIFICATION.md). The following
verdict and ledger describe the earlier revision. Three additional
constraint-specific rules apply to the integrated candidate.

**21. External leaf compilation, added.** In
`tests/constraint_functions_complete_candidate.py`, an exact External root
selects `_external_leaf_entities`. The admitted START program reads the
declaration name, checks budget, and either returns Unknown or emits the
request and remaining budget with an empty frame chain. RESUME returns the
callback verdict because the root has no parent. The host still authenticates
both entries. Other roots use the general continuation. Each layout occupies
one slot per generation and authority. Evaluator name, subject and budget
remain invocation data. Test distinct frames, shared capacity, callback
replacement, failure identity and revocation before resume.

**22. Short registered groups, added.** In
`tests/constraint_functions_specialized_source.py`, an AllOf or AnyOf with
at most eight leaves including External uses local bindings. The generated
program checks each absolute visit position before lookup. It carries an
Unknown result forward until a decisive child overrides it. Longer groups
and composite children still use linked evaluation. Exercise both folds,
missing and registered names, decisive results and the eight-to-nine split.

**23. Negation chains, added.** The same generator counts a root chain of
Not nodes ending at one leaf. There is only one possible path. The emitted
program checks that the budget covers the entire chain and leaf, evaluates
that leaf once, and calls SHEAR negation for odd parity. Unknown stays
Unknown for either parity. Test odd and even chains, a missing External,
an integer and exhausted, exact and unbounded budgets. Neither lowering
receives a subject during compilation.

This brings the fixed ledger to 23 rules, 13 generic and ten specialized,
16 additions and seven extensions. All M and N obligations remain. There
is no removal credit. The specialized adapter remains opt-in.

## Verdict at c170257

**Inconclusive under sections 10–12. Keep GH-123 open.** Independent
review found no reproducible counterexample establishing a negative
outcome. A resource rejection would also require owner confirmation.

The grouped local run passed 77 of 78 methods. The remaining method
passed alone in 5.017 seconds with its original five-second timeout.
The test expects a blocked child and checks its progress markers.
The child imports the default evaluator and does not inherit the scope.
This resolves the outstanding test failure without establishing isolation
of the scoped continuation.

```sh
PYTHONHASHSEED=0 python3 -m unittest tests.constraint_functions_external_acceptance.FrozenExternalAcceptance.test_nonterminating_external_is_isolated
```

The local evidence bundle uses the following paths relative to its root.

| Record | Coverage and limits |
| --- | --- |
| `check-final-scope.py`, `gh-c170257/oracle.log`, `depth.log`, `rest.log` | Scope enabled in the parent, capacity 128. Includes 304 semantic vectors, 17 boundaries and fault propagation. Individual probes can use other entry points. |
| `gh-c170257/generated.log` | 2,152 cases including fixed vectors. 469 deployments at capacity 512, peak 5,399,976 KiB. This run exceeds the default slot count. |
| `gh-c170257/resource.log` | Five inspection tests passed with zero scoped deployments. These checks cover inspection independently of specialized execution. |
| `gh-c170257/lanes.log`, `core-repeat.log`, `probes.log`, `golden.log` | Seven lanes passed initially. Core exceeded its timing limit under load (8.47 against 8), then all 316 passed unchanged. 21 probes passed and golden comparison against f994a2d had zero failures. |
| [CI 51631782111](https://github.com/NadOby/shear/actions/runs/51631782111) | Ordinary tests and eight frozen shards passed on the default route. |

**Immediate successor.** Qualify the pinned candidate against the unchanged
incumbent using the [benchmark protocol](../constraint_functions_complete_benchmarks.md).
Measure compilation, preparation, cold execution and representative warm
median and p95 with uncertainty, including 8, 64 and 256 nodes. Earlier
representative and scaling timings need an applicability check before reuse.
Measure retained trace bytes as calls increase at fixed key count, then
peak and retained memory as distinct keys increase through 128 and release.
Preserve raw observations and environment details alongside the runtime
workers and resource JSONL. The warm success ratios below clear the initial
ceiling only for those operations.

Before positive acceptance, map T1–T9 and mandatory Task 24 grader results
to their actual routes, including inspection work and allocations, fallback
exclusion and live isolation. The ledger records obligations, and independent
review of the verdict does not certify every obligation.

## Routes and incumbent mechanisms

In the following tables, adapter means
`tests/constraint_functions_complete_candidate.py`, generator means
`tests/constraint_functions_specialized_source.py`, and restricted means
`shear/hosted_bootstrap/restricted.py`. The selection boundary matters.

* Within `specialization_scope()`, ordinary `semantic` and runtime admission
  with an empty external context use `_run_scoped_specialized`. On a miss,
  `entities` emits a program, `load` constructs source and a fresh executor
  deploys it. Every hit still calls `RestrictedExecutor.run` on
  `constraint.specialized.entry` with subject, budget and registrations.
* `CandidateAdmissionContext.evaluate_constraint` in
  `tests/constraint_functions_runtime_admission.py` selects
  `_run_external_continuation` for **any** nonempty external context.
  This includes constraints without External nodes. The start and resume
  invocations share a scope-owned executor. START receives the subject,
  declaration and budget. RESUME receives the continuation token and verdict.
  Both use exact snapshots where available and verification elsewhere.
  A constant verdict registration in `semantic` instead uses SHEAR lookup.
* Outside the scope the ordinary adapter uses the shared registered
  evaluator. Public preparation interception, `trace_budget`, reconstruction
  and narrow inspection probes have separate entry points. Their success
  alone does not establish specialized execution. Ordinary `Runtime`
  without the candidate context and public `Constraint.evaluate` continue
  to use the incumbent.

| Rule | Incumbent and scoped disposition | Verification obligation |
| --- | --- | --- |
| M1 dedicated evaluation | Retained for public evaluation and default admission in `shear/constraints.py` (`Constraint._evaluate`, `_check`, composites) and `shear/runtime.py`. Scoped execution avoids these calls. Python still traverses declarations and dispatches by class during generation. The emitted SHEAR executes the tests and control flow. Live callbacks use the SHEAR continuation interpreter. | Poison the incumbent and host lowering, witness exact admitted chunks, force verdicts and faults on each selected route. Review whether the fixed translator meets the approved architecture. |
| M2 node accounting | Retained `_Evaluation.step` for control, avoided on scoped calls. The generator independently encodes visit positions or a remaining count. The continuation uses `BUDGET_STEP`. These are ordinary SHEAR computations with specialized generation rules. No generic fuel mechanism was added. | Check zero, unbounded and boundary budgets, short circuits and missing roles on each layout. The separate `trace_budget` program cannot witness the generated program's visits. VM call-depth refusal remains distinct. |
| M3 named authority | Retained `External._check` and `EvaluationContext.externals`. The specialized constant route uses `REGISTERED_LOOKUP` in SHEAR. The live route duplicates host lookup and missing-name handling through the adapter and reuses `Evaluator.evaluate` and, when supplied, `RestrictedRegistry`. | Verify dormant, missing, repeated and replaced evaluators, malformed returns, canonical subjects and revocation before resume. Check lookup failure through language catch. |
| M4 host failures | Shared and retained `_HOST_FAILURES`, `_record_host_failure` and `_is_host_failure` in `shear/constraints.py`, `shear/machine.py` and `shear/machine_errors.py`. The continuation bridge records exceptions from callback invocation. | Verify identity through catch, nested invocations, lookup failures and failing trace sinks. |
| N1 canonical declarations | Retained `Constraint.canonical_node`, `from_content`, constructors, sorting and deduplication. The adapter parses test inputs and serializes the normalized declaration for cache identity. | Exercise reordered duplicates, typed keys, reconstruction and malformed fields. |
| N2 three results | Retained `ConstraintResult`. Strong Kleene rules live in generated branches, linked helpers and `shear/examples/constraint_continuation.py`. Adapter `_observation` and the admission context validate transport. | Check empty folds, Unknown followed by decisive children, invalid results and forced VM faults. |
| N3 admission | Retained and extended in `shear/runtime.py` through `_evaluate_admission_constraint` in `_check_content`, `_failed_constraint_relation` and `Runtime._stage_cells`. Version loading, writes, activation and trials still stage and reject according to Satisfied alone. | Exercise real operations with immutable before/after snapshots, including failure, recovery and invalid evaluator results. |
| N4 subjects | Shared `shear/relations.py:role_subject` and `shear/runtime.py:_failed_constraint_relation.content_of` form endpoint and owned-subtree content. Generated Role links use the SHEAR finder. | Verify missing roles, maps, ordered endpoints, descendants and writes to affected subtrees. |
| N5 semantic identity | Shared canonical StateID and VersionID. Evaluator source, deployments, proofs and the private parent index are separate from constrained state identity. Compiler changes have their own declared golden scope in `tests/golden_changes/GH-123.txt`. | Check identical constrained content across deployment, replacement, trial and activation. Audit compiler identity deltas separately. |

All four M rules survive in the repository. All five N obligations remain.
Verified removals **0**. Full migration of public callers is unresolved.
G1 calls and closures, G2 tagged catch/raise and G3 call depth are shared.
G4 lowering and G5 admitted execution are extended below.

## Fixed changes on these paths

Count one rule per row. The count describes this implementation against
the GH-123 baseline, including test-host integration. It is not a forecast
of the additions in a migrated product. Source emission and the rules
selecting code layouts count separately from emitted ordinary SHEAR bodies.

| Rule and status | Scope and implementation | Direct checks and maintenance |
| --- | --- | --- |
| 1. Kind inspection, added | Generic `semantic_access.inspect`, INSPECT. Preserve the value and distinguish all kinds. | Projection and resource acceptance, shallow access to large canonical inputs. |
| 2. Length, extended | Generic `semantic_access.sequence_length`, LEN. Code points, bytes, containers and public record widths. | Sequence acceptance, byte length and empty inputs. |
| 3. Indexed access, extended | Generic `sequence_item`, ITEM. Canonical map order, byte decoding and bounds. | Typed keys, repeated indexing, invalid indices. |
| 4. Named fields, added | Generic ITEM plus `_fields` and VM operand checks. Only public cell, relation and constraint schemas. | Check every supported field, missing fields and opaque values. |
| 5. Slicing, extended | Generic `sequence_slice`, SLICE. Bounds, output kind and ordered entries. | Sequence and adversarial projection tests, proportional output costs. |
| 6. Record construction, added | Generic `semantic_access.record`, RECORD. Includes a fixed constraint-form and arity table in `_make_constraint` and typed endpoints and roles. This is construction without predicate evaluation. | Nested-record and reconstruction suites, schema drift and invalid forms. |
| 7. Value operation failures, extended | Generic `shear/machine_semantics.py:_failure` and `machine.py` attach structured errors with operation, argument, node and function provenance. | Failure acceptance and catch behavior including host errors. |
| 8. Proof issuance and reuse, added | Generic `execution_proof.py:issue_execution_proof` and restricted `_execution_proof`. Pin issuer, deployment, Version, generation, entry, policy, verifier and preflight set. Serialize publication with invalidation and use weak deployment keys. | `test_execution_proof.py` for verifier changes, policy isolation, revocation races and collection. |
| 9. Definition authority, added | Generic `_authenticated_definitions` independently decodes canonical source. `machine._definition_for` and `_PinnedResolver.for_definition` use proved definitions at openings. | Poison mutable memos before and after issuance, test nested definitions. |
| 10. Live binding checks, extended | Generic `_Admission`, `_check_lifetime`, `_check_deployment` and `_PinnedResolver.for_version` recheck active authority, complete artifact bindings on invocation and original allowed chunks at openings. | `test_restricted_execution_lifecycle.py`, unrelated substitution, restoration, revocation and forged artifacts. |
| 11. Exact snapshots, added | Optional generic `_ArtifactSnapshot.capture/verify` binds authenticated field identities and nested identifier payloads. Unsupported shapes still use full verification. | `test_exact_artifact_snapshots.py`, capture races, in-place changes, unsupported literals, recovery. |
| 12. Trace attribution, extended | Generic restricted `_Invocation`, `_record_operation`, `_failure_trace`. Attribute registry outcomes to the obtained proof and preserve primary failures. | Verify actual target, operation, provenance before and after proof acquisition and trace faults. |
| 13. Admission authority selection, added | Constraint-specific runtime hook and `CandidateAdmissionContext`. The hook receives canonical subjects and enforces a typed result. An absent hook selects the incumbent. Any present callable can supply a typed result, so the hook itself does not authenticate execution. | Runtime, binding and authority suites, including no fallback after a selected evaluator fails. |
| 14. Declaration compiler, added | Constraint-specific generator `entities`, `compile_node`, `fold`, `_leaf`, `_bind_role_child` and adapter `_projection_static_closure`. Lower normalized forms to static calls and inject charge checks. | Differential tests for all nine forms and typed OneOf literals. Maintain parity with the separate generic and continuation bodies. |
| 15. Flat-group lowering, added | Constraint-specific `flat_fold` links groups of eight determinate leaves with absolute budget positions. | Both folds at group boundaries, mixed and one-sided leaves, duplicates and decisive exits. |
| 16. Bounded-range lowering, added | Constraint-specific `range_fold` selects a bounds table and two-function loop for more than eight fully bounded IntRange leaves in a top-level flat fold. | Test eight versus nine leaves, both folds, kind failures, inclusive endpoints and per-leaf exhaustion. |
| 17. Scoped deployment lifecycle, added | Constraint-specific `specialization_scope` and `_run_scoped_specialized` use a locked context-local dictionary keyed by canonical declaration bytes, ordered registrations, compiler generation and private authority. Default capacity 128, rejection on overflow, clear on exit. | `constraint_functions_specialized_scope_checks.py` covers reuse, capacity, invalidation and release. Test retained references and distinct authorities. |
| 18. External continuation bridge, added | Constraint-specific adapter `_run_external_continuation` validates the request envelope, selects the callback or Unknown and resumes admitted SHEAR with a token and verdict. | External acceptance and proof tests for call order, denial, suspension, identity, blocking and resume failure. |
| 19. Continuation deployment reuse, added | Constraint-specific `_scoped_continuation` shares a deployment across live declarations and budgets. It consumes one cache slot. Outside scope, `_private_dynamic_preparation` still caches each declaration and budget. | Preparation-cache tests, invalidation, retained bytes under key churn and callback replacement. |
| 20. Trial context propagation, extended | Generic `Runtime.trial` uses its class-bound isolated runtime factory. The candidate subclass wraps explicit trial conditions in the same admission adapter. | Verify explicit and nested contexts, new budgets, writes, provenance and isolation. |

By this convention the 20 rows contain 13 generic and 7 specialized rules,
13 additions and 7 extensions. Schema cases are grouped under the operation
that enforces them. The generic operation changes span `shear/operations.py`,
`syntax/`, `bytecode.py`, `examples/compiler_source.py`, `instructions.py`,
`hosted_bootstrap/restricted_policy.py`, the VM and bootstrap manifest.
Check host and hosted lowering together. The normalizer, static declarations
and test-fixture parsing do not compute verdicts. The generated predicates,
folds, finder, explicit budget state, registration search and continuation
frames are ordinary program content. The fixed host rules selecting and
authorizing these programs remain chargeable even in `tests/`.

The retained parent dictionary in `shear/ownership.py:_ownership_indexes`
and `shear/state.py:State._parents` reuses existing ownership validation.
It is an implementation cost of N4, with one entry per owned entity and
no additional semantic rule. Verify absent entities, immutability and IDs.
The non-scoped generic deployment caches, public preparation variants,
projection/reconstruction/trace probes and alternative verifier experiments
are outside this count. A product combining those paths requires its own
accounting. This ledger gives no deletion credit for a bypass.

## Review and resolution

- `f507c77` binds both compiler generation fields to the issued positive
  integer and checks the session runtime. Even a matching alias in the
  generation map must reject before execution. Both registry and executor
  traces use proof-owned root identifiers after proof acquisition. The
  executor emits no event for a failure before deployment authentication. See `test_execution_proof` and `test_exact_artifact_snapshots`.
- `a7bd6b5` preserves the VM admission adapter across explicitly configured
  trials, including nested trial writes. Callback method retrieval now
  occurs inside the host failure guard on demand. A dormant evaluator with
  a raising property no longer interferes with unrelated admission.
  A requested lookup failure escapes a SHEAR catch with identity intact.
- `c170257` includes a scoped continuation deployment in capacity and
  release accounting. The follow-up review caught a malformed subject
  consuming a slot and numeric generation aliases reaching a warm cache.
  Input and generation checks now precede lookup. Revocation inside
  a callback prevents resume and subsequent replay.

## Runtime success measurements

Run from the repository root with an unused output path.

```sh
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier native --runtime --repeat /tmp/gh-rt-c170257
```

At `c170257`, three fresh processes each measured 40 alternating pairs per
operation after 30 warmups per side and independent batch calibration.
Each worker shares one scope. The recorded input digest identifies the
target StateID only. The workload name and benchmark code specify the
operation, context and callback. All 72 calibrations reached the 20 ms
target. During sampling, 403 control and 326 candidate blocks out of
1,440 per side ran below 20 ms. All observations are included.
The table reports ratios to public Runtime using the same state and
evaluation context contents. Intervals use 2,000 stratified bootstrap
replicates with seed 123. Percentiles describe block averages. The cell
holds 7. The relation adds a role-constrained range check. The live External
checks the cell through a callback. Writes repeat 7. Activation and trial
include creating an empty runtime. All operations include a read. A separate
guarded call verifies both relation deployments or both callback entries.

| Workload | Median × [95% interval] | p95 × [95% interval] |
| --- | ---: | ---: |
| cell_load | 18.3 [16.5–19.4] | 17.1 [12.2–20.0] |
| cell_write | 33.8 [31.5–37.0] | 35.7 [34.2–41.1] |
| cell_activate | 9.9 [9.0–10.6] | 9.9 [8.9–11.0] |
| cell_trial | 9.9 [9.1–10.9] | 9.0 [7.2–12.5] |
| relation_load | 50.5 [46.4–55.1] | 47.9 [42.6–55.1] |
| relation_write | 69.8 [62.2–74.0] | 75.1 [60.7–81.3] |
| relation_activate | 31.9 [30.1–34.0] | 32.9 [31.5–37.7] |
| relation_trial | 35.1 [31.2–37.7] | 33.3 [29.6–36.2] |
| external_load | 399.0 [361.8–434.3] | 321.0 [166.2–423.8] |
| external_write | 857.3 [796.1–933.6] | 836.7 [719.9–914.5] |
| external_activate | 186.9 [172.8–200.2] | 172.0 [159.4–191.0] |
| external_trial | 196.8 [178.4–211.1] | 157.6 [141.8–175.1] |

All 24 point estimates and their upper bounds fall below 1,000×.
The three raw workers and summary are local in `/tmp/gh-rt-c170257/`.
These exploratory results cover successful operations. They do not measure
rejection costs, mixed graphs, callback churn or repeated deployments.
Executor trace storage grows with invocation count even at fixed cache
capacity. The default unscoped preparation caches remain unbounded.

## Resource and release diagnostics

Run `python3 tests/constraint_functions_scoped_resources.py` from a checkout
containing `c170257`. The probe exports the measured revision and runs one
fresh Linux process per workload. The scaling inputs match the 8/64/256
AllOf workload. The live case invokes External("check") with integer 7,
an unbounded budget and a callback returning Satisfied.

| Case | Artifacts | Payload bytes | VM dispatches | Peak warm Python bytes | Process peak KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8 | 202 | 164,478 | 468 | 6,954 | 39,108 |
| 64 | 55 | 50,913 | 7,573 | 43,400 | 38,744 |
| 256 | 55 | 65,121 | 30,613 | 152,174 | 38,840 |
| Live | 904 | 744,172 | 257 | 6,824 | 41,540 |

Payload sums the canonical input bytes to admitted target artifact IDs.
Compiler artifacts, Python object overhead and metadata caches are excluded.
VM dispatches include one synthesized return per scaling case and three
for the live case. Live start and resume took 218 and 39 dispatches.
Python peaks are the largest incremental tracemalloc peaks across three
individual warm calls. Process high water marks include interpreter startup,
imports and preparation before allocation and instruction instrumentation.

Every tracked executor, deployment, artifact set, target runtime, proof and
target artifact cleared after scope release and two garbage collections.
This does not imply immediate RSS reclamation. Three calls added three
events per scaling case and six for the live case. Long-lived trace growth
and the peak memory of many simultaneous deployments remain separate costs.
