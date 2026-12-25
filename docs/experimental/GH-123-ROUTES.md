# GH-123 acceptance routes at c170257

Read with the [frozen inventory](../constraint_functions_complete_coverage.md)
and [scoped audit](GH-123-SCOPED-AUDIT.md). This is a source and log review
of the pinned run. The local bundle is `.local/gh123-c170257/`.
`check-final-scope.py` partitions the inventory and enters
`specialization_scope` in the parent. Under `gh-c170257/`, oracle, depth,
generated, rest and resource logs record respectively 4/4, 7/7, 1/1,
60/61 and 5/5 passing methods. The corresponding cache counts are 115,
32, 469, 14 and 0. Only generated used 512 slots. All other groups used
128. Counts describe groups and cannot identify individual machine calls.

## Mandatory Task 24 graders

Both methods passed in `oracle.log`. In
`tests/constraint_functions_complete_acceptance.py`, the execution guard
poisons incumbent evaluation and observes admitted machine entry.

* `test_complete_semantic_oracle` runs `assess` over 304 vectors including
  seeds 0–99, checks the count and vector results, and requires a new
  opening on every vector. Ordinary scoped `semantic` selects
  `constraint.specialized.entry`, including for constant registrations.
* `test_all_frozen_runtime_boundaries` runs `assess_boundaries` through
  `boundary`, checks all 17 and requires a complete passing contract.
  Only `MACHINE_REQUIRED` cases require a new opening. Candidate admission
  uses specialization with an empty external context and the shared live
  continuation with any nonempty context, even for a declaration without
  an External node.

These route assignments follow source selection. The logs preserve method
outcomes without per-case entry IDs. A machine opening alone cannot rule
out additional host computation.

## Coverage by obligation

| Task | Passing evidence and route limits |
| --- | --- |
| T1 composition | Oracle verdict perturbation and fault injection supplement the semantic grader. Depth and generated exercise nested and generated semantics. Direct preparation and intercepted `prepare_semantic` in rest exercise separate evaluator paths. |
| T2 primitives and kinds | Semantic grader, depth and 2,152 generated-family cases including fixed vectors. Rest checks malformed inputs and kind distinctions. Validation may reject before VM entry. |
| T3 budgets | Semantic results and zero-budget callback suppression cover observable behavior. Rest’s `test_budget_consumption_trace` uses a separate trace program. It cannot certify exact visits in either scoped implementation. |
| T4 externals | Rest covers three outcomes, missing registration, canonical subject, host exception and VM failure through external evaluation. Live calls use START and, on callback return, RESUME. Constant registrations in the semantic grader do not exercise host callbacks. The separate child test below covers blocking and recovery. |
| T5 inspection and identity | Rest covers reconstruction, projection, equality, selection, length and slices through dedicated admitted programs. Resource covers shallow access, sequence and map indexing, operands and relation roles through prepared inspection and control calls. Cold and warm timing and Python-traced allocation checks passed. The log lacks paired samples. No scoped cache entries were created in this group. |
| T6 runtime | Boundary grader and rest’s `test_t6_runtime_scenarios` exercise candidate runtime admission. Default runtime regression results cannot establish scoped continuity. |
| T7 failures | Oracle operation faults and rest’s host failure, machine limits and provenance checks distinguish exceptions from semantic outcomes. |
| T8 corpora | Rest’s example replay uses candidate runtime hooks. `test_existing_regressions_remain_mandatory` checks lane membership only. Actual ordinary results are in `lanes.log` and `core-repeat.log` on the default route. |
| T9 authority and isolation | Rest covers rehashed artifacts, issuer, invalidation, replacement, preflight and indirect dispatch. Fresh-process import poisoning runs outside the parent scope. The initial blocked callback failure and standalone results are recorded below. |

## Supplemental checks

Both `rest.log` and `isolation-repeat.log` lack the required
`ADMITTED_EVALUATOR_OPENED` marker on the isolation test. The unchanged
default child passed alone in 5.010 s in `.local/gh123-final/isolation.log`.

The scoped child also passed on the smaller External deployment. It emitted
`SCOPED_START`, `ADMITTED_EVALUATOR_OPENED` and `EXTERNAL_CALLBACK_ENTERED`
in that order and was killed at the unchanged five-second deadline.
A fresh parent scope returned Unknown without dispatch at budget zero.
At budget one it dispatched once and returned Satisfied through RESUME.

Run the supplemental probe separately from timing-sensitive work.

```sh
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_scoped_routes isolation
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_scoped_routes graders
```

The first command runs the frozen child script inside its own scope,
checks the scope-owned START deployment before the admitted opening and
callback markers, and kills the blocked process at five seconds. Recovery
uses a new parent scope with budgets zero and one to check suppression
and successful callback resumption. The second command runs the two
graders under the frozen guard and emits JSON lines with the case name,
entry sequence and artifact IDs. Semantic records include seed, index and
budget. These checks supplement the frozen tests. They do not measure each
internal budget step or establish whole-candidate resource qualification.

## Follow-up route audit

At `95fdbac`, the semantic grader passed all 304 cases with exactly one
specialized entry recorded for each. The supplemental boundary checker
initially rejected two expected paths. The identity case checks projected
equality alongside live START and RESUME. The version case explicitly
opens reconstruction, projected equality and the registered evaluator.
These are admitted SHEAR programs with distinct artifact IDs. The probe
checks these cases separately. The frozen grader still compares all
observations in order, and neither case is counted as a specialized entry.
The call-depth and tail-recursion cases do not open a constraint entry.

The follow-up at `636795c` passed the complete supplemental run with
304 vectors and all 17 boundaries in a single scope using 116 slots.
The new negation and fold checks also compare 14 expressions across three
subjects and nine budgets with public evaluation.

## Plan changes approved by the owner

The owner explicitly approved both changes on 2026-12-25 after comparison
with `69e97fe`. These approvals apply only to the named checks.

* `263589d` corrects one direct-result expectation. With subject 20 and
  budget two, the root consumes one visit and the integer-kind check
  consumes the other. The range is unreachable with that budget. The
  conjunction yields Unknown. The Task 24 vector oracle is unchanged.
* `ad1f128` compares injected copying and repeated sorting with the same
  inspected operation. For materialized roles, the allocation allowance
  above the small case includes 16 KiB, independently measured canonical
  serialization peak growth, and 1.25 times encoded output growth. This
  replaces the fixed 96 bytes per additional role. It leaves the shallow
  allocation limit and warm 1,000× ceilings unchanged.

The remaining 16 candidate-dependent suites match the Plan revision.
The declaration in `tests/golden_changes/GH-123.txt` covers only bootstrap,
compiler and instrument. The comparison with `e2cb46c` reported 52 unchanged,
three changed, zero new and zero failures.
