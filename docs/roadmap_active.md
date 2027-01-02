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
| 1 | List which instruction runs on which route, with a test ([#213](https://github.com/NadOby/shear/issues/213)) | The list shows the gaps between the routes |
| 2 | Revise the whole documentation ([#339](https://github.com/NadOby/shear/issues/339)) | Some decisions and additions are hardly documented, and some old text misleads. Every later step starts from it |
| 3 | Share functions and types between files ([#356](https://github.com/NadOby/shear/issues/356)). The loader joins the files, without new syntax | Every new program now copies its types from the last one |
| 4 | Recursion with a limited depth and nested data in native code, designed together. The Python machine gets rid of its own limit for deep data ([#295](https://github.com/NadOby/shear/issues/295)) | The safe depth usually comes from the depth of the data. All later steps walk trees |
| 5 | First usability trial ([#373](https://github.com/NadOby/shear/issues/373), [results](#what-the-first-usability-trial-showed)): an agent gets only the command, its help and its errors, and writes a program | It finds unclear errors while they are cheap to change. It does not need a native compiler. Small local coding models take part too: if one of them gets by, the help and the errors are good enough, and many runs cost nothing. The runs are started by hand in CI, one job for each model, and never block a merge. Programs that work can enter the [corpus](corpus.md#5-programs-on-disk) |
| 6 | Proof checker in SHEAR ([#391](https://github.com/NadOby/shear/issues/391)). The Python search writes down its steps, the checker confirms them | It is small, and a mistake in the search can no longer make a false claim pass |
| 7 | The source of the SHEAR compiler in a `.sr` file ([#395](https://github.com/NadOby/shear/issues/395)), first with the same graph and then with types. [#251](https://github.com/NadOby/shear/issues/251) asks for readable views of it, which is a smaller step | It needs step 3. Later steps add more compiler parts beside it |
| 8 | Collect the claims of a program in SHEAR | With step 6, what must be trusted about sums of integers is then in SHEAR. Ranges, kinds and shapes (`shear/facts.py`) need the same, so its plan says what happens to them |
| 9 | Build and cut strings in native code | It can already hold and compare them. The translator writes text, and the parser reads it |
| 10 | Translator to native code in SHEAR | Needs steps 3, 4 and 9. Python stays to compare with |
| 11 | Parser in SHEAR | Needs steps 4 and 9 |
| 12 | Proof search in SHEAR, then programs that start by themselves | New programs need new proofs, so a compiler without Python needs the search |

Write two or three small programs for each new native feature. After each step, go through the
[questions to ask](questions.md). The first time is before step 6 and covers steps 1 to 5. It was planned after
step 4, but step 5 tests the same things from outside, and its results belong into the same round.

Steps 1 to 7 are done. Steps [6](experimental/GH-391.md) and [7](experimental/GH-395.md) have pages with their results. Step 8 has a plan that the owner accepted: Python
searches and writes down what it found, and a small SHEAR program checks it. Why not write the search in SHEAR too? It is large, step 12
needs it anyway, and it need not be trusted if its answers are checked. Step 8 has three parts:

- A: a SHEAR program lists every claim. [Done](experimental/GH-401.md).
- B: Python writes down a fact for each node, such as "an integer from 0". SHEAR checks ranges, kinds and shapes. [Done](experimental/GH-406.md).
- C: SHEAR makes the relations between integers itself, from the conditions around a place, and then calls the checker of step 6.

Three things that waited for step 6 are due too: the questions above, and two of the open points below, about cells and functions as
values in native code and about [#341](https://github.com/NadOby/shear/issues/341). Both can wait until step 10, because step 8 needs neither.

There is no C program in between that starts native code. Programs that start by themselves
wait until SHEAR makes them without Python. Until then the tests load the native code.

Steps 8, 10, 11 and 12 replace parts of the compiler. Each
needs a plan that the owner accepts first.

**Open:**

- Changing a table in place. Native code now copies the whole table for each update. Step 4
  [measured it](experimental/GH-359.md#what-copying-a-table-costs): fine up to a few thousand items, and a tree that
  shares its parts stays fast after that. So nothing asks for it yet. Measure again before step 10.
- A limit for the size of built data. Native code cannot walk a tree that another function built, because no
  contract can say how high it is or how many parts it has. A program can pass a limit along instead. Step 8
  only walks data that it gets from outside, which native code can measure. Steps 10 and 11 build trees and walk them, so decide before step 10 whether contracts get a word for it.
- Cells, functions as values and functions that replace themselves in native code. The compiler
  may not need them, but programs that change while they run are a goal of SHEAR. Decide
  before step 10, together with #341.
- Tools for agents and editors. `--check` shows all problems with file, line and hint, also as data. The stronger
  model of step 5 called it for each of its programs, 9 times in all. Answers about callers and contracts are
  still missing. A language server could be a thin layer over the same functions. Decide with a larger interactive
  trial.
- A larger interactive trial: several stronger models, several runs each, in a folder that they really cannot leave,
  with a log of every call. It waits because it needs preparation, and the small trial still found enough to
  correct. Do it at step 11 at the latest, because the parser in SHEAR fixes the syntax and the messages a second
  time. Do it earlier if much of them changes before.
- A compiler that documents itself, as in the language Blood. Pages such as [learn.sr](learn.sr) and the output of
  `python3 -m shear --language` are written by hand today, and tests only check that their examples are right. Later
  they can be made from what the compiler itself knows: its constructs, instructions, contracts and hints. Then
  a new construct cannot be left out of the help. Look at it when the parser is written in SHEAR (step 11), because
  the grammar is then data that a program can read.
- Which compiler machinery a native program carries so that it can change itself, and whether the
  machine written in SHEAR is part of it. The compiler alone may be enough. An interpreter could
  also help an editor or incremental compilation. Investigate it after step 6, before the point
  above is decided ([#341](https://github.com/NadOby/shear/issues/341)). Until then that machine gets no new work.
- Names for integers of a fixed width, such as `U8` and `U32`, as a layer for calls to and from C. They
  can be ordinary types in a shared file, so that the checker proves that a value fits. Look at it with
  step 12.

### What the first usability trial showed

Two kinds of trial, in January 2027:

- **Three small models** (two for code with 3 and 7 billion parameters, and a general one with 4 billion) wrote 54
  programs for each version of the help, with up to four attempts for each
  ([numbers](https://github.com/NadOby/shear/issues/375#issuecomment-8296142203)). With the first version of
  `--language` and of the messages 16 were right in the end, with a better page and better messages 28, and with
  worked examples on the page 40.
- **One stronger model with tools** (Claude Haiku) got a folder with the command and four tasks. All four programs
  were right, after 91 calls of the command ([#378](https://github.com/NadOby/shear/issues/378)).

What follows from it:

- Worked examples helped the small models to write a program right at once: 35 of 54 at the first attempt, 17 without
  them. So a new construct gets an example in `--language`.
- Messages helped some models only. One gained much from the better page and messages (4 to 13 of 18), the other two
  hardly (6 to 7 and 6 to 8).
- A message needs the real cause and the code to write. "Say what is missing with an `if`" cost the stronger model
  three extra programs, because it did not say which `if`.
- A correct program that the checker cannot prove is the worst case: the model makes the type weaker, and nobody
  notices. Such a case is a mistake of the checker, not of the program
  ([#377](https://github.com/NadOby/shear/issues/377)).
- The workflow `usability.yml` stays. Run it again after larger changes of the syntax or the messages, because nothing
  else shows whether they help.

The limits: the tasks are small, some examples of the help are close to the tasks, and the results vary by chance.
Each version changed several things at once, so the share of one change is not known. The page and the messages
changed again after the last run. The stronger model made one run and was kept to its folder only by instruction.

## Native execution

- The [hosted bootstrap](hosted_bootstrap.md) rebuilds the SHEAR compiler
  with Python services. Rebuilding the same output can reproduce the same bug,
  so keep independent reference observations.
- [GH-274](experimental/GH-274.md) set the present direction: translate SHEAR
  functions once to LLVM, without a heap. With [GH-277](experimental/GH-277.md)
  one native image compiles all nodes of the compiler, and since
  [GH-395](experimental/GH-395.md) that compiler has types and contracts. Python still
  translates the compiler, builds its inputs and admits the results.
  [GH-316](experimental/GH-316.md) and [GH-329](experimental/GH-329.md) do the
  same for ordinary programs. [bytecode.md](bytecode.md#9-where-each-instruction-runs)
  lists what native code can run.
- Readable compiler text loses graph identity when it is loaded again
  ([GH-187](experimental/GH-187-SOURCE.md)). Keep the canonical graph and the
  seed. LLVM is first, on Linux. Custom MLIR remains
  optional. Do not extend the C11 reference.
- The experiments before GH-274 are history, from
  [GH-137](experimental/GH-137-NATIVE.md) to [GH-269](experimental/GH-269.md).
  Each has its page in [experimental](experimental).
  [GH-203](experimental/GH-203.md) lists the host services that native code needed then.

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
- Of the older tickets, trace effective obligations (#212), and exercise diagnostics
  and recovery (#214) with #199. Compare library descriptions (#195) before C ABI
  work (#194). #192 and #193 have lower priority.
- Resolve relevant obligations before a lasting representation choice. Do not wait
  for unrelated language features. Measure resource use and regression cost on
  repeatable workloads.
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
