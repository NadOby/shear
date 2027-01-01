# Active Roadmap

The goal is a standalone SHEAR program that carries its compiler, can
rebuild from a documented foundation and can safely evolve while running.
Use [language principles](language_principles.md) for owner decisions,
[baseline](language_baseline.md) for implemented semantics and
[D3 and D4](roadmap.md#decision-d3-hosted-execution-route) for execution
and bootstrap boundaries. GitHub issues define individual tasks. This
map records dependencies and intended outcomes, not approval of mechanisms.

## Order of work

**Decided:**

Ordinary programs that run natively come first. Independence from Python comes later.
The Python compiler and the SHEAR compiler on the Python machine stay as references.
In the end native code should be able to do all that these two can. The machine written in
SHEAR may stay behind, as in [D3](roadmap.md#decision-d3-hosted-execution-route).

Each step makes the next one possible or cheaper.

| Step | Work | Why here |
|---|---|---|
| 1 | Finish the second realistic program ([#275](https://github.com/NadOby/shear/issues/275)). Then list which instruction runs on which route, with a test ([#213](https://github.com/NadOby/shear/issues/213)) | The list shows the gaps between the routes |
| 2 | Revise the whole documentation ([#339](https://github.com/NadOby/shear/issues/339)) | Some decisions and additions are hardly documented, and some old text misleads. Every later step starts from it |
| 3 | Share functions and types between files. The loader joins the files, without new syntax | Every new program now copies its types from the last one |
| 4 | Recursion with a limited depth and nested data in native code, designed together. The Python machine gets rid of its own limit for deep data ([#295](https://github.com/NadOby/shear/issues/295)) | The safe depth usually comes from the depth of the data. All later steps walk trees |
| 5 | First usability trial: an agent gets only the command, its help and its errors, and writes a program | It finds unclear errors while they are cheap to change. It does not need a native compiler |
| 6 | Proof checker in SHEAR. The Python search writes down its steps, the checker confirms them | It is small, and a mistake in the search can no longer make a false claim pass |
| 7 | The source of the SHEAR compiler in `.sr` files, with the same graph. [#251](https://github.com/NadOby/shear/issues/251) asks for readable views of it, which is a smaller step | It needs step 3. Later steps add more compiler parts beside it |
| 8 | Collect the claims of a program in SHEAR | With step 6, all that must be trusted about contracts is in SHEAR |
| 9 | Build and cut strings in native code | It can already hold and compare them. The translator writes text, and the parser reads it |
| 10 | Translator to native code in SHEAR | Needs steps 3, 4 and 9. Python stays to compare with |
| 11 | Parser in SHEAR | Needs steps 4 and 9 |
| 12 | Proof search in SHEAR, then programs that start by themselves | New programs need new proofs, so a compiler without Python needs the search |

Write two or three small programs for each new native feature.

There is no C program in between that starts native code. Programs that start by themselves
wait until SHEAR makes them without Python. Until then the tests load the native code.

Step 7 replaces a pinned source, and steps 8, 10, 11 and 12 replace parts of the compiler. Each
needs a plan that the owner accepts first.

**Open:**

- Changing a table in place. Native code now copies the whole table for each update. Measure it
  with step 4 and again before step 10, and do it only if a real program needs it.
- Cells, functions as values and functions that replace themselves in native code. The compiler
  may not need them, but programs that change while they run are a goal of SHEAR. Decide after
  step 6 whether they come before step 10.
- Which compiler machinery a native program carries so that it can change itself, and whether the
  machine written in SHEAR is part of it. The compiler alone may be enough. An interpreter could
  also help an editor or incremental compilation. Investigate it after step 6, before the point
  above is decided ([#341](https://github.com/NadOby/shear/issues/341)). Until then that machine gets no new work.

## Native execution

- The [hosted bootstrap](hosted_bootstrap.md) rebuilds the SHEAR compiler
  with Python services. The SHEAR VM is a separate, partial alternative.
  [GH-203](experimental/GH-203.md) identifies missing native operations
  and trusted host services. Rebuilding the same output can reproduce
  the same bug. Retain independent reference observations.
- [GH-184](experimental/GH-184-RESULTS.md) matched the frozen C11 control.
  [GH-188](experimental/GH-188-RESULTS.md) covered three control programs.
  [GH-189](experimental/GH-189-RESULTS.md) exercised seeded faults.
  [GH-205](experimental/GH-205.md) ran the actual upper helper through
  LLVM with borrowed strings. [GH-208](experimental/GH-208-results.md)
  observed linked calls and shared results on the hosted route only.
  [GH-218](experimental/GH-218.md) exercised the fixed G1 arithmetic call
  in LLVM and admitted its escaped result after operand release. Its
  stale-binding refusal and exact retry cover that bounded milestone 1
  case. Assess the clean-checkout rebuild prerequisites next.
- [GH-187](experimental/GH-187-SOURCE.md) found that readable compiler
  text loses graph identity on reload. Preserve the canonical graph and
  seed. [GH-190](experimental/GH-190.md) demonstrated bounded build
  planning. Keep the current build route. LLVM is first on Linux.
  [GH-234](experimental/GH-234.md) locates the A3 translation boundary.
  [GH-235](experimental/GH-235-results.md) exercises admitted LLVM A3
  lowering and exact transport for one input. [GH-238](experimental/GH-238-results.md)
  adds shared admitted comparison lowering across A3 and all three unchanged
  `max_of_two` cases, with bounded result refusal and exact retry.
  [GH-239](experimental/GH-239-results.md) replays one actual linked G1
  compiler entry and admits its returned chunk after producer exit.
  [GH-242](experimental/GH-242-results.md) executes the unchanged GH-66
  case using that exact retained chunk on the hosted machine and verifies
  parity, refusal and retry. [GH-244](experimental/GH-244-results.md)
  admits the first real G2 rebuild descriptor, `child/0.0` (`if`), into
  ordinary staging from LLVM G1. [GH-248](experimental/GH-248-results.md)
  adds the next ordinary admission, `child/0.1` (`eq`), and reuses the
  retained equality producer on a second real descriptor in a separate
  replay. The actual traversal stops at `child/0.2` (`arg`), with its
  hosted chunk and ordered suppliers identifying the next prerequisite.
  [GH-249](experimental/GH-249-results.md) admits that argument as the
  third contiguous result, checks wrong operand and stale binding recovery,
  and reuses the producer in a separate replay.
  [GH-252](experimental/GH-252-results.md) stages the exact retained integer
  literal at `child/0.3`. [GH-257](experimental/GH-257-results.md) stages
  checked LLVM calls with the admitted `evals` traversal and computed
  arity, reuses argument lowering, and extends the ordinary staging
  prefix to 29 of 948 descriptors. [GH-260](experimental/GH-260.md) stages
  `evals/0.5` with six operand slots and 186 ordered openings and extends
  the prefix to 39 of 948. [GH-261](experimental/GH-261.md) stages
  `lower_op/0.10` with a checked None literal and 46 ordered openings.
  The prefix reaches 43 of 948. [GH-263](experimental/GH-263.md) stages
  the checked canonical singleton at ordinal 43 with 46 ordered openings
  and reaches 62 of 948. [GH-266](experimental/GH-266.md) stages the checked
  canonical empty tuple at ordinal 62 with 46 ordered openings and reaches
  173 of 948. Ordinal 173, `lower_op/0.220`, requires checked result transport
  for 1,061 bytes against the prior 1,024-byte limit.
  [GH-268](experimental/GH-268.md) stages that result with 213 ordered
  openings and reaches 206 of 948. Ordinal 206, `lower_op/0.250`, requires
  eight operand slots against the six checked slots.
  [GH-269](experimental/GH-269.md) admits that descriptor with 265 ordered
  openings and observes all 948 admissions in the ordinary traversal
  before publication. G2 remains unpublished and inactive. That route
  interprets the compiler in Python for each descriptor shape, so its count
  is not native compiler coverage. [GH-274](experimental/GH-274.md) replaces
  it as the direction. It translates `upper`, `evals` and `child` once, without
  a heap or knowledge of the inputs. [GH-277](experimental/GH-277.md) extends
  it to the whole node compiler. One native image compiles all 948 descriptors.
  Python still translates the compiler, builds descriptors and admits chunks.
  Custom MLIR remains optional. Do not extend the C11 reference.

## Integration milestones

These are proposed tests of progress. Choose the smallest missing
capability on the path. For each ticket record the current limitation,
the observation that would change it and which milestone it unlocks.

1. **One real linked compiler operation.** Establish lifetime obligations
   (#209) from #208. Compare the same admitted call and whole returned
   result against independent hosted evidence and verified LLVM execution.
   Exercise stale binding, old and new users, release and recovery.
   Distinguish hosted lifetime evidence from native execution explicitly.
2. **Rebuild a useful program from a clean checkout.** Preserve graph
   identity or obtain a reviewed migration. Track source, dependencies,
   toolchain, seed and remaining host work. Compile, execute and compare
   a growing unchanged corpus. Include exact integers beyond machine
   width, stack and memory limits, failure cleanup and retry. Use the
   [GH-210 worked contracts](experimental/GH-210.md) for the A3 comparison
   and the distinction between caller requirements and evidence. Use the
   [GH-211 failure comparison](experimental/GH-211.md) for cleanup, retry
   and the limits of host-effect evidence. Reject
   unsupported inputs explicitly. Never extrapolate from a bounded subset.
3. **Compile the compiler.** Close the actual seed dependency gaps.
   Rebuild successive generations and compare artifacts and independent
   behavior. Inventory every remaining external service. Demonstrate
   independent seed reconstruction before claiming bootstrap independence.
4. **Demonstrate the whole lifecycle.** From a clean environment inspect
   a program, edit it, predict affected entities, build and run it, observe
   one failed update and recovery, activate a valid change, finish old
   work and release retained resources. Verify what ships with the
   standalone program and what still requires an external host.

Repeat the integrated scenario at each newly supported boundary. When
components work separately, prioritize connecting them before adding
another example. A negative result counts when it rules out a route or
identifies a concrete prerequisite with a reproducible witness. It closes
a ticket only when it satisfies the frozen terminal acceptance criteria
in the [publication workflow](roadmap.md#workflow).

## Selecting work

- The [order of work](#order-of-work) comes first. The priorities below apply to
  the remaining tickets.
- P0 combines native self-hosting with prerequisite design. Alongside
  #209, use #210 to separate type contracts, inference and evidence,
  and #211 with #57 to distinguish failure defaults, effects and cleanup.
  Resolve relevant obligations before a lasting representation choice.
  Do not wait for unrelated language features.
- P1 supports the same milestones. Trace effective obligations (#212)
  using #210 and #211. Compare library descriptions (#195) before C ABI
  work (#194). Maintain route coverage (#213) from #64 and measured
  experiments. Exercise diagnostics and recovery (#214) with #199.
  Measure resource use and regression cost on repeatable workloads.
  Keep #192 and #193 lower priority.
- For gaps without tickets, search first and open one bounded issue when
  selected. Preserve project reconstruction, failure provenance through
  optimization, resource accounting and integrated verification as
  explicit milestones. Reuse earlier evidence where inputs match.

## Continuous development

When asked to continue autonomously, work one primary issue at a time
within the session's permissions. Resume pending review or CI first.
Use [the workflow](roadmap.md#workflow). Keep selection independent of
the previous worker's recommendation. Check the current decisions and
dependencies again after closure. Choose the next issue immediately.
A fresh checkout provides instructions only. It starts no background
process, supplies no credentials and grants no publication authority.

Keep a short progress update with goal, result, next action, checks and
limitations. During waits include a realistic next check time. Preserve
enough evidence to resume after context compaction or a usage limit.
Retry transient failures after the stated reset or a bounded delay.
Investigate repeated failures. Switch to independent useful work when
safe. Escalate material decisions with evidence and a recommendation.
Avoid new syntax, ownership regimes, permanent interfaces or changes to
frozen acceptance by inference.

### Definition of done

Apply the relevant questions to the scope. A small experiment need only
answer its stated question. Production claims require integrated evidence.

- What changed in observable semantics, contracts, implementation and
  supported targets? Can a newcomer discover and inspect it?
- Can an independent oracle distinguish wrong behavior? Pair a positive
  case with rejection and recovery. Use mutation, fuzzing and minimized
  replay where useful. Keep acceptance thresholds intact.
- Can a human or agent locate a failure, understand its cause and take
  the right next action? Distinguish semantic, permission and tool errors.
  Keep optional logs bounded and free of private payloads. Verify that
  reporting preserves effects and results.
- Who owns each resource through success, failure and activation? Show
  release or justified retention and account for measurable regressions.
- Update affected specs, coverage evidence and examples. Parallelize
  independent diagnostics, tests or documentation with disjoint ownership.
  Isolate timing-sensitive work. Integrate once, obtain independent review
  and verify CI on the accepted revision. Check closure before moving on.

## Separate work

- [#181](https://github.com/NadOby/shear/issues/181) asks whether admitted
  SHEAR can validate the entire ordered entry chunk. Revisit if parity
  exposes a need for that additional check.
- [#135](https://github.com/NadOby/shear/issues/135) investigates constraint
  performance before [#136](https://github.com/NadOby/shear/issues/136)
  assesses default migration. The [scoped result](experimental/GH-123-QUALIFICATION.md)
  leaves the public evaluator unchanged.

## Deferred tasks

### 25. Field identity under layout change

[Issue #61](https://github.com/NadOby/shear/issues/61) – deferred until
records are planned.

### 26. Content consolidation decision

[Issue #62](https://github.com/NadOby/shear/issues/62) – depends on
Task 25. Decide before undertaking a refactor.

## Unscheduled work

See [Later](roadmap.md#later) for longer-term possibilities.
