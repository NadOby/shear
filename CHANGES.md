# Development Changelog

This is a retroactive architectural development log. It records significant
semantic decisions and milestones rather than individual commits.

## 2027-01
- GH-395. Write [the compiler as a program with types](docs/experimental/GH-395.md). `shear/compiler.sr` replaces the Python code that built it, and the hosted route compiles with it. Its contracts are proven when it is pinned and in the tests, and it compiles itself as native code. Its pinned identity changed once. The first compiler stays as text, and the tests compare both.
- GH-391. Confirm [every proof about sums of integers](docs/experimental/GH-391.md). The search writes down its steps, and a small checker repeats them, so a mistake in the search cannot make a false claim pass. Ranges, kinds and shapes are still decided without a proof. The checker is written in SHEAR, with contracts of its own, and also runs as native code. A copy in Python does the work when a program is loaded, because it is much faster there.
- GH-392. Refuse functions with `on_unknown: check` on [every way to native code](docs/bytecode.md#9-where-each-instruction-runs). One of them dropped the check, so native code could give a result where the Python machine gives an error.
- GH-389. Give the same error on both routes for [a name that is no text](docs/graph_form.md) in code that a program builds: in `arg`, `closure`, `activate` and `trial`. The hosted route ended the whole run before, and `catch` could not handle that. It now passes on what the node says, and the machine reports it. Also, a message that becomes part of a program no longer depends on how much stack the host has left.
- GH-386. Say [which item of a list is wrong](docs/checked_types.md#5-errors) also deep inside, with its whole place such as `item [1][2]`, and which names of shapes there are if a name is unknown. A parameter with the name of a function in another file names that file. `mk(3)(2)` gets a hint.
- GH-392. Refuse functions with `on_unknown: check` on [every way to native code](docs/bytecode.md#9-where-each-instruction-runs). One of them dropped the check, so native code could give a result where the Python machine gives an error.
- GH-389. Give the same error on both routes for [a name that is no text](docs/graph_form.md) in code that a program builds: in `arg`, `closure`, `activate` and `trial`. The hosted route ended the whole run before, and `catch` could not handle that. It now passes on what the node says, and the machine reports it. Also, a message that becomes part of a program no longer depends on how much stack the host has left.
- GH-386. Say [which item of a list is wrong](docs/checked_types.md#5-errors) also deep inside, with its whole place such as `item [1][2]`, and which names of shapes there are if a name is unknown. A parameter with the name of a function in another file names that file. `mk(3)(2)` gets a hint.
- GH-391. Confirm [every proof about sums of integers](docs/experimental/GH-391.md). The search writes down its steps, and a small checker repeats them, so a mistake in the search cannot make a false claim pass. Ranges, kinds and shapes are still decided without a proof. The checker is written in SHEAR, with contracts of its own, and also runs as native code. A copy in Python does the work when a program is loaded, because it is much faster there.
- GH-385. Correct the documents after the first round of [questions](docs/questions.md#results). A program can activate [several times in one run](docs/metaprogramming.md#5-code-in-flight) if no waiting call holds the version before. More decisions say why, and the page of questions has the ones that were missing.
- GH-384. Know the [types of cells](docs/syntax.md#3-expressions) in text: `place.x` works for `cell place: Point`, and `match` works after `let s = shape`. `--check` says every cell with a wrong first value at its place, together with the other problems, and `shear.explain` refuses such a program too.
- GH-383. Say errors of SHEAR where errors of Python came out. Integers with [any number of digits](docs/syntax.md#decimal-conversion) can be compared inside lists, and an update can hold a deeply nested literal on the hosted route. Half of a character in a string is an error with its place, a byte order mark is left out, and `--check --json` always answers with JSON.
- GH-382. Handle a part that a value uses in several places [once](docs/identity_model.md#6-canonicalization) on the Python machine: in `==`, in cells, in checks of types and in closures. The time doubled with each level of such data before. Identities are unchanged. `==` of lists with integers of more than 4300 digits gives an answer and no longer an error of Python.
- GH-378. End the [first usability trial](docs/roadmap_active.md#what-the-first-usability-trial-showed) and write down what it showed. For a value of several kinds, such as `int | str`, the hint now shows the test to write, also for an item of a list. A list that breaks a type of several shapes is explained down to the item that is wrong, such as `item [1] is -1, not int in 0..`. `--language` shows such a test.
- GH-377. Prove the [parts of a value that is built](docs/checked_types.md) with what comparisons say about integers: after `if n <= s.stock:`, the record `State(s.stock - n, s.gone)` keeps `stock: int in 0..`. Such programs were refused before.
- GH-375. Say [every line with an unknown character](docs/syntax.md#9-running-a-program), such as `%`, together with the other problems, instead of only the first one. New hints for a function inside a function, a block that ends with `let`, `if A then B`, and `+` between lists. The hints for loops, division and the remainder show code. The hint for a result without a type names the function that needs one. The page of `--language` has more examples, and says what small models got wrong in the first [usability trial](https://github.com/NadOby/shear/issues/373). The trial runs each task several times, because one run says little.
- GH-373. Let small models write programs with only the help and the errors of the command, in a [usability trial](docs/contributor_reference.md) that is started by hand. `python3 -m shear --language` prints the language in one page.
- GH-352. Say [all that is wrong with a program](docs/syntax.md#9-running-a-program) without running it: `python3 -m shear --check FILE.sr ...`, also as data with `--json`. Refused contracts name file, line and column. Hints say what to write instead of `return`, loops, `list` and other habits from other languages. Calls with a wrong number of arguments are found without types.
- GH-366. Say where a [`let` name](docs/syntax.md#4-blocks) can be used again, and write two conditions of the constraint evaluator with `or`.
- GH-370. Add three programs that [agents wrote](docs/corpus.md#5-programs-on-disk) with only the guide: [summary.sr](programs/summary.sr), [ledger.sr](programs/ledger.sr) and [rle.sr](programs/rle.sr). Most of them run as native code. `decode` in `rle.sr` does not, because a short list of runs can stand for any number of items.
- GH-359. Build [lists and trees with recursion](docs/experimental/GH-359.md) as native code, such as `insertion_sort`, a [sorted tree](programs/sorted_tree.sr) and the [derivative](programs/derivative.sr) of a formula. The storage is known before the call.
- GH-367. Let an item of a typed list keep its type: with `record Runs(runs: Run...)`, [`runs[i].value`](docs/syntax.md#3-expressions) works, and so does `match` after `let run = runs[i]`. This needed a helper function before.
- GH-359. Run [walks over trees and functions that call each other](docs/experimental/GH-359.md) as native code if an argument limits the depth, such as the small evaluator [expressions.sr](programs/expressions.sr).
- GH-363. Ask [questions](docs/questions.md) about the design, the process and corner cases after each step of the order of work, and update the documents in the same ticket as the change.
- GH-359. Run [recursion as native code](docs/experimental/GH-359.md) if the contract limits its depth, such as `factorial` and `fib`. Waiting calls are kept in the storage of the caller, whose size is known before the call. Functions that call each other now have tests of their own for the Python machine.
- GH-360. Show the language in [one commented program](docs/learn.sr). A test runs every call in its comments.
- GH-295. Let data be nested to any depth on the Python machine, such as a [linked list](docs/constraint_model.md) with thousands of items. Types stopped at about 110 levels before.
- GH-356. Load one program from [several files](docs/syntax.md#9-running-a-program): `python3 -m shear FILE.sr FILE.sr ... FUNCTION`. The files share one scope, and errors name the file. The two graph programs now share their types.
- GH-339. Record what a [stripped program](docs/language_principles.md#a-program-can-understand-and-change-itself) is: one that lacks the means to modify itself, in several levels.
- GH-339. Remove what is decided from the open questions of the README, the [state model](docs/state_model.md) and the [semantic graph](docs/semantic_graph.md).
- GH-339. Correct outdated statuses: finished plans are marked as history, and the [active roadmap](docs/roadmap_active.md) keeps only what still matters of the early native experiments.
- GH-192. Add a [guide for newcomers](docs/guide.md), from a first function to contracts, shapes, errors and cells. A test runs every program and command in it.
- GH-344. [Run a program from the command line](docs/syntax.md#9-running-a-program): `python3 -m shear FILE.sr FUNCTION ARGUMENT ...` proves its contracts, runs the function and prints the result. Without a function it lists what the file has.
- GH-339. Bring the [constraint model](docs/constraint_model.md) and the [contract model](docs/contract_model.md) up to date: what is implemented, which questions are decided and which are still open.
- GH-347. CI runs the full suite, now with the acceptances and random programs outside the lanes. Locally only the affected checks run before a push.
- GH-351. Compare the two native translators correctly for a loop whose step always stops at a function that native code does not know.
- GH-339. Write down the owner's decisions since 2026-12-27 in the [language principles](docs/language_principles.md): text as a view of the graph, contracts that are proven before a program runs, native code without a heap. The README describes the present state.
- GH-213. Show [which machine runs which instruction](docs/bytecode.md#9-where-each-instruction-runs): the Python machine all 40, the machine written in SHEAR 29, native code 21. A test keeps the table right.
- GH-275. Write the [second realistic program](docs/experimental/GH-275.md#connected-components): connected components by union-find. The sizes of its tables are proven, and the whole program runs natively. For that, native code can now take a part of a list, as in `t[a:b]`.
- GH-337. Record the agreed [order of work](docs/roadmap_active.md#order-of-work), up to a compiler that does not need Python.
- GH-334. Give 22 of the older [example programs](docs/corpus.md#5-programs-on-disk) types and contracts, all proven before they load. For example, a sum is `n * (n + 1) / 2` and the result of a sort is as long as its input. The compiled code stays the same. Arguments outside the types are now refused, such as a negative `n` or a string for a list; all others give the same results.
- GH-331. [Explain a program](docs/checked_types.md#8-explaining-a-program): `python3 -m shear.explain FILE.sr` prints every contract with its defaults, and for each claim what arrives and whether it is proven, checked later or refused.
- GH-329. Let native code [take its room from a proven contract](docs/experimental/GH-329.md). A loop can now read the list that it is building if its contract limits the length. The graph search runs natively, and arguments from outside get the hosted error.
- GH-275. Write the [first realistic program](docs/experimental/GH-275.md): which nodes of a graph can be reached within a few steps. The length of its list has a proven bound. Native code needs its contract, because the search reads the list that it is building.
- GH-325. Know the first items of a list that was just built: that `[x, ...s]` starts with `x`, followed by the items of `s`. A number times itself is never negative.
- GH-323. Name source files `.sr` instead of `.shear`. The programs stay the same.
- GH-322. Prove claims about integers with the [simplex method](docs/experimental/GH-322.md) in exact integers. It forgets nothing that is known, so more knowledge no longer costs a proof, and programs with many products are checked about four times as fast. An error says if the checker gave up.
- GH-317. Divide integers with [functions written in SHEAR](docs/experimental/GH-317.md) whose result is proven, on the hosted machine and as native code. The language gets no new operation. The checker now multiplies out products of sums.
- GH-316. Load 26 of the 29 [example programs](docs/corpus.md#5-programs-on-disk) from text files instead of building them in Python. Their text and results stay the same.
- GH-316. Write the [first everyday programs](docs/experimental/GH-316.md) as text files in `programs/`, from hello world to FizzBuzz, and compile all but two of them to native code. The translator can now also take loops that nothing proven ends. A guarantee of several conditions inside a case is now proven.

## 2026-12
- GH-313. Remember [arguments that fit their type](docs/checked_types.md), so that a call that is checked as it happens does not repeat the work for the same content. The compiler can now run on the typed machine.
- GH-312. Give the machine written in SHEAR [its types and conditions](docs/experimental/GH-312.md): it only runs lists of known instructions. A chunk with an unknown or malformed instruction is refused before it runs.
- GH-310. Prove [guarantees that say something else in each case](docs/checked_types.md), and give the constraint evaluator written in SHEAR [its types and conditions](docs/experimental/GH-310.md): every verdict is one of the three and no function leaves more budget than it got. A call with `on_unknown: check` is now also refused if an earlier call guarantees the opposite of what it needs.
- GH-306. Write lists as [`[a, ...b, c]`](docs/syntax.md) in program text, instructions as `EVAL(x)` and `POP`, and several `requires` and `guarantees` lines in a `with` block. The graph of every program stays the same and the old spelling can be read. The functions of the example compiler are [proven to return lists of instructions](docs/experimental/GH-306.md).
- GH-296. Test the operations on semantic values and both evaluators written in SHEAR [directly](docs/contributor_reference.md#testing), and close 93 of the 96 mutation gaps found in GH-292. The other three cannot be observed.
- GH-304. Let a function [state conditions between its parameters and its result](docs/checked_types.md) in a `with { ... }` block. They are proven before activation with exact integer arithmetic. `on_unknown: check` checks a call that cannot be decided when it happens. Types profit too: after `a < b`, `b - a` is a positive integer.
- GH-302. [Prove the types of parameters and results](docs/checked_types.md) before a program is loaded, activated or tried, also for old code that is still running. Calls from outside are checked when they happen. Edited program text may change types and function lines.
- GH-300. Let program text [break lines inside parentheses](docs/syntax.md), and print lines of more than 100 characters that way. The program stays the same. Lists in parentheses may end with a comma.
- GH-298. Write [types, fields and `match`](docs/syntax.md) in program text: records, variants and unions become constraint entities with their names stored beside them. The code in the graph stays the same, cells are held to their types, and types of parameters and results are not checked yet.
- GH-293. Let a constraint [name another constraint](docs/constraint_model.md#20-current-implementation-status), so that a type can contain itself. Each state gives the name its meaning, and activation checks live content against the new meaning. Results are remembered within one evaluation, so shared recursive shapes stay cheap.
- GH-292. Add the constraints [`Part` and `Rest`](docs/constraint_model.md#20-current-implementation-status) for the parts of a tuple, in the reference model and in both evaluators written in SHEAR. Programs can build and inspect them.
- GH-290. [Describe the compiler's expressions as shapes stored as data](docs/experimental/GH-290.md), settle 65 of 67 undecided operations and all 6 undecided clauses without changing the program, and find every removed branch.
- GH-287. Write [slices, `+=`, `and`, `or`, `not` and all integer comparisons](docs/syntax.md) in program text as shorter spellings of existing operations. `and`, `or` and `not` are now reserved.
- GH-286. End a [lane run](docs/contributor_reference.md#testing) with every failed test and its lane.
- GH-284. Write [`elif`, `t[i]` and `a ++ b`](docs/syntax.md) in program text, print them by default, and keep the older spellings valid. `elif` is now reserved, so a name spelled that way needs backquotes. The graph and compiled code do not change.
- GH-282. [Try contracts as constraints with roles](docs/experimental/GH-282.md) on the node compiler, prove 86 of 92 clauses, and find that the rest need cases by the first item of a tuple.
- GH-277. [Compile all 948 compiler descriptors with one native image of the node compiler](docs/experimental/GH-277.md), check every storage write, and compare random programs with the hosted machine.
- GH-278. Run [CI tests](docs/contributor_reference.md#testing) once for every pull request update, include the development tool tests, and keep manual diagnostics in their own workflow. A native job runs every native check with the pinned LLVM release and a new seed.
- GH-274. [Translate three compiler functions once into heap-free LLVM](docs/experimental/GH-274.md), size results before the call, and expose stack and size faults with functions unseen by the implementer.
- GH-272. Show [Claude Code sessions and subagents](tools/loop/README.md#claude-code-sessions) with model, effort, tokens and context in the observe console.
- GH-269. [Stage all 948 descriptors with eight checked operand slots](docs/experimental/GH-269.md), verify pre-launch capacity refusal, detect a late-slot swap and reproduce both fresh recoveries before G2 publication.
- GH-268. [Stage a checked 1,061-byte retained LLVM result through ordinary G2 rebuilds](docs/experimental/GH-268.md), verify receiver refusal and recovery, and locate the eight-operand boundary after 206 admissions.
- GH-266. [Stage a checked canonical empty tuple through ordinary G2 rebuilds](docs/experimental/GH-266.md), verify typed refusal and fresh recovery, and locate the result capacity boundary after 173 admissions.
- GH-263. [Stage a checked structured canonical literal through ordinary G2 rebuilds](docs/experimental/GH-263.md), verify field-level refusal and fresh recovery, and locate the empty tuple boundary after 62 admissions.
- GH-261. [Stage a checked None literal through ordinary G2 rebuilds](docs/experimental/GH-261.md), verify typed refusal and fresh recovery, and locate the structured literal boundary after 43 admissions.
- GH-260. [Stage six-operand LLVM descriptors through ordinary G2 rebuilds](docs/experimental/GH-260.md), verify the four-child result and refusal recovery, and locate the next field-type boundary after 39 admissions.
- GH-257. [Stage checked LLVM calls and downstream descriptors in ordinary G2 staging](docs/experimental/GH-257-results.md), verify three exact recoveries, and locate the six-slot transport boundary after 29 admissions.
- GH-252. [Admit the retained LLVM integer literal as the fourth ordinary G2 staging result](docs/experimental/GH-252-results.md), verify two exact recoveries, and locate the checked call prerequisite.
- GH-249. [Admit a retained LLVM argument as the third ordinary G2 staging result](docs/experimental/GH-249-results.md), verify operand and binding failure recovery, and identify the literal dependency.
- GH-248. [Admit retained LLVM equality during ordinary G2 staging](docs/experimental/GH-248-results.md), verify ordered parity and exact recovery, and witness the next argument dependency.
- GH-246. Track the [Python development loop](tools/loop/README.md) and unify the live console and model audit.
- GH-244. [Admit the first real G2 rebuild descriptor from LLVM G1](docs/experimental/GH-244-results.md), verify ordered parity, refusal and recovery, and identify the next uncovered dependency.
- GH-242. [Execute the retained LLVM-produced chunk in the unchanged GH-66 case](docs/experimental/GH-242-results.md), verify hosted parity and recovery, and inventory the first compiler rebuild dependency.
- GH-239. [Replay the admitted G1 compiler entry through LLVM](docs/experimental/GH-239-results.md), admit the whole result after producer exit, and verify linked binding refusal and recovery.
- GH-238. [Replay A3 and the unchanged max_of_two corpus slice through shared admitted LLVM lowering](docs/experimental/GH-238-results.md), with comparison mutants, capacity and binding refusals, and exact retries.
- GH-235. [Replay admitted A3 in LLVM with exact structured results](docs/experimental/GH-235-results.md) and exercise wrapping detection and binding recovery.

- GH-234. [Locate the A3 native rebuild boundary](docs/experimental/GH-234.md) and record the lowering and exact result transport prerequisite.

- GH-57. Document the [host converter effect boundary](docs/activation_model.md#4-mutable-cell-content) and cover activation failure and retry across two runtimes.

- GH-211. [Compare failure, effects and exhausted evidence](docs/experimental/GH-211.md) for the clean-checkout rebuild, including the host converter boundary.

- GH-210. [Work through exact integer and compositional type contracts](docs/experimental/GH-210.md), including a version-bound counterexample, budget exhaustion and recovery.

- GH-218. [Verify one escaping linked LLVM result](docs/experimental/GH-218.md) and stale-binding recovery.

- GH-209. [Map compiler result lifetimes](docs/experimental/GH-209.md) and replay premature release and admission recovery.
- GH-216. Consolidate the [session handoff](handoff.md) and [integration milestones](docs/roadmap_active.md).
- GH-230. Track [model tiers](docs/development_skills.md#model-selection) and reconcile the design summary with accepted decisions.
- GH-227. Keep skill names and descriptions in the discovery header only.
- GH-225. Link `.claude` to `.agents` and give every skill visible metadata, an overview, task instructions, usage guidance and resources.
- GH-222. Share one skills directory and export individual Claude skill packages.
- GH-220. Package [portable development skills](docs/development_skills.md) and a terminal entry point.
- GH-208 [traced linked compiler returns across target activation](docs/experimental/GH-208-results.md).
- GH-205 [executed the compiler upper helper natively](docs/experimental/GH-205.md) against hosted results.
- GH-203 [measured compiler graph and seed barriers](docs/experimental/GH-203.md) for both offline LLVM routes.
- GH-202. Native work follows the [owner-approved language principles](docs/language_principles.md).

- GH-190. Evaluate [admitted SHEAR build planning](docs/experimental/GH-190.md) on the existing LLVM smoke workload.

- GH-188. Compare [direct LLVM control lowering](docs/experimental/GH-188-RESULTS.md) across three unchanged corpus programs and an independent graph.

- GH-189. Check [seeded native LLVM fault detection](docs/experimental/GH-189-RESULTS.md) on both frozen revisions.

- GH-187. Compare [readable compiler and emitter projections](docs/experimental/GH-187-SOURCE.md) with their canonical graphs.

- GH-184. Compare [direct admitted LLVM emission](docs/experimental/GH-184-RESULTS.md) with the frozen C11 experiment on both graph revisions.

- GH-183. Reconcile the [active roadmap](docs/roadmap_active.md) with the completed language baseline and distinguish the C11 reference from proposed direct LLVM IR emission.

- GH-179. Validate complete BRANCH instructions against ordered targets in the native experiment.

- GH-177. Validate complete ADD and LT instructions in admitted SHEAR.

- GH-175. Preserve instruction boundaries when SHEAR validates native calls.

- GH-173. Validate all ten chunk terminators in admitted SHEAR before emission.

- GH-171. Check the root EVAL opcode and comparison name in admitted SHEAR.

- GH-169. Match both EVAL instructions against named operands in admitted SHEAR.

- GH-167. Checked both INT guards in admitted SHEAR before emitting ADD and LT tokens.

- GH-165. Checked the entry condition reference in admitted SHEAR before branch emission.

- GH-163. Resolved ADD references and selected the offset literal in admitted SHEAR.

- GH-161. Resolved both native LT operands in admitted SHEAR and rejected
  ambiguous references before compilation.
- GH-159. Resolved the native call argument reference and checked its
  instruction in the admitted SHEAR planner.
- GH-157. Resolved native branch operations from validated instruction
  descriptions in admitted SHEAR, independent of description order.

- GH-155. Derived the ordered native branch plan in admitted SHEAR and
  used it to emit both return expressions.

- GH-153. Moved native entry comparison and branch emission into admitted
  SHEAR for both frozen revisions.

- GH-151. Moved native offset expression token generation into an admitted
  SHEAR function in the offline experiment.

- GH-137. Added an offline experiment translating admitted SHEAR chunks
  for two fixed graph revisions to standalone native programs via C11.
  See [reproduction and limits](docs/experimental/GH-137-NATIVE.md).

### Research notes

- GH-196. Document [Zig precedents](docs/zig_precedents.md) for build planning, foreign declarations and evidence about library behavior.

## 2026-09

### Semantic identity model

- Established the semantic graph as the canonical program representation.
- Defined semantic values as the fundamental meaningful units of the model.
- Separated EntityID, VersionID, StateID, and runtime identity.
- Distinguished identity from semantic equality.
- Made semantic states immutable.
- Defined StateID from exact semantic state content rather than history,
  provenance, or transformation mappings.
- Added canonical serialization as the basis for semantic identity.
- Made references state-relative and version-pinned.
- Added explicit cross-state reference transfer.
- Added explicit entity mappings for identity continuity across transformations.
- Separated transformation mappings and provenance from state identity.
- Distinguished explicit rebinding from identity-preserving reference transfer.

### Semantic transformations

- Established transformations as functions producing new immutable states.
- Allowed explicit identity mappings across transformations.
- Allowed identity continuity to represent renaming and other structural
  transformations without implying semantic equality.
- Established explicit produce-versus-activate semantics as a design direction.

### Immutability

- Made semantic values immutable through canonicalized content.
- Made state value collections immutable.
- Established immutable replacement rather than implicit mutation as the default
  state evolution mechanism.

### Testing and executable model

- Established the Python implementation as the executable semantic reference
  model.
- Added tests for identity, equality, references, state identity,
  transformations, canonical serialization, and immutability.
- Added GitHub Actions validation for the semantic model.

### Ownership

- Began separating ownership from ordinary semantic references.
- Ownership is treated as a semantic state relation.
- Ownership is directional and forms a forest.
- An entity may have at most one owner.
- Ordinary references may form arbitrary cycles independently of ownership.
- Destruction is defined as an immutable state transformation recursively
  removing an owned subtree.

## Future

Architectural decisions will be added here when they become sufficiently
stable to form part of the SHEAR semantic model.

## 2026-09-20

### Session: Repository refactor

- Refactored the executable test suite from a monolithic test module into
  thematic `unittest` modules under `tests/`.
- Separated tests by semantic concern: identity, canonicalization, references,
  state, ownership, lifecycle, transformations, and continuity.
- Switched the test suite to standard `unittest` discovery.
- Updated GitHub Actions validation to discover tests from the `tests/` package.
- Removed the obsolete root-level test module after its tests were migrated.
- Removed the obsolete `identity_model.py` compatibility facade now that the
  package implementation is the direct semantic reference model.
- Preserved the existing semantic behavior while restructuring the executable
  test architecture.
- Established the development changelog as append-only for subsequent entries.

### Transformation model specification

- Defined transformations as explicit transitions between immutable semantic
  states.
- Defined explicit entity continuity as a zero/one/many relation supporting
  disappearance, creation, split, merge, and many-to-many mappings.
- Distinguished an absent mapping from an explicit mapping to zero
  destinations.
- Defined state-local, one-step reference transfer with validation of
  `StateID`, entity existence, and exact `VersionID`.
- Defined explicit distinction between continuity-preserving reference
  transfer and destination-state rebinding.
- Established that transformation mappings and provenance do not contribute to
  `StateID`.
- Established canonical ordering and validation requirements for transition
  mappings.
- Separated ownership transformation semantics from entity continuity.
- Documented composition and reversibility as distinct concerns rather than
  implicit properties of individual transformations.
- Added `docs/transformation_model.md` as the authoritative specification for
  the current transformation model.
- Marked unresolved transformation semantics explicitly rather than
  prematurely defining them through implementation or tests.

### 2026-09-20 – Transformation composition specification tests

Added `tests/test_transformation_composition.py`.

These tests intentionally document expected composition behavior
without introducing composition implementation.

Covered scenarios:

- continuity chain
- disappearance
- split
- split-merge normalization
- preservation vs continuity
- identity transformation
- associativity

The file acts as an executable specification anchor for future
composition implementation.

### 2026-09-20 – Composition API specification

Added `docs/transformation_composition_api.md`.

Introduced explicit composition result categories:

- Known continuity
- Known disappearance
- Unknown

Unknown represents insufficient continuity information and is distinct
from both continuity and disappearance.

Composition APIs are specified in terms of these three result classes.

## 2026-09-28

### Model/specification divergences fixed

- Transformation application now decides the presence of explicitly mapped
  sources by the mappings alone: a mapped source remains present if and only
  if it is itself a destination of some mapping, and explicit disappearance
  is never overridden. Swap (`A → B`, `B → A`) and shift (`A → B`, `B → C`)
  mappings are now applicable; previously they were rejected.
- Destination validation runs against the resulting destination state, so a
  mapping into an entity that is explicitly mapped to zero destinations is
  rejected as a missing destination.
- Documented that a value change for a source removed by the mappings has no
  effect, generalizing the existing disappearance-precedence rule. The rule
  is marked provisional: rejecting such contradictory definitions is the
  expected future direction.
- Transformations without explicit destination ownership now remove only
  ownership edges involving entities absent from the destination. Explicitly
  mapped entities that remain present (such as `A → A`) keep their ownership,
  as the transformation and ownership models already required.
- Canonicalization is idempotent. Already-canonical content is recognised
  and not wrapped again, so rebuilding a value from existing content (for
  example through `with_changes` or `dataclasses.replace`) no longer changes
  its identity. Canonical serializations, and therefore all existing
  `VersionID` and `StateID` values, are unchanged.
- `Value` equality, hashing and `semantic_equal` use canonical serialization,
  so `True` and `1` are distinct values, consistent with their distinct
  `VersionID`s.
- Owners listed with no children no longer affect state identity; absent
  entities are still rejected.
- Ownership cycle detection is iterative and supports deep ownership chains.
- `make_reference` rejects a value belonging to a different entity.

### Testing

- Added regression tests for each fix in the thematic test modules.
- Added seeded property tests (`tests/test_properties.py`) for
  canonicalization, ownership normalization, application rules, associativity
  of composition, and agreement between chained reference transfer and
  continuity composition.

### Self-modification direction

- Stated the motivating goal in the README: every SHEAR program carries its
  own compiler and retains the ability to modify itself by producing,
  validating, and activating a new version of its program state.
- Made the embedded compiler part of every program image and added it to the
  high-value invariants.
- Established that a mutable cell is versioned semantic state while its
  current content is runtime state that does not contribute to `StateID`.
- Adopted Erlang-style hot code loading, in spirit, as the direction for
  runtime activation: live state, including mutable cell content, is carried
  across activation along explicit continuity mappings, optionally through a
  conversion function.
- Recorded runtime activation, embedded compiler footprint, and platforms
  that restrict runtime code generation as open design areas.

### Activation model

- Added `docs/activation_model.md`, separating decided, proposed, and open
  parts of runtime activation: program versus runtime state, atomic
  activation from a transformation result, capability-governed activation,
  Erlang-style transfer of mutable cell content along continuity, handling
  of code in flight and of references, and lifetime of superseded versions.
- Added runtime self-modification prior art to `priors.md`.
- Accepted the proposed activation rules: cardinality-based state transfer,
  rejection of live cells without declared continuity, pinning of
  untransferable references by default, validation before an atomic switch,
  and rollback as a new activation.
- Decided to retire superseded versions through the ownership model: a
  version owns its code and untransferred resources and is destroyed once
  nothing holds it. Holds are coarse, runtime-internal, per-version records,
  deliberately not a general borrowing system.
- Decided on a bound of two running versions per runtime (active and previous),
  with speculative candidates exercised in isolated runtimes rather than as
  additional running versions.
- Decided that a new activation is rejected by default while the previous
  version is still held; waiting or terminating the holders are explicit
  alternatives.

### Review follow-ups

- `State` derives `StateID` during construction; an identity can no longer
  be supplied by the caller, and direct construction performs the same
  validation as `State.create()`.
- `compose()` rejects inputs other than transformation definitions and
  composition results, as the composition API specifies.
- `rebind_reference()` documents that the original reference is neither
  validated nor consulted, and delegates to `State.reference()`.
- Removed the placeholder composition specification tests, superseded by
  the implemented composition tests.
- Updated the constraint model's implementation status.

### Executable activation model, stage 1

- Added `CellDeclaration`: a mutable cell's type and initializer are values
  in program state and contribute to `StateID`.
- Added `SemanticRecord`, a base for model records that define their own
  tagged canonical node.
- Added `Runtime`: the runtime root owns loaded versions, each `Version` owns
  its cell content, and cell reads and writes never change program state.
- Added runtime-internal holds on versions from simulated frames and kept
  references.

### Semantic constraints

- Specified three-valued composition as strong Kleene logic in the
  constraint model.
- Added semantic constraints with canonical identity: `IsKind`, `IntRange`,
  `Length`, `OneOf`, `AllOf`, `AnyOf`, `Not`, and `External`. Constraints can
  appear in program state.
- Kept the executable predicate wrapper as an evaluator that `External`
  constraints reference by name; a missing evaluator yields `Unknown`.
- Added a computation-step budget; exhausting it yields `Unknown`.
- Decided that a cell write whose constraint evaluates to `Unknown` is
  rejected, like activation; this applies once cells declare constraints.
- Made executable evaluators always receive canonical content, whether they
  are called directly or through `External`.
- Made `IsKind` accept every kind the model produces, including `cell` and
  `constraint`.
- Renamed the executable predicate wrapper `Constraint` to `Evaluator` and
  `SemanticConstraint` to `Constraint`, matching the specification's use of
  the term.
- Documented that the step budget does not bound evaluators and that an
  evaluator failure propagates rather than becoming `Unknown`.

### Cell constraints

- A `CellDeclaration` declares a constraint instead of a type name; the
  constraint is the cell's type.
- Program state stays pure data: declaring a cell does not evaluate its
  constraint. A runtime checks each cell's initial content when it loads a
  version, and checks every write, using its evaluation context.
- Only `Satisfied` content is accepted; `Violated` and `Unknown` are both
  rejected with `CellContentRejected`, and a rejected write leaves the cell
  unchanged.

### Executable activation

- Transformation definitions and results carry named conversions, keyed by
  destination cell (provisional). Executable `Converter`s are supplied at
  activation, like evaluators for External constraints.
- Added `Runtime.activate`: staged and atomic. Cell content crosses along
  declared continuity; one-to-one content transfers unchanged when it
  satisfies the destination cell's constraint, and otherwise needs a
  conversion (provisional rule). Splits and merges always need conversions.
  Every content reaching a cell is checked, and anything but `Satisfied`
  rejects the activation.
- A cell without declared continuity, or continuing as a non-cell, rejects
  the activation. A bare state has unknown continuity.
- Kept references transfer along unique continuations or stay pinned to the
  previous version; a strict policy rejects instead.
- Activation is rejected while the previous version is held. A superseded
  version is retired, destroying its cell content, when its last hold is
  released.

### Trial runs

- Recorded as decided: a cell continuing as a non-cell rejects activation; a
  cell fed only by non-cells starts from its initializer and a conversion
  for it is rejected; a declared one-to-one conversion is always used; a
  frame keeps executing in the version it started in.
- Added `Runtime.trial`: a candidate runs in an isolated runtime with its own
  root. Cell content is staged exactly as activation would stage it, with
  the same converters and checks, so a trial is rejected whenever the
  activation would be. The main runtime is unchanged and its two-version
  bound does not apply; holds are not copied.

### Relation model

- Added `docs/relation_model.md` proposing the first concrete graph
  structure: relations are entities whose values are relation records with
  a kind, named roles, and an optional payload. Endpoints must be present in
  the same state.
- Decided that raw `EntityID`s in ordinary values are untracked data; that
  relations follow declared continuity across transformations and are never
  removed implicitly; and that constraint relations are evaluated over a
  role map in the runtime, starting with `Role` and `External`.

### Relations, stage 1

- Recorded the remaining relation model proposals as decided, and clarified
  that every mapped endpoint follows its mapping, even when its entity is
  still present, so relations stay correct across swaps and shifts.
- Added `Relation` records with endpoint integrity in state construction:
  a relation with an absent endpoint cannot exist, and `destroy` fails when a
  relation outside the destroyed subtree points into it.
- Applying a transformation rewrites mapped endpoints of unchanged
  relations, and rejects endpoints that disappear or split unless the
  relation is changed or removed explicitly. Following an endpoint does not
  declare the relation's own continuity.
- Added `relation_index`, a derived index from entity to relation and role.

### Constraint relations

- Added `Role(name, constraint)`, projecting into the role map that is the
  subject of a constraint relation.
- A relation whose payload is a constraint is a constraint relation; its kind
  keeps no built-in meaning.
- A runtime evaluates constraint relations when a version loads, when a
  write changes one of their endpoint cells, and against the staged content
  of activation and trial runs. Anything but `Satisfied` rejects, and the
  runtime stays unchanged.

### Vision conflict fixes

- A definition that changes an entity and also removes it through its
  mappings is contradictory and is rejected when created. The earlier rule,
  that the change was silently dropped, is reversed.
- Ownership edges follow declared continuity when a transformation does not
  supply destination ownership: renamed, merged, swapped, or shifted owners
  and children keep their place in the forest. No remaining entity changes
  owner implicitly: an owner disappearing or splitting while its child
  remains, or a child splitting, is rejected. This reverses the rule that
  continuity mappings never modify ownership, which silently orphaned the
  children of a renamed owner.
- Transformation results list every relation whose endpoints followed
  continuity (`RelationRewrite`), checked against the source and destination
  states.
- Stated that the semantic graph generalizes a hypergraph: there are no
  nodes and edges, only entities, and a relation is itself an entity.
- Deferred until the first program implementations need them: how ownership
  becomes part of the graph, whether deletion and disappearance are one
  operation, the root of the ownership forest, and how creation places an
  entity under its owner.

### First program

- Added `shear/lang.py`: a tiny expression language interpreted directly
  over semantic state (docs/first_program.md), as a layer on top of the core
  model rather than part of it. `Function(params, body)` is a semantic
  record whose body is a plain tuple expression tree; functions name the
  functions and cells they use through link names resolved via their own
  `links` relation, never through raw `EntityID`s, so renaming a linked
  function or cell follows declared continuity instead of changing the
  function's body.
- `run(runtime, entry, *args)` evaluates a function under a `Runtime`: every
  call, including the entry, holds a frame for its duration and releases it
  on return or failure, `read`/`write` go through the runtime so cell and
  relation constraints apply and their errors (`CellContentRejected`, and
  so on) propagate unchanged, and running itself never changes program state
  or `StateID`. `LanguageError` covers the language's own mistakes: unknown
  operations and link names, wrong argument counts, calling a non-function,
  reading or writing a non-cell, and operands of the wrong kind (`bool` is
  never `int`).
- Self-modification stays entirely host-driven, as scoped: the host produces
  a new program state with an ordinary transformation and activates it: the
  acceptance tests cover a behaviour change, a rename that keeps callers
  working through their links relation, and a rejected activation that
  leaves the running program alone.
- Ownership turned out to be unnecessary for this program, exactly as
  section 2 anticipated: none of ownership_model.md §13's deferred questions
  needed an answer (first_program.md section 8).

### Metaprogramming

- Implemented `quote` and `unquote` for constructing expression trees with
  evaluated holes.
- Implemented `function`, which builds `Function` values at run time; they
  pass through ordinary values and cells.
- Implemented `activate` as capability-gated self-modification through the
  existing transformation and atomic runtime activation machinery.
- Kept the semantic core unchanged: self-modification declares identity
  continuity for every existing entity and changes only the selected
  function values.
- Provisionally, the language uses version coexistence: the frame running
  an activation continues in its starting version, while subsequent linked
  calls enter the active version. A second activation in the same run is
  rejected by the two-version bound.
- Added unit coverage for all new operations, malformed operands, activation
  check ordering, atomicity, canonical function values, cell-content
  preservation, and a seeded quotation property.

### Trials in the language

- Implemented `trial`, which exercises a candidate against a call in an
  isolated runtime (`Runtime.trial`) before a program decides whether to
  `activate` it; the real runtime's state, cells and holds are never
  touched.
- Shared the link/value pair checks and the identity-mapped transformation
  between `activate` and `trial` in one helper, and moved the active-state
  read after operand evaluation for both, so a pair value that itself
  activates is trialled or activated against the active state after
  evaluation, not a stale one.
- Code running under trial gets no activation capability, so it cannot
  `activate` or `trial` itself; a rejected candidate or a failure in the
  call propagates unchanged and leaves the real program alone.
- Trials are not limited by the two-version bound: a run may trial any
  number of candidates, before or after its one activation.
- Added unit coverage for `trial`'s `LanguageError` cases, the order of
  checks before the capability, a zero-pair trial run in isolation, and a
  trial whose own pair value activates, confirming the transformation
  starts from the active state after evaluation.

### Roadmap

- Added `docs/roadmap.md`: the order of work after the code-as-graph spike,
  as tasks, and the semi-automatic workflow (plan, writer agent, reviewer
  agent, check, merge) that carries them out.
- Decided D1: graph form is canonical; tuple bodies with links become an
  input format. The spike's hybrid recommendation rested on a `StateID`
  cost that task 2 removes.
- Tasks: a canary corpus of small programs, a `StateID` derived from cached
  `VersionID`s, and creation that places entities under an owner; then
  adopting graph form, node-level self-modification, a second corpus tier,
  incremental compilation, a compiler pass that keeps continuity, and
  self-hosting.

### Cheap StateID

- Changed `StateID` derivation to hash each entity's `VersionID` together
  with the ownership relation, instead of re-serializing every entity's
  content on every state construction (docs/state_model.md section 4).
- Cached `VersionID` on `Value` itself, derived once on first use and kept
  with the value; since a fresh `Value` never starts with a cached
  identity, an entity a transformation carries forward unchanged reuses
  its cached `VersionID` for free, while a changed entity gets a fresh
  one from its new content.
- The cost of deriving a new state's identity no longer depends on the
  size of content a transformation leaves unchanged, only on the number
  of entities.

### Canary corpus

- Added `shear/examples/`, implementing the canary corpus (docs/corpus.md):
  `Raises`, `Step`, `Example`, `Wanted`, `ExampleFailed`, and `play`, plus
  thirteen tier-1 programs across recursion, control, side effects, and
  self-modification, one module per tag.
- `gcd` uses subtraction-based Euclid and the Collatz example builds its own
  recursive even/odd test and halving, since the language has only `add`,
  `sub` and `mul` and no modulo or division operator.
- Recorded four wanted programs the language cannot express yet: insertion
  sort and map/fold need runtime tuple decomposition and, for map/fold, a
  way to call a function value directly rather than through a static link
  name; local variables need a `let`/local-binding form; and a loop
  expressed as recursion hits the reference interpreter's Python recursion
  limit long before any conceptual program-level limit (measured: the
  `sum_to_n` example succeeds up to `n = 196` and raises `RecursionError`
  at `n = 197`, under the default limit of 1000).

### Placements and ended subtrees

- `TransformationDefinition.create` and `transform_with_mapping` take
  `placements`, `created entity -> owner`, stored canonically like
  `conversions` (ownership_model.md section 10). A placed entity must not
  be a mapping destination (rejected at `create`); `apply` rejects one that
  exists in the source state, is absent from the destination, or whose
  owner is absent from the destination, all with `OwnershipError`.
  Placements and explicit `ownership=` are mutually exclusive
  (`ValueError`); placed edges are appended after the owner's existing
  children, and a placement cycle is caught by the usual forest check.
- Mapping an owner to `()` now ends its owned subtree (ownership_model.md
  section 7): every entity in it, computed from the source ownership, that
  the definition does not name as a mapping source or destination
  disappears too, recursively, stopping at a named entity. `apply` records
  each cascaded entity in the result as a mapping to nothing, drops its
  ownership edge, and rejects a `changes` entry for it with `ValueError`.
  The cascade runs whether or not explicit ownership is supplied.
- Updated the property-test oracles in `tests/test_properties.py`
  (`followed_ownership`, `test_apply_follows_the_presence_and_validity_rules`,
  `apply_stating_ownership`) to compute the cascaded set independently from
  source ownership and the definition's mappings, since they encoded the
  older rule that an owner's disappearance left unnamed children in place.
- Renamed `tests/test_transform_mapping.py`'s
  `test_owner_disappearing_while_children_remain_is_rejected` to
  `test_named_children_of_a_disappearing_owner_need_explicit_ownership` and
  named its previously-unnamed `child`/`sibling` in the mapping: unnamed
  children now disappear with their owner instead of being rejected, so the
  case that rule now checks is a named, kept child changing owner.

### Graph form

- `shear/lang.py` stores and runs code as graph form (roadmap.md D1, task
  4; docs/graph_form.md). A function keeps its `EntityID` and holds a
  `definition` relation: its body root (`body`), its link table (one
  `link:<name>` role per link) and `{"params", "generation"}`. Each
  expression node is a relation owned directly by its function, named
  `<function>/<generation>.<index>` in preorder, never reusing an existing
  name. Calls, reads and writes name targets by role; malformed code becomes
  an `invalid` node that raises the same `LanguageError` when run.
- `load` converts the input format (links relations disappear),
  `function_at` collapses a function back, and `define` replaces whole
  bodies with placements and old nodes mapped to `()`. `activate` and
  `trial` build their transformation with `define`. `play` loads corpus
  programs, which stay in the input format.
- Differential check before removing the tuple-body interpreter: the corpus
  (41 steps) and 4000 seeded random programs (16,000 steps, about 3,100
  succeeding) gave the same results, exception types and messages, cells
  and collapsed functions on both; main's acceptance suites passed on the
  old interpreter and the edited ones on graph form. Deviations: records
  inside a `quote` template are copied as atoms (the old interpreter walked
  their canonical encoding), and `sum_to_n` recurses one call deeper
  (`docs/corpus.md`, `missing.py`).
- Core: a relation may have no roles (relation_model.md §2), for leaf
  nodes. `tests/test_relations.py`'s `test_invalid_records_are_rejected`
  loses its `("r", {})` case, which encoded the old rule, and gains a
  non-mapping case.
- Core, **Provisional**: a constraint relation endpoint that owns entities
  contributes `{"value": ..., "owned": {child: ...}}`, and a cell write
  re-evaluates relations over the cell's owners (relation_model.md §7). A
  function's value no longer holds its code, and without this the program
  guards in `test_program_constraints_guard_self_modification` and
  `test_program_constraints_reject_a_candidate` stop rejecting anything.
  New coverage in `tests/test_constraint_relations.py`'s
  `OwnedSubtreeTests` (additions only; no existing assertion changed).
- Core, performance: `check_relation_endpoints` looks endpoints up instead
  of hashing every entity once per relation (it was quadratic), and
  `relation_of` keeps the decoded record with the value. COMPILE(12)
  install: 2.26 ms on main, 4.25 ms on graph form before these two, 2.55
  ms after; corpus 28.4 ms on main, 25.0 ms here; `power(2)` after it 108
  vs 31 µs per call.
- Edited existing tests, program construction and representation only:
  `test_first_program.py` (`program`, `test_language_errors` load;
  `test_program_changes_behaviour_by_activation` uses `define`;
  `test_renamed_function_keeps_callers_working` copies `double`'s
  definition and checks `quad`'s call nodes instead of its links relation),
  `test_metaprogramming.py` (`program` loads, `installed` uses
  `function_at`), `test_language_trials.py` (`program` loads),
  `test_lang.py` (`make_state` loads; `test_activate_changes_code_atomically`
  and `test_canonical_function_argument_can_activate` use `function_at`).
  No test was renamed; `test_graph_form.py` and `test_corpus.py` are
  unchanged.

### Test module entry points

- Added `if __name__ == "__main__": unittest.main()` to the 12 test modules
  that lacked it, so every module runs alone with `python3 -m tests.test_x`;
  CLAUDE.md now asks for it in new test modules.

### Node edits

- `shear/lang.py` implements node-level edits (roadmap.md task 5;
  docs/graph_form.md §9). `("label", name, e)` marks `e`'s node with a
  unique, transparent name, kept in a function's definition (a `label:`
  role per name, alongside its `link:` roles) and restored by
  `function_at`. `define` also takes `(function, label)` keys, with an
  expression value: the labelled node keeps its `EntityID` and takes the
  new content, the nodes below it disappear, and any nodes the
  replacement needs are placed under the function. In `activate` and
  `trial`, a pair's target may be `(link, label)`, with an expression
  (code as data) instead of a function value; capability, checks, code in
  flight and atomicity are unchanged.

### Data, let, references and tail calls

- `shear/lang.py` implements docs/language_data.md (roadmap.md task 6):
  `tuple`, `len`, `item`, `slice` and `concat` (int indices, no negative
  indexing and no clamping; anything out of bounds is a `LanguageError`);
  `("let", name, e, body)`, which `("arg", name)` reads like a parameter, a
  name already in scope being rejected when the `let` runs; `("ref", link)`,
  an `EntityID` value, and `("apply", f, ...)`, which calls it as `call`
  does. Each is a graph-form node kind (docs/graph_form.md section 3) and
  `function_at` round-trips it.
- Tail calls: `_eval` knows tail position, where a `call` or `apply`
  returns a `_TailCall` to a loop in `_call`. The loop enters the callee's
  frame and then releases the caller's, so a chain of tail calls keeps one
  frame and one interpreter level, and no hold survives a call that raises.
  Calls not in tail position are unchanged (about 5 Python frames each).
- Corpus tier 2: `TAGS` gains `data` and `higher order`; new examples
  `insertion_sort`, `let_bindings`, `map`, `fold`, `deep_loop` and the
  `sort_swap` canary (higher order and self-modification: `order` is
  activated between two sorts while the data stays in a cell). The four
  closed entries left `MISSING`; two gaps found while writing them were
  added: `map_long_tuple` (non-tail recursion is still bounded by the Python
  stack, `map` fails from about 200 elements) and `make_adder` (no function
  values that capture names).
- New `tests/test_data_graph_form.py` (roles, round trip, holds after a
  raising tail call, `apply` of an absent entity) and
  `tests/test_data_regressions.py` (a `slice` stop below the length, wrong
  argument counts that an unbound parameter would hide, `let` scope, tail
  calls in the then-branch of an `if` and before the last item of a `seq`;
  each fails on a planted bug the acceptance suite let through).
  `tests/test_data_ops.py` and `tests/test_corpus.py` are unchanged; no
  existing test was edited.
- Provisional: a reference is the function's `EntityID`; held in cell
  content it does not follow a rename (docs/language_data.md section 3).

### Roadmap update

- Marked tasks 1 to 6 done. Decided D2: task 7 compiles graph form to a
  bytecode run by a VM with an explicit stack, instead of Python closures,
  so the self-hosting milestone can emit it and deep recursion stops
  depending on Python's stack. Swapped tasks 8 and 9, so self-hosting comes
  first, and gave it a prerequisite: an operation that reads code as data.
  Recorded the pending decision on owned-subtree constraint subjects, and
  added the new corpus gaps and the syntax notes to Later.


### Bytecode and the VM

- `shear/bytecode.py` replaces the tree interpreter (roadmap.md task 7,
  D2; docs/bytecode.md). Each graph-form node lowers to a chunk, a tuple of
  plain-tuple instructions (`("ARG", "x")`, `("MUL",)`, `("CALL", f, 2)`)
  that names the nodes below it by `EntityID`, so it depends on its node's
  value alone. It is kept with the node's `Value`, like its `VersionID`,
  and lowered the first time the node runs. `lang.run` calls the machine;
  `_eval`, `_call` and their helpers are gone from `lang.py`, which keeps
  the graph form (`load`, `define`, `function_at`). One interpreter
  remains.
- The machine keeps an operand stack and a control stack of cursors, so a
  call does not use the host stack: recursion that is not a tail call is
  bounded by `CALL_DEPTH_LIMIT`, not by the recursion limit. Tail position is a flag of
  the cursor, and a call there reuses its activation (frame entered, then
  the caller's released), so a chain of tail calls keeps one hold. Frames
  are still entered and released per call, code in flight still runs the
  state its frame was entered in, and a run that raises releases every
  frame.
- Differential check before removing the tree interpreter: 4000 seeded
  random programs (19,764 steps, 35% succeeding; activations, node edits and
  trials among them) gave the same results, exception types and messages,
  cells, collapsed functions, versions and holds on `main` and here. One
  program differed, where the old interpreter reached its Python recursion
  limit; with the limit raised it agreed. The harness is not kept.
- Speed on the same machine, old interpreter to VM: `fact(15)` 326 to 183
  µs, a tail loop of 3000 calls 54.5 to 41.5 ms, `map` over 100 elements
  5.6 to 3.5 ms, the whole corpus 847 to 615 ms.
- Corpus: `map_long_tuple` leaves `MISSING` (docs/corpus.md section 4) and
  becomes a tier 2 example, with `deep_recursion`; each fails on the old
  interpreter (`RecursionError`). `make_adder` remains. `tests/test_corpus.py`
  is unchanged.
- Per-node caching against re-pointing dependents per function (bytecode.md
  section 7): a leaf edit lowers 1 node where a function-level artifact
  lowers the whole function (41, 401), a replaced function lowers its new
  nodes and no other function's, a rename lowers the call nodes that name
  it. It is simpler, since a chunk is valid as long as its value exists and
  nothing is invalidated. Lowering costs about 0.8 µs a node, so the time
  saved is small next to the activation; per-node identity pays for itself,
  modestly.
- **Provisional:** the instruction set and the chunk per node (bytecode.md
  sections 2 and 3). An `unquote` node evaluates its operand; only a quote
  reaches it. `_definition_of` keeps the definition with the function's
  value, since every call read it.
- New `tests/test_bytecode.py`: exact chunks, the order of checks and
  effects (a write planted beside each check), which nodes are lowered
  again after a leaf edit, a bigger edit, a whole-body swap and a rename,
  recursion 5000 calls deep under a recursion limit far too low for the
  old interpreter, holds during a tail chain and a waiting chain (through
  a cell evaluator), error names, code in flight through three ways a node
  is reached, and a seeded property test that warm chunks, cold chunks and
  an independent evaluator agree through random node edits. Eighteen
  planted bugs (a check moved, a cache keyed by entity, no cache, a
  frame reading the active state, a tail call that nests, frames not
  released, the wrong function in an error, and others) each fail at
  least one test. No existing test was edited.
- **Provisional**, added after review: `CALL_DEPTH_LIMIT`, 100,000 calls
  waiting on each other in one run (tail calls do not count), raises
  `CallDepthExceeded`, a new `LanguageError`. Without it a runaway
  recursion, which raised `RecursionError` at once, used all the memory
  there was (31 s to a `MemoryError` under 1.5 GB, an OOM kill without a
  limit, and holds left unreleased). 100,000 calls take about 90 MB and 1.5 s.
  Also from review: an empty `seq` node lowers to `None` as it evaluated;
  four docs whose status line still said `lang.py` runs the code name
  `bytecode.py`; and the test list above gained the limit's boundary, tail
  calls at the limit, a tail call in a `let` body and an invalid node's
  function name. Two deviations for hand-built nodes remain, in
  bytecode.md section 2.
- Known limit, not the machine's: `canonical_serialize` still recurses on
  the host stack, so a function body nested about 244 levels or a value
  nested as deep fails to load or to write (bytecode.md section 8).

### Decide owned-subtree constraint subjects

- Decided what task 4 left Provisional: a constraint relation sees an owner
  endpoint as `{"value": ..., "owned": {...}}` and any other endpoint as its
  plain content (relation_model.md section 7, graph_form.md section 7). It
  is kept because a constraint over a function's code has to keep holding
  while nodes are edited or swapped, and naming each node would not.
  Recorded the cost: the shape depends on whether the endpoint owns
  anything, which has not mattered since only functions own structure. An
  opt-in for the subtree was considered and not taken. Removed the pending
  decision from the roadmap. Docs only; `OwnedSubtreeTests` already pin the
  behaviour.

### Mutation tests

- Added `tests/mutation.py` and `tests/test_mutation.py`: seeded single-site
  bugs (a comparison flipped, `and` turned into `or`, an `if` negated, a
  constant moved by one, a returned value dropped) planted in a copy of
  `bytecode.py`, `lang.py` and `runtime.py`, with the whole suite run on each.
  A mutant the suite does not fail is a survivor. The machinery is tested in
  the normal run on a tiny package (planted change killed, a change with no
  effect surviving, a hang counted as killed, the sample repeating); running
  it on the model takes about a minute and only happens with
  `SHEAR_MUTATE` set, so `unittest discover` and CI are unchanged. It
  replaces the differential harness of #26, which could not outlive the
  tree interpreter.
- It found two gaps, now tested: nothing checked that a `GOTO`, `BRANCH` or
  `LETBIND` child comes from the chunk cache (a second run of a program
  using `if`, `seq` and `let` lowers nothing), and an edit whose
  replacement repeats the label of the node it replaces had no test. Both
  tests fail with the bug planted. Survivors that change nothing are listed
  with their reason; one is an open gap (equality of `Function` by content
  against by fields).

### Self-hosting: `code` and a compiler in SHEAR

- Added `("code", link)`, which returns `(params, body)` of a function in
  input form, read from the active version (self_hosting.md section 1). In
  graph form it is a node with a `target` role like `ref`; it lowers to
  `CODE`. Reading needs no capability.
- Wrote the lowering pass of bytecode.md in SHEAR
  (`shear/examples/self_hosting.py`): `lower(e)` gives the chunk of an
  expression with each child's chunk in place of its reference and link names
  in place of entities. It covers every operation but `quote`, `unquote`,
  `function`, `activate` and `trial`, and is written in what it covers.
  Tests compare it with the host's chunks on a curated list, 60 seeded
  random expressions, each function of the compiler, and `self_lower`, which
  reads and compiles its own `lower`.
- Added the corpus examples `compiler` and `instrument`: a program reads its
  own function, swaps in a version that counts its calls and compiles what
  it installed. Provisional, at the owner's choice of scope: the compiler's
  output is checked against the host's and not run; a bytecode interpreter
  in SHEAR is roadmap task 10, "probably".
- Extended the mutation targets to `self_hosting.py` (two listed survivors)
  and pinned the message of an unknown `code` link, which a mutant found
  loose. No existing test was edited.

### Constant folding with declared continuity

- Added `shear/fold.py`: `fold_constants(state)` returns a
  `TransformResult` that folds constant `add`, `sub`, `mul`, `lt`, `eq` and
  `if` on a constant bool, in every function of a graph-form state. A
  constant subtree becomes one literal at its root's `EntityID`, with every
  node below it merged into the root; an `if` merges itself and its
  condition into the branch it takes, and the other branch disappears.
  `sources_of(result, node)` reads the mapping back. Anything that could
  raise is left alone, so optimised code raises what the original raised,
  and a fold that would drop a labelled node is not done (constant_folding.md).
- Findings from the tests: folding to a literal leaves the parent untouched
  (the root keeps its `EntityID`), a swap lowers one node, and the folded
  state equals the state `load` gives for the folded code. Chained `if`s
  needed the mapping to point at the node that finally takes the place, not
  at one that disappears.
- Added `fold.py` to the mutation targets (two listed survivors).

### A bytecode interpreter in SHEAR

- Added `("applyv", f, args)`, which calls a function reference with the
  items of a tuple, and `("linksof", link)`, which returns a function's link
  table as `(name, entity)` pairs. Both are nodes in graph form and lower to
  `APPLYV` and `LINKS` (vm_in_shear.md section 1). The compiler in SHEAR
  covers them.
- Wrote an interpreter for the chunks `lower` emits in SHEAR
  (`shear/examples/vm.py`): `vm(chunk, params, args, links)`, an operand
  stack and an environment as tuples, tail calls kept tail. It runs every
  operation that does not touch a cell or code as data; `READ`, `WRITE`,
  `CODE`, `LINKS` and `RAISE` raise, `REFCHECK` does nothing, and its errors
  are made by doing the operation (Provisional, section 3 of the doc).
- `swap_all()` replaces the compiler's functions, in one activation, by
  functions that hand their own chunk to the interpreter, and the compiler
  then gives the same results running on it, including for its own source: a
  bootstrap fixpoint. About 90 times slower than the machine. Corpus example
  `bootstrap`.
- Found by mutation testing: a call is always the last instruction before
  `END`, so the interpreter never pushes its result. Sped `eq` up for
  primitives in the machine, with a test that keeps kinds apart (`1` is not
  `True`). `vm.py` is a mutation target (two listed survivors, and the fast
  path of `eq`). No existing test was edited.

### Checkpoint

- README gained a status section: what the reference model demonstrates
  (the graph is the program, programs modify themselves, programs carry
  their compiler), how the vision changed on contact with code, which
  decisions are still provisional, and what is not touched yet. Sections 24
  and 25 now name the language layer, the canary corpus and the mutation
  tests. Docs were checked for stale statuses and references; none needed
  changes.

### Text syntax, version 0

- Added `shear/syntax.py`: `parse(text, base=None)` reads program text
  (cells, functions, blocks with `let` and `if`, expressions, `quote`,
  `unquote`, `literal`, `fn`, `activate`, `trial`, `label`, `raw`) into the
  input format, with a links relation made from the global names each body
  uses; `render` and `render_program` print graph form back as text, with the
  current target names, and `raw(...)` for what the syntax cannot write.
  Import-only: editing text and parsing it again creates new nodes
  (docs/syntax.md).
- The corpus round-trips by behaviour and by text. Only `instrument` prints
  `raw`, for a cell write inside a quote template.
- Decided on contact with the corpus (syntax.md sections 1, 2, 4 and 8): a
  `let` value may be a cell write; an `IntRange` bound may be left out; the
  names in code installed by `activate` or `trial` into a function are also
  links of that function (the links of a function declared in text come
  only from the text, so a function that a self-modifying one rewrites
  would otherwise lack the links its new code needs); a reserved word in
  backquotes is an ordinary name.
- `render_program` prints cells too, since a printed function is not a
  program without the cells it names. No existing module or test changed.

### Continuity corpus

- Added `shear/continuity.py`: 21 cases of expected continuity (groups
  declared, inferred, competing, moved), each a program in text syntax, an
  operation and an `Expect` over designators (`fn:`, `cell:`,
  `node:NAME@PATH`, `after:NAME@PATH`, a path being the input-form position
  of a node). `check` runs a case and names each mismatch
  (docs/continuity_corpus.md). `Case` gained `writes`, cell content written
  before the activation, so that a transfer differs from a reset.
- 11 cases hold and pin the current rules: declared mappings, cell merge,
  split and upgrade, folding, the label edit. 10 are gaps, the input of
  task 13: a whole-body `define` keeps no node that a tree match would keep
  (`insert`, `remove`, `wrap`, `unwrap`, `swap`, `shared_subtree`,
  `redefine_same`), nothing re-bases a result (`rebase_disjoint`), and no
  operation moves a node between functions (`extract_function`,
  `inline_function`).
- Found on contact: `define` of a body equal to the old one still renews
  every node; `conflicting_edits` holds only because any second result from
  the same source is rejected as stale, which is also why `rebase_disjoint`
  fails; a program loaded again reuses the ids `f/0.n` for other nodes.
  No prediction was wrong. No existing module or test changed.

### Continuity inference

- Added `shear/matching.py`: `match` and `shapes`, the rules of
  docs/continuity_inference.md §2. From the largest size down, a new
  subtree whose shape is unique among the unmatched old and new subtrees
  keeps the old identity whole; then each entry's new root keeps the node
  at its position when the kind is the same. Nothing else is matched.
- `define` infers by default (owner decision: identity follows the
  expression), including the transformations `activate` and `trial`
  build. All entries of one `define` form one pool, so a node can move
  between functions, with its owner change stated in explicit destination
  ownership. `define` also creates a function (a `Function` for an absent
  entity), removes one (None) and replaces a link table (a links relation
  as an entry), so `extract_function` and `inline_function` are one
  `define`. An edit that changes nothing gives the source state.
- Added `transforms.rebase`, `touched` and `TransformationConflict`: two
  results of one state combine when their touched sets are disjoint;
  colliding created node names move to the function's next free
  generation. `Runtime.activate` and `trial` rebase a result from an
  earlier active state over every result activated since;
  `ActivationConflict` is both `ActivationRejected` and
  `TransformationConflict`. A result from a state never active is stale,
  as before.
- All 21 continuity corpus cases hold; the operations of the two moved
  cases changed, not their sources or expectations.
- Decided on contact: a label edit that changes the node's kind now gives
  the position a new node, and the node that named it is changed (graph
  form §9 changed); a whole-function edit advances the generation only
  when it creates a node, and a label edit never does, so it can reuse
  the name of a node an earlier label edit removed (Open); no compiled chunk depends on the owning function,
  so a moved node keeps its `VersionID`; the runtime remembers every
  activated result (unbounded, Open); a combined state's constraints are
  left to activation, not reported as a conflict.
- Existing tests changed, each renamed to what it now checks:
  `test_define_replaces_one_body_and_nothing_else` →
  `test_define_edits_one_body_keeping_what_is_unchanged_and_nothing_else`
  (the unchanged `read` and the root are kept);
  `test_replacing_with_a_larger_expression_and_back` →
  `..._renews_the_position` (a kind change gives a new node);
  `test_define_rejects_what_is_not_a_function` →
  `..._and_creates_an_absent_one` (define may create a function);
  `test_repeated_defines_never_reuse_a_node_entity` →
  `test_repeated_defines_never_create_a_node_under_a_used_name` (kept
  nodes keep their names; created ones still never reuse one);
  `test_load_and_define_round_trip_any_body` →
  `..._keeping_only_what_matches` (it failed on 55 of 300 seeds, each a
  unique unchanged subtree or a same-kind root correctly kept, not a bug).
  The probes of three `CheckTests` in `test_continuity_units.py` now use a
  whole-body edit that keeps no node; `check` did not change.
- Added `tests/test_matching.py` (rules one by one, order independence and
  one-rule-per-kept-node as seeded properties, moves, touched sets,
  renaming, conflicts). `matching.py` and `transforms.py` joined the
  mutation targets.
- Found by review and mutation (seed 13 on the four changed modules):
  tests that rebase skips a name the other result removed, that the
  runtime rebases from the last time the source was active, that three
  disjoint edits of one state activate in turn, that a rebased result
  keeps a cell the other one created, and that a label's matching stays
  inside it. Three equivalent mutants are listed. No model code changed.

### Graph ledger

Added `docs/graph_ledger.md`, an evidence ledger for where graph form earns
its keep relative to an ordinary compiler representation. It covers stable
node identity, hot swap, incremental compilation, fold provenance,
continuity inference, moves, rebasing, relation/ownership updates and
constraints over code, with explicit Strong / Even / Weak verdicts.

Added `shear/examples/ledger.py`, which measures the existing model rather
than estimating results: incremental bytecode lowering counts, continuity
corpus identity claims and constant-fold provenance. Added
`tests/test_ledger.py` to run the measurement script and require every quoted
ledger measurement to match live model output.

### Reconciler

- Added `docs/name_resolution.md`: lexical names resolve through active
  `let` bindings, parameters and then the program-global namespace; version
  0 has one implicit root module and deliberately adds no module syntax.
- Added `shear/reconcile.py`: complete edited source is parsed and compared
  with the authoritative graph, and changed functions are applied through
  `lang.define` so task 13's continuity inference preserves unambiguous
  unchanged code nodes.
- Unchanged functions are left untouched; functions may be added or removed,
  while a bare top-level rename is deliberately remove plus create because
  source spelling alone supplies no declaration-continuity evidence.
- Function link tables are reconciled with their bodies, including removing
  the last link. Cell declaration edits are rejected until cell migration
  semantics are specified.
- Added acceptance coverage for no-op edits, descendant continuity,
  insertion, function creation/removal and rename, changed and removed
  references, untouched-function identity, and rejected cell declaration
  edits.

### Documentation coherence

- Started task 16, a documentation-coherence sweep with no intended semantic
  model changes.
- Normalized standalone `Decided`, `Provisional`, and `Open` markers across
  the specification documents.
- Added `tests/test_docs.py` to detect stale roadmap PR placeholders, broken
  internal Markdown links, invalid numbered section references, missing
  top-level headings, and noncanonical status markers.
- Documentation checks accumulate independent errors so one CI run reports
  the full set of mechanical problems instead of stopping at the first one.
- Applied the same accumulated-diagnostic pattern where useful to graph-ledger
  documentation measurements, continuity designators, and continuity-corpus
  shape checks.
- Extended the semantic-model workflow to run for changes anywhere under
  `docs/` or to `README.md`, so documentation coherence is enforced on
  documentation-only changes.
- Recorded a later cleanup to split CI into independent coherence, semantic
  unit, regression/corpus, property/stress, and expensive mutation jobs.

### Lexical closures

- Added executable lexical closures (roadmap task 17; docs/closures.md) as a
  runtime value distinct from `Function`, which remains code as data for
  construction and activation.
- Added `("closure", params, captures, body)` with explicit by-value lexical
  captures. Closure bodies remain ordinary graph code; graph form stores only
  the body as a code child and keeps parameter and capture-name tuples as node
  data.
- `apply` and `applyv` now accept either installed-function references or
  closures. Closure calls use ordinary arity, active-version and tail-call
  rules, require no activation capability, and do not fall back to the
  caller's lexical scope.
- Existing closures retain their captured values while their semantic
  owner/body identities resolve through the active program version when
  continuity preserves them.
- Added `CLOSURE` bytecode and host-machine support, including tail closure
  calls and the same early callable check used by indirect function calls.
- Extended the compiler written in SHEAR to emit closure bytecode and added
  an independent structural comparison with host lowering.
- Extended the bytecode VM written in SHEAR with tagged callable values:
  `("ref", entity)` and
  `("closure", body, params, captures, links)`. Its `REFCHECK` now validates
  callables before later operands run.
- Added explicit source syntax
  `closure(params) captures(names): expression`; capture inference remains
  deferred source sugar rather than part of the semantic operation.
- Added corpus examples `make_adder` and `compose`. `MISSING` is now empty.
- Added closure acceptance coverage for capture by value, returned closures,
  caller-scope isolation, passing/storing/comparing/capturing closures,
  continuity across activation, error ordering, graph-form round trips,
  tail-call depth, self-hosted lowering and execution on the SHEAR VM.
- Added `docs/verification_hardening.md` for roadmap task 18 and recorded
  language-architecture hardening as task 19.
  
## 2026-09-30

### Verification hardening

- Completed roadmap task 18 without intentional production-semantic changes.
  Verification work is separated from task 19's language-architecture changes.
- Split the ordinary deterministic suite into eight semantic CI lanes:
  `core-model`, `language-runtime`, `transform-continuity`,
  `syntax-reconcile`, `compiler-self-hosting`, `vm-bootstrap`,
  `cross-boundary`, and `mutation`. `tests/lanes.py` requires every ordinary
  `test_*.py` module to belong to exactly one lane.
- Added shared deterministic generation infrastructure with `SHEAR_SEED`
  replay, `SHEAR_CASES` budget control, and deterministic sequence
  reduction.
- Added generated closure-heavy differential tests across host execution and
  the embedded compiler/SHEAR VM path; malformed-language rejection
  generation; stateful runtime sequences with independently tracked semantic
  effects and invariants after every operation; bounded-exhaustive continuity
  composition; and metamorphic tests across both low-level transformations and
  language-level render/reconcile, `function_at`/`define`, and independent
  rebased edits.
- Expanded mutation accounting from 8 to 23 implementation targets. Every
  top-level semantic module and example module is now either a mutation target
  or has an explicit omission reason.
- Survivor site keys use `(target, kind, stripped source line, occurrence among
  matching sites)`. The key identifies a mutation site only within one reviewed
  source version.
- Added conservative source-version pinning for reviewed survivors. Every
  target containing a classified survivor is pinned to the Git blob ID of the
  exact source bytes under which that classification was reviewed. Any edit to
  that target invalidates all of its survivor classifications until they are
  explicitly re-reviewed and repinned.
- Migrated historical survivor knowledge only where the current exact site and
  justification were defensible. Survivor classifications are limited to
  `equivalent` and `unspecified`; a semantic test gap cannot be whitelisted.
  The historical `Function` equality entry was deliberately not migrated
  because its original record described an open test gap rather than an
  equivalent mutant.
- Updated `CLAUDE.md` with semantic-lane requirements, generated-test replay
  controls, mutation campaign controls, and survivor-classification policy.
  `CLAUDE.md` and `CHANGES.md` were also added to the workflow path filters so
  documentation/process-only changes trigger verification.
- Moved one-off run measurements out of `docs/verification_hardening.md`.
  That document records stable verification architecture and policy; concrete
  execution evidence is kept here and in the PR record.

Measured Task 18 evidence that remains valid:

- Pre-Task-18 serial baseline, run `36672073336`: 831 tests, 21.464 s Python
  test time, 36 s workflow wall time.
- Representative split run `36679502020`: 25 s workflow wall time without
  significant hosted-runner queueing.
- Run `36682239622`: `compiler-self-hosting` took 17.479 s and
  `vm-bootstrap` 12.623 s, putting the deterministic critical path below the
  old 21.464 s serial test time despite the stronger suite.
- Generated-case run `36683989602` exercised a 200-case budget successfully.
- Generated stress run `36874845445` exercised `SHEAR_CASES=2000`
  successfully across the split ordinary CI lanes.

Historical mutation executions that are not valid mutation-kill evidence:

- Run `36690295906` sampled one mutant from each of the then-22 targets.
  This run is invalid as mutation-kill evidence because the mutation repository
  copy omitted `docs/`, causing the complete child suite to fail independently
  of the planted mutant.
- Run `36708852109` used `SHEAR_MUTATE=25` and
  `SHEAR_MUTATE_SEED=1` across the then-22 targets. It is invalid for the
  same omitted-`docs/` reason and does not validate the survivor catalog.
- Subsequent corrected mutation discovery and deterministic batches 0–6 are
  also not final mutation-kill evidence. A later review found that mutation
  catalog/source-integrity meta-tests still ran inside mutant subprocesses.
  A mutant, or the whole-file `ast.unparse()` rewrite used to emit it, could
  therefore fail those meta-tests for a nonsemantic source-text reason and be
  falsely counted as killed.
- Exhaustive campaign run `36891181744` was started before that false-kill
  path was fixed. Regardless of its execution result, it is not valid final
  mutation-kill evidence.

### Verification hardening review corrections

Fresh pre-merge reviews found several verification-harness problems. They are
recorded here because historical workflow success must not be mistaken for
valid evidence after the relevant oracle was shown to be unsound.

- The malformed-language generator was initially described as testing blanket
  rejection atomicity. That was incorrect. Mutable cell content is runtime
  state outside `StateID`, and arbitrary `LanguageError` is not transactional:
  effects that precede a later error remain observable according to normal
  effect ordering. Generated malformed tests now check graph-form round-trip
  preservation and rejection with `LanguageError` rather than leaked host
  exceptions. Atomicity is asserted only for operations whose contracts
  promise it, including rejected writes and rejected activations.
- The original mutation harness copied the repository while excluding `docs/`
  but ran the complete `unittest` suite in that copy. `tests/test_docs.py`
  therefore failed independently of planted mutants. The harness now copies
  the complete relevant repository and performs a baseline preflight using the
  same command, copy rules, and environment as mutant execution.
- Review found historical `shear/lang.py` generation mutations incorrectly
  classified as equivalent. Graph-form generation numbers are specified parts
  of node identity: new functions start at generation 0, replacement starts at
  the next generation, and collisions advance to the first free generation.
  Those exemptions were removed and dedicated regressions now pin the rules.
- Review found that mutation catalog and other source-integrity meta-tests ran
  inside mutation child subprocesses. Since mutants are emitted by rewriting
  the target with `ast.unparse()`, those tests could fail because source text
  changed rather than because semantic behaviour changed. Known equivalent
  mutants could therefore be falsely reported as killed.
- Mutation baseline and mutant child suites now run with
  `SHEAR_MUTATION_SUBPROCESS=1`. Mutation-catalog/source-integrity meta-tests
  are excluded identically from both child-suite kinds while remaining
  mandatory in ordinary CI. A regression explicitly verifies that a
  source-sensitive meta-test cannot falsely kill an otherwise surviving
  mutant.
- Review also found that the compact occurrence-based survivor key could
  silently rebind after insertion of another identical mutation site earlier
  in a file. Rather than making the key structurally more complex, reviewed
  survivors are now bound conservatively to exact source versions through
  `SURVIVOR_SOURCE_BLOBS`. Any source edit invalidates that target's reviewed
  survivor classifications, and direct mutation-campaign execution refuses
  stale, missing, or obsolete pins.
- Further review found that survivor identity also depends on the mutation
  engine version. Site traversal and occurrence assignment are defined by
  `tests/mutation.py`, as are the semantics of each mutation kind, so an engine
  edit could reinterpret an unchanged survivor key while all target-source
  pins still matched. `SURVIVOR_ENGINE_BLOB` now pins the exact reviewed
  `tests/mutation.py` Git blob. Ordinary catalog CI verifies that pin, and
  direct mutation campaigns validate it before baseline or mutant execution.
  Any mutation-engine edit therefore requires explicit survivor re-review and
  repinning.
- Exhaustive mutation campaign `36908901083` was started after the false-kill
  and source-version fixes on head `40796cdb53b589cd368895c86fae97709ebe6202`. The later mutation-engine-pin
  correction did not modify `tests/mutation.py` or any mutation target; the
  campaign therefore uses the exact engine and target-source versions now
  reviewed and pinned. If it completes cleanly, its shard logs and exact
  mutation-site counts will provide the final Task 18 mutation-kill evidence.

## 2026-10-04

### Verification hardening final evidence and scope correction

- Corrected the earlier Task 18 scope statement that described the work as
  having no production-semantic changes. Mutation review exposed two real
  production defects and the task includes their fixes:
  - closure capture values are canonicalized when the closure is constructed,
    so later mutation of a host container cannot change the captured semantic
    value;
  - closure capture names are validated as non-empty strings before lookup, so
    malformed names produce `LanguageError` rather than leaking host container
    behaviour.
- Earlier mutation runs remain historical discovery evidence rather than final
  mutation-kill evidence:
  - runs `36690295906` and `36708852109` used an incomplete mutation repository
    copy that omitted `docs/`;
  - the following deterministic batches and exhaustive run `36891181744`
    still allowed source-sensitive mutation-catalog integrity tests to kill
    mutants for nonsemantic reasons;
  - run `36908901083`, after fixing that false-kill path, established a
    3447-site census and exposed 288 survivors for review;
  - run `37065518652` on the reviewed infrastructure contained 3449 sites and
    exposed 62 remaining unclassified survivors, which drove further
    regressions and classifications;
  - attempted exhaustive run `37122470634` exposed the final seven unresolved
    cases: six syntax survivors requiring five regressions plus one
    intentionally unspecified rendering-layout classification, and one
    `fold.py` survivor whose existing equivalent classification had been
    attached to the wrong same-text occurrence. The occurrence key was
    corrected rather than adding another classification.
- Final exhaustive mutation campaign `37140471232` ran on exact head
  `39a20617a32bcb35059d7e99fae2b8f72e6423b7` with
  `SHEAR_MUTATE=10000`, seed `1`, batch `0`, and four deterministic target
  shards.
- The final shard census was:
  - shard 0: 481 / 481 sites;
  - shard 1: 999 / 999 sites;
  - shard 2: 1529 / 1529 sites;
  - shard 3: 440 / 440 sites;
  - total: 3449 mutation sites.
- All four mutation shards passed with zero unclassified survivors. The eight
  ordinary semantic CI lanes also passed on the same workflow run.
- This completes Task 18 verification hardening on that exact tree. The result
  is strong mutation evidence for the reviewed implementation and test suite;
  it is not a formal proof of semantic correctness.

### Verification infrastructure follow-up

- Completed roadmap task 18a as verification infrastructure and CI work only.
  The branch comparison against `main` contains no `shear/` production-file
  changes and no task 19 implementation.
- Replaced target-level mutation sharding with deterministic mutant-level
  sharding. Mutation selection is completed first using the existing target,
  budget, seed and batch semantics; the selected mutants are then shuffled
  deterministically from the seed and distributed round-robin. Changing the
  shard count therefore does not change the selected work set, shards are
  disjoint and exhaustive, and their selected counts differ by at most one.
- Centralized the semantic mutation subprocess oracle in
  `tests/mutation_oracle.py`. Harness-integrity and survivor-catalog tests
  remain mandatory in the ordinary mutation CI lane but are excluded from
  mutation-kill decisions. Regression coverage verifies that baseline and
  mutant subprocesses use the same semantic oracle command.
- Added flushed campaign observability: pinned engine and target-source
  versions, exact campaign inputs and selected keys, periodic progress,
  immediate survivor reports, reconciled completion counts, grouped outcomes,
  and per-target diagnostic timings. A time-based heartbeat continues to emit
  progress while long-running mutants produce no completions.
- Added JSONL evidence from the same campaign event stream and made manual CI
  shards upload that evidence even when unclassified survivors make the shard
  fail.
- Added exact mutation replay under target-source and mutation-engine pins.
  Added `replay-failures` to consume one or more completed shard reports, run
  one semantic baseline, and replay only the recorded unclassified survivors.
  Synthetic regression coverage verifies the filtering, single-baseline
  preflight and fail-closed handling of incomplete reports.
- A 23-mutant smoke campaign, run `37163862758`, exercised the new four-shard
  path as `6 / 6 / 6 / 5`, with 18 killed mutants, 5 classified survivors and
  0 unclassified survivors. All four evidence artifacts uploaded.
- That smoke campaign exposed a real observability defect: progress intervals
  were checked only when a mutant future completed, so a sufficiently slow
  mutant could leave a shard silent beyond the requested heartbeat interval.
  The campaign runner now waits with a timeout for the next completion and
  emits progress even when zero additional mutants finish. Regression coverage
  pins that behaviour.
- Exhaustive validation run `37165355654` ran on head
  `7a2798db465c59de6edcf589e7b4577d29f7a582` with
  `SHEAR_MUTATE=10000`, seed `1`, batch `0`, and four mutant-level shards.
  Its four JSONL reports contain exactly 3449 unique selected mutation keys and
  exactly 3449 unique outcomes, with no omissions or duplicates.
- The exhaustive shard census was:
  - shard 0: 863 mutants;
  - shard 1: 862 mutants;
  - shard 2: 862 mutants;
  - shard 3: 862 mutants.
- Aggregate exhaustive outcomes were 3301 killed mutants, 148 classified
  survivors and 0 unclassified survivors. All four mutation jobs, all four
  evidence uploads and all eight ordinary semantic CI lanes passed.
- Campaign elapsed times were approximately 58.2, 53.0, 52.6 and 58.4 minutes,
  a slowest-to-fastest ratio of about 1.11. For comparison, Task 18's
  target-level exhaustive shards took approximately 40.3, 104.8, 273.4 and
  38.6 minutes, a ratio of about 7.1. On this exhaustive seed-1 workload,
  deterministic mutant shuffling therefore reduced the mutation critical path
  from about 273 minutes to about 58 minutes, roughly a 4.7x reduction.
  Timing remains diagnostic only: this run demonstrates good balancing for
  this workload and does not establish a timing guarantee for every future
  source tree or seed.
- The exhaustive run also exercised the heartbeat throughout roughly
  53–58-minute campaigns, including periods with no completed mutants, so the
  live-progress behaviour is supported by both regression tests and a
  full-scale execution.

### Rename to SHEAR

- The project, the Python package (`semiroh` → `shear`), docs, tests, CI and
  environment variables (`SEMIROH_*` → `SHEAR_*`) are renamed. No semantics
  changed: every corpus program keeps its StateID, rendered text and
  bytecode, and every continuity case its result.
- Mutation survivor pins were moved to the new paths only after checking
  that each pinned file is byte for byte the old one with the name
  substituted, so no classification was re-reviewed.
- A stale `SEMIROH_*` variable now fails the test package instead of being
  ignored. The old name stays only in that guard, its test, this entry and
  the README's closing note.

### Language architecture hardening

- Added `shear/operations.py`, one table of operation shapes: input arity,
  the roles that hold code in input order, which hold ordered tuples, and
  whether an operation is purely positional. `lang` takes its kinds and
  arity from it and builds and collapses positional operations generically;
  `continuity` takes its operand roles and `syntax` its builtin arity from
  it. `tests/test_operations.py` reads which kinds lowering, building,
  collapsing and the self-hosted compiler dispatch on, so an operation added
  in one place only fails.
- `syntax.py` became the `shear.syntax` package (`lexer`, `parser`,
  `printer`, `forms`), every definition moved unchanged behind the same
  public names.
- `bytecode.run` is removed: bytecode no longer imports the machine, and
  `lang.run` calls `machine.run`. The machine uses a public `lower_value`.
- `lang.py` stays one module: editing and collapsing both read graph form's
  private records, so splitting them would turn those into cross-module
  private API. Its docstring now names its four parts.
- `tests/test_language_golden.py`, recorded on main first, pins every
  corpus program's StateID, rendered text and bytecode, every continuity
  case's result, and the language modules' public names. Nothing changed
  except the intended removal of `bytecode.run`.
- Mutation survivors were carried only where their enclosing top-level
  definition is AST-identical after the change (79); the 8 in changed
  definitions were dropped for the CI campaign to rediscover and review.

### Phased chats with a handoff file

- The roadmap's workflow no longer uses background writer and reviewer
  agents. Each task runs as Plan (Opus), Execute (Sonnet) and Review and
  publish (Opus), one chat per phase; each phase ends by updating
  `handoff.md` and asking the owner to switch model.
- Added `handoff.md` at the repository root: the compact current state a
  new chat starts from, as on the research branch.

## 2026-10-05

### Semantic-core experiment closed

- The `research/semantic-core` experiment tested a smaller semantic basis:
  relations only, with `EntityID` outside values. A projection of the
  corpus, the continuity corpus and adversarial cases into the candidate
  falsified it: equality conflated distinct referents and one leaf edit
  changed every ancestor and caller. The one allowed revision agreed with
  `main` only by restoring named identity.
- Recorded the outcome in `docs/identity_model.md` §10 as Decided: four
  independent semantic relationships (containment, named reference,
  ownership; continuity between states), and `EntityID` as the stable
  vocabulary in which continuity is stated. README §3 points to it.
- Added roadmap section H, tasks 21 to 26 after task 20 (error handling):
  two audits, a measurement, a constraints falsification experiment, a
  field-identity spike as research input to records, and the
  content-consolidation decision.
- The branch is archived at tag `semantic-core-experiment-2026-10`.

### Catchable error handling

- Added `catch` and `raise` as language operations. `catch(e)` returns
  `("ok", value)` or `("failed", error)`; filtered catches accept only
  selected error kinds and otherwise propagate the original failure unchanged.
- Errors are ordinary values shaped as
  `(origin, kind, detail, (function, node))`, with origins `program`,
  `language`, `runtime` and `limit`. Existing escaping exception classes and
  messages are preserved, with the error value attached as `.error`.
- Added machine handler unwinding across calls, including release of holds and
  preservation of failure locations. Catching does not roll back effects that
  happened before the failure.
- A handler accepts only errors the machine created in the same run, marked
  with a private per-run token shared by nested `trial` execution. A host
  exception carrying a forged `.error`, or a failure escaping an independent
  `run` started by an evaluator, is not caught. Exceptions escaping the call
  into an `External` evaluator, whatever its `Evaluator` subtype implements,
  are recorded by identity in a per-run registry and never mapped
  or touched, so a rejection an evaluator triggers on another runtime escapes
  `write`, `activate` and `trial` as the same object.
- Added program-raised errors through `raise(kind, detail)`, plus the
  `shear.errors` catalogue and human-readable `describe(error)` helper.
- Extended graph form, bytecode and text syntax with `catch` and `raise`.
  A supplied filter that is not a non-empty tuple of distinct non-empty
  strings, including an explicit `None`, builds an invalid node.
  A catch body is not in tail position because its result must still be
  wrapped after the body finishes.
- Added the `errors` corpus tag and the `safe_install`, `account_report` and
  `lookup` canaries, covering trial failures, selective catching, no rollback,
  program errors and inspection of error values.
- The embedded compiler and SHEAR-written bytecode VM are intentionally not
  extended with `CATCH`/`FAIL` in this task; that remains a follow-up.

## 2026-10-06

### Single test job and configurable mutation sharding

- CI runs every ordinary lane in one job: `python -m tests.lanes --all` runs
  each lane as its own `python -m tests.lanes <lane>` process, as many at a
  time as the runner has CPUs, prints each lane's output and a timing table,
  and fails if any lane fails. The partition and its validation are
  unchanged. Eight runners of mostly setup time become one.
- A small plan job sizes the mutation campaign from its selected work: one
  shard per 150 selected mutants, between 1 and 16, so an exhaustive
  campaign uses 16 shards and a small sample uses one. The `mutation_shards`
  dispatch input overrides it with 1 to 16. Timing campaigns on the task 20
  head cut the slowest shard from 41 to 27 minutes going from eight to
  sixteen shards for about 12% more runner time; the remaining tail comes
  from uneven mutant costs, and the cap keeps a campaign below the
  concurrent-job limit. The selected mutation set does not depend on the
  shard count.
- CLAUDE.md prefers extending the existing workflow over adding workflows or
  throwaway branches. The seven workflows left over from the semantic-core
  experiment were removed along with their runs.

### Independent planning, review and resolution

- The task workflow now has five roles, each normally in a fresh chat:
  planning validates the roadmap task and writes the execution contract,
  execution implements it, an adversarial review independently verifies
  the result without repairing it, resolution fixes or rebuts each finding,
  and publication opens the PR after an independent review accepts the
  final state. Review no longer fixes issues itself.
- `handoff.md` is a checkpoint of state and claims, not an authority or
  verification evidence. Contracts are in the roadmap's Workflow section;
  "Plan task N" through "Publish task N" invoke them.
- Work is tracked in GitHub issues: each roadmap task has a `task` issue,
  other changes get an issue before they start, and follow-ups become
  `follow-up` issues. Commits start with the issue key `GH-<n>` in
  smart-commit style, and a PR description closes the issues it completes.

### Hosted bootstrap in the roadmap

- Roadmap section I makes a hosted bootstrap from the Python model the
  destination after task 20, with live evolution on the same path. It
  separates four stages (Python seed, self-rebuild, hosted bootstrap, no
  Python at runtime) and adds tasks 27 to 31: rebuilding the compiler with
  its own output, the bootstrap boundary, the execution route for
  compiler-produced chunks, the pipeline, and live evolution on that route.
  Task 23 also records bootstrap costs. Decisions D3 (where compiler-produced
  chunks run) and D4 (workload and boundary) are pending.
- Findings behind it: the compiler swap of task 10 never runs a chunk the
  swapped compiler produced and replaces the compiler's source with wrappers
  around literal chunks; the SHEAR compiler lacks mostly the live-evolution
  operations; the SHEAR VM costs about 150x the host machine per layer.
- The bootstrap delivery review that proposed this is kept in
  `docs/reviews/`. Roadmap tasks 21 to 31 name their GitHub issues.

### Golden check against the merge base

- `tests/language_golden.json` and `--record` are gone. A step in the CI
  `tests` job records the corpus programs, continuity cases and public names
  in a base commit and in the head, each in its own subprocess running its
  own recorder (`tests/golden.py`) in its own tree, and compares them: new
  records pass and are printed in full, unchanged ones pass, and a changed or
  removed record, or a lost public name, fails with old and new printed. New
  public names pass, as before. Records keep the old schema, so text and
  bytecode differences show as digests.
- The base is the merge base with `main`; on a push to `main` it is the
  commit before the push, so a push of several commits is checked as a whole.
- Intended changes are record IDs (`programs/<name>`, `continuity/<name>`,
  `api/<module>`) in a new file per issue, `tests/golden_changes/GH-<n>.txt`.
  Earlier files are history: they grant nothing and may not change. A
  declared record that did not change fails. A recorder change is declared
  with `*`, which accepts and prints every difference; the check warns when
  `*` comes with changes under `shear/`.
- The workflow no longer assumes that every role can write to GitHub: a role
  without access delivers findings, `handoff.md` text and issue or PR text in
  its reply (CLAUDE.md, roadmap Workflow). Review's findings are its reply.
- Fail closed (Review of #72): a new declaration file not named
  `GH-<n>.txt` fails and grants nothing, and a recording with a group outside
  the check's `GROUPS` fails, so a recorder that gains a group must add it to
  `GROUPS` instead of having it silently unchecked.
- `MainCorpusGuardTests`, task 20's pin of the pre-task-20 digests, is
  removed: it would reject intended changes, and the golden check covers it.

### Review and Publish carry the acceptance boundary

- Plan records its head commit in `handoff.md`. Review diffs that commit
  with the implementation head over the Plan-owned files (acceptance tests,
  specifications, golden declarations); an unexplained difference is a
  blocking defect, and a list of specific false-confidence checks is added.
  Publish re-checks the files against the commit the final accepted Review
  examined.
- A proposed task-contract verifier (blob pins, amendment protocol, commit
  isolation, checker run from the base) is dropped by the owner's decision:
  it adds a policy subsystem for a problem git history and independent Review
  handle. The golden check stays. Mechanical enforcement returns if repeated
  Review failures show the need.

### CLAUDE.md compacted

- The mutation-campaign detail of CLAUDE.md's Testing section moved to
  `docs/verification_hardening.md` section 15 unchanged; CLAUDE.md keeps a
  short pointer and the survivor rule. CLAUDE.md is read every session, so
  it went from 252 to about 200 lines. A one-line principle was added: a
  check Review keeps missing becomes a repository check.

## 2026-10-07

### Compiler rebuilds from retained source

- Completed roadmap task 27 / issue #63. The bootstrap program retains exact
  source twins of `upper`, `evals`, `seq_code` and `lower`. These retained
  functions are never swapped; their links resolve through the active compiler
  functions so later generations compile the same source with the compiler
  installed by the previous generation.
- `swap_all` compiles all four retained functions before activation, then
  atomically installs the four interpreter-backed compiler wrappers together
  with a fifth `generation` entry. The generation record contains the same
  chunks installed by that activation.
- Generation 1 is compiled by the host-run compiler. Generations 2 and 3 are
  compiled by the previously installed compiler running on the SHEAR VM.
  Acceptance coverage verifies that retained source is not sent through the
  host lowering path after generation 1, and all three generations produce
  the host compiler's chunks.
- The bootstrap golden record is the only intended golden change. The retained
  source bodies and parameters remain exact twins of the original compiler
  functions, and the existing bootstrap corpus behaviour is preserved.
- Measured on GitHub Actions run `37673221466` on an Intel Xeon Platinum 8370C
  with Python 3.12.14: generations 1–3 took 1.182 s, 21.232 s and 21.271 s,
  with peak traced Python memory of 3.906 MiB, 4.096 MiB and 3.210 MiB.
  The interpreted generations were slower than the predicted 8 s each; the
  complete measured rebuild took 43.685 s rather than about 25 s.
- An exhaustive 3543-mutant campaign found no Task-27-specific survivor.
  Fifteen of sixteen shards passed; the remaining shard exposed one
  unclassified `shear/syntax/printer.py` survivor. The exact same survivor was
  reproduced by the same campaign on unchanged `main`, ruling out the Task 27
  VM changes as its cause. Follow-up issue #81 tracks that pre-existing
  rendering/mutation-coverage question.

## 2026-10-08

### Classify redundant `let`-value parentheses as provisional layout (#81)

- Investigated the `shear/syntax/printer.py` mutant independently reproduced
  by both the Task 27 mutation campaign and an unchanged `main` control.
- Raising the minimum precedence of an ordinary `let` value from 0 to 1 only
  adds redundant parentheses around precedence-0 expressions such as an inline
  `if`; parsing and behaviour are unchanged.
- `docs/syntax.md` already marks exact rendering layout as Provisional, and
  the mutation catalog contains analogous redundant-parenthesization cases.
  The survivor is therefore classified narrowly as `unspecified`; production
  code and rendering behaviour are unchanged.

### Hosted-bootstrap tasks after the peer review

An outside peer review of the bootstrap plan (owner-relayed) was checked
against `main` and answered point by point. Roadmap section I changes where
the answer held.

- Task 29 compares the two execution routes on D4's recommended workload,
  not on the compiler alone. For the SHEAR VM that counts the instructions it
  does not run, the targets interpreted code would have to choose by value,
  and the wrappers every reached function needs because the VM's `CALL` runs
  the callee as installed. For host execution the recommendation states the
  verifier's admission rule; host lowering stays a test oracle, outside
  admission. The recommendation also lists the Provisional items its route
  makes expensive to change.
- D4 sets provisional budgets for compiler rebuild time and
  small-edit-to-activation latency; the host boundary is decided with D3.
- Task 29 also establishes whether the SHEAR-VM route has a form that keeps
  the source canonical; without one it is a candidate only if the owner
  changes the first acceptance anchor. Its admission rule says who may assert
  which compiler generation produced a chunk and why program code cannot
  forge that, and the comparison is redone if D4 settles on a materially
  different workload.
- Task 30's provenance criterion covers executed program code, maps each
  executed chunk's node version to its producer, and exempts only the route's
  fixed machinery: on the SHEAR-VM route the VM's own functions, not the
  per-function wrappers.
- Task 31 starts beyond task 30's corpus, which already holds the
  self-modification and error canaries.
- Task 28's matrix test reads support from the code where it exists and
  declares only rejected or deferred for the rest; `operations.py` keeps
  shapes only.
- vm_in_shear.md section 7 names task 27's twins, wrappers, `generation`
  record and source dependency map as SHEAR-VM-route scaffolding: it goes if
  D3 chooses host execution, and otherwise stays only in a source-preserving
  form or as an exception the owner accepts.
- A second review round found the task 28 wording contradicting itself and
  `RAISE` missing from task 29's list; both fixed.
- Drift fixed: task 27 is marked implemented and section I's first fact
  updated; self_hosting.md lists `catch` and `raise` as uncovered; README no
  longer lists closures and error handling as untouched; `handoff.md` is
  current.

### Design goals, canaries and the review ledger (#84)

- The inputs of the 2026-10-08 design discussion are kept verbatim in
  `docs/reviews/`: a peer review of the bootstrap plan, design canaries, a
  design-goals document and a note on development velocity, with three
  review rounds and their replies. `2026-10-08_ledger.md` maps every point,
  the owner's comments included, to where SHEAR states it. Nothing is
  dropped; contested points keep their reasons.
- Consolidation edits existing documents only:
  - README §35 "Long-term direction", Provisional and not scheduled: SHEAR's
    machinery is expected to pay off most in long-lived evolving systems
    (glue or control layer is open; it stays a systems language); DSLs and
    malleability, compiling new language structures at run time, composing
    libraries, applications as libraries. §36 adds application domains as a
    non-goal, §8 the invocation contexts, §22 semantic versus physical
    uniformity, §26 the first formalization targets.
  - corpus.md section 7, "Design canaries": unusual programs as design
    tests, how to read a failure, the independence condition, and when a
    canary becomes an example or `Wanted` entry, with the 31 canaries and
    their status.
  - graph_ledger.md: the graph hypothesis and its falsifier, the evidence
    against to watch for, and the object-image control architecture as a
    bounded experiment.
  - priors.md: an eight-question checklist for a new mechanism.
  - roadmap Later: what waits until after hosted bootstrap, final syntax
    included; concurrency starting with a semantic spike; a pointer to the
    long-term direction.
  - CLAUDE.md "Vision": cheap implementation buys evidence; the
    discriminator and predictions are fixed before the run, and a revision is
    recorded with its reason.
- Open for the owner: the positioning (glue or control layer), and what
  follows hosted bootstrap.

### Content duplication and bootstrap baseline (#60)

- Recorded the pre-consolidation baseline in `docs/content_baseline.md`,
  with a deterministic inventory, pinned mutation-survivor classifications,
  named compiler/VM conversion boundaries, and source-level evidence.
- Counted 140 static calls to selected conversion helpers. These counts
  describe existing machinery, not necessarily redundant conversions.
- Added an explicitly dispatched GitHub Actions diagnostic, separate from
  ordinary CI and without performance thresholds.
- On the recorded four-core Intel Xeon CI runner, `lower(lower)` took
  0.0362 seconds median through the host-executed SHEAR compiler and
  5.1262 seconds through the installed SHEAR VM compiler (approximately
  142 times slower). The complete outputs agreed structurally.
- Recorded separate peak traced allocations, 1,858 derived chunks,
  serialized chunk sizes, a state-content image proxy, and a small
  `define` → lowering → activation edit with verified before/after behavior.
- Evidence: https://github.com/NadOby/shear/actions/runs/37763237141
  at revision `9b5f9225636a4ac8ff3b21c5eb32ebd6668084ff`.
- The measurements are diagnostic and specific to the tested workload
  and runner. The image proxy is not an executable-image measurement.
- No production semantic change or content refactor was made.
  Consolidation and execution-route decisions remain separate tasks.

## 2026-10-09

### Hosted bootstrap boundary (#64)

- Added `docs/bootstrap.md`, classifying all 32 graph operations
  across host lowering, host execution, SHEAR lowering and SHEAR-VM
  execution as supported, rejected or deferred.
- Added acceptance tests for dispatch coverage, lowering agreement,
  explicit rejection, unsupported VM instructions and inventory
  structure in `tests/test_bootstrap_boundary.py`, registered in
  the `cross-boundary` CI lane.
- Inventoried Python host services with their contracts,
  implementations, proposed D4 allowances, verification references
  and reported usage during compiler rebuild.
- Documented instruction-level `unquote` support, native execution
  delegation through `CALL`, `APPLY` and `APPLYV`, and the distinction
  between fixed interpreter machinery and host-lowered program code.
- Recorded how to reproduce the reported rebuild lowering trace,
  including 16 `code` nodes and four `linksof` nodes.
- Confirmed the matrix and inventory as inputs to decisions D3 and D4.
  Complete transitive execution provenance and prevention of host
  fallback for executed program code remain requirements of later tasks.
- Preserved production semantics and golden records. The ordinary CI
  suite and golden comparison passed on the accepted Plan baseline.


## 2026-10-10

### Execution-route spike and hybrid architecture (#65, PR #91)

- Completed the Task 29 execution-route spike comparing the SHEAR-written
  VM (route A) with authenticated host execution of SHEAR-compiler-produced
  per-node artifacts (route B). The semantic graph remains canonical;
  executable chunks are derived representations.
- Route A rebuilt the compiler through generations 1, 2 and 3, but the
  existing mechanism installs literal-chunk wrappers as active function
  bodies. This is not a source-preserving bootstrap.
- Route B demonstrated genuine SHEAR compilation, trusted provenance,
  fail-closed structural admission and execution of `lit`, `arg`, `add`
  and `call` nodes. The linked-call witness returned the expected value.
  Admission establishes artifact origin and structure, not compiler
  correctness. Route B could not rebuild the compiler: the attempted
  rebuild stopped at generation 0.
- The prespecified P4 performance prediction failed. Cold route B took
  9.873980 ms median versus 0.055123 ms for ordinary host execution,
  a ratio of 179.126317 against the predicted maximum of 10.
  Warm execution took 0.639887 ms versus 0.022001 ms. These are
  experimental measurements, not performance guarantees. Route A and
  route B were not benchmarked on an equivalent complete workload.
- The bounded activation witness demonstrated a candidate edit, but
  post-activation execution used ordinary host lowering rather than
  retained admitted chunks. Cross-activation artifact reuse was not
  demonstrated.
- The tested Execute revision passed all ordinary CI lanes, including
  18 Plan-owned execution-route tests; 55 golden records were unchanged.
  The mutation campaign was not run. The experimental module has a
  temporary, explicitly documented mutation-catalog omission.

**D3 – Decided:** Adopt a hybrid execution architecture. Route B is the
primary hosted path; retain the SHEAR VM as an alternative implementation,
correctness reference and possible bootstrap component. Share semantic
contracts, operation metadata, compiler pipeline, executable IR and runtime
services where practical, while keeping execution mechanisms separate.
Independent behavioral oracles must remain available. Full VM feature
parity and simultaneous development of two production executors are not
required. Exact shared interfaces remain provisional.

Linux-native execution using LLVM as the initial machine-code producer is
the long-term direction. Compiling the SHEAR VM itself remains an option.
A custom MLIR dialect is optional, not selected. Native compilation and
removal of Python are outside Task 30.

**D4 – Open:** The hosted-bootstrap workload, permitted host services and
provisional performance budgets must be settled before Task 30 planning.

Task 30 (#66) owns the integrated execution pipeline, unsupported
operations, artifact lifecycle, compiler rebuilding, provenance and
performance remeasurement. It must remove, replace or explicitly promote
the experimental spike module and resolve its test-infrastructure
dependencies and mutation coverage. Task 31 (#67) owns admitted execution
through live evolution, activation and retirement. Neither task's
remaining work is claimed complete by this spike.


### Task 29 pre-merge documentation reconciliation (#65, PR #91)

- Reconciled `bytecode.md` and `self_hosting.md` with D3:
  authenticated, SHEAR-compiler-produced per-node artifacts may reach
  host execution only through host-internal, fail-closed admission bound
  to semantic node/version and observed producer provenance. Arbitrary
  program-supplied bytecode remains prohibited.
- Reconciled the original Task 29 comparison gate with the subsequent
  owner decision. D3 remains Decided although D4 is Open; materially
  different D4 workloads require renewed route validation, with D3
  reconsidered only if the evidence undermines the architecture.
  The original experimental scope and failed P4 result remain recorded.
- Clarified in `vm_in_shear.md` and the roadmap that Task 27's source
  twins, literal-chunk wrappers and generation bookkeeping remain
  historical/reference-route test scaffolding, not the primary hosted
  execution mechanism. Wrappers are not exempt fixed machinery.
- Required Task 30 planning to identify concrete shared compiler/IR
  and runtime implementation components while preserving independent
  correctness oracles and avoiding mandatory VM feature parity.
- Updated `bootstrap.md` to distinguish decided D3 from open D4,
  retained the historical canary statuses in `corpus.md`, and appended
  the subsequent owner decision to the Task 29 spike report without
  revising its original experimental evidence.
- Documentation-only reconciliation. No production behavior, Plan-owned
  acceptance tests, golden records or benchmark measurements changed.


### D4 hosted-bootstrap decision (#92)

**D4 – Decided** (2026-10-10): Adopt staged hosted bootstrap under
the hybrid D3 execution architecture.

- Task 30 establishes source-preserving compiler self-rebuilding
  through generations 1–3 and admitted execution of an explicitly
  declared non-evolution corpus subset. Task 31 completes remaining
  self-modification and error canaries, persistent live evolution,
  activation, held versions and retirement. The compiler and SHEAR
  VM may continue evolving; full VM parity is not required.
- Python semantic and runtime services remain permitted behind
  explicit, replaceable contracts. The long-term direction is an
  incrementally minimized host kernel, not a mandatory runtime rewrite
  during tasks 30–31.
- Permit a finite, inventoried host-compiled bootstrap seed and
  fixed machinery. Subsequent executed program code requires genuine
  SHEAR compiler provenance, node/version binding and fail-closed
  admission. No undeclared host lowering or program-code exemptions.
- Reuse provisional per-node bytecode as shared IR, with explicit
  semantic node identities and dependency-aware artifact reuse.
  Preserve active-version `code` semantics and version-pinned
  compilation inputs. Keep independent behavioral oracles.
- Set nonblocking diagnostic targets of 10 s per compiler rebuild
  generation and 50 ms per small edit through activation, with
  aspirational targets of 1 s and 10 ms respectively. Existing
  Task 23 and Task 29 measurements remain unchanged.
- Require validation against the actual staged workloads. D3 remains
  decided unless new comparable evidence undermines its architecture.

Documentation-only decision record. No production semantics, tests,
golden records or historical measurements changed.


## 2026-10-11

### Hosted bootstrap pipeline (#66)

- Implemented the Task 30 hosted pipeline of `docs/hosted_pipeline.md`.
  One SHEAR compiler (`shear/examples/compiler_source.py`) now has a single
  lowering core with an expanded entry (`lower`) and a node-aware entry
  (`compile_node`); `self_hosting.py` keeps the self-rewriting programs.
- `shear/hosted_bootstrap/` builds compiler generations 1 to 3 from a
  checked-in seed of 682 host-lowered nodes, each generation running its
  predecessor's admitted artifacts. It produces and admits per-node artifacts
  for a target, runs them on the host machine, and invalidates them
  conservatively on any state change. `python3 -m shear.hosted_bootstrap`
  is the documented command, including staged edits that are never
  activated.
- `machine.run` takes an optional per-run chunk resolver. This replaces the
  Task 29 spike's process-global patching; without a resolver nothing changes.
  A resolver failure is `AdmissionRejected`, which a program cannot catch.
- Removed the Task 29 spike module, its tests and its workflow job. Its
  measurements stay in `docs/spikes/execution_route.md` and the Task 29
  entry. A `hosted_diagnostics` dispatch input runs the section 10
  measurements (diagnostic only).
- Plan-owned acceptance tests (22) pass, with the three declared golden
  changes and no others. Execute adds `tests/test_hosted_bootstrap.py`,
  which compares the compiler's chunk with `bytecode.lower` for every
  supported node of the whole corpus.
- Changes to existing tests, called out: `test_self_hosting.py`,
  `test_bootstrap_boundary.py` and `test_vm.py` follow the compiler's move
  and its new `catch`/`raise` coverage; `content_baseline_evidence.py` names
  the compiler's new file. `vm.py` swaps the extra lowering functions and
  derives its retained-source links from the compiler. `tests/lanes.py`
  registers the new test module and drops the removed one.
- Operations the SHEAR compiler does not lower (`activate`, `function`,
  `quote`, `trial`, `unquote`) are recorded as rejected and fail closed at
  run; nothing falls back to host lowering.
- Mutation: the new modules are targets, with three justified omissions.
  The survivor classifications of `self_hosting.py`, `vm.py` and `machine.py`
  were re-reviewed by inspection (every classified site and its context
  are unchanged) and repinned; the green full campaign confirms them.
- Independent Review resolved: admission checks the operand stack of a chunk
  (underflow, handovers, unreachable instructions, a single result) and
  operand types; `applyv` and `linksof` have admitted-route witnesses
  compared with ordinary execution; an unconditional test covers the seed's
  refusal of undeclared compiler nodes; a regression test withholds a callee
  artifact with host lowering forbidden (a planted resolver fallback passed
  the protected tests); costs are recorded in `docs/hosted_bootstrap.md`
  and are inside D4's aspirations.
- Mutation tooling (a second coherent change, kept in this PR because the
  campaign could not pass without it):
  - The full campaign's baseline run of the oracle (about 170 s) exceeded the
    engine's fixed 180 s limit on CI, so shards produced no report. The
    campaign, the replay and the baseline now pass the oracle's own limit,
    `mutation_oracle.TIMEOUT_SECONDS` (900 s). The engine `tests/mutation.py`
    (the pin) is unchanged, so survivor pins stay valid.
  - A `matching.py` mutant allocated about 65 MB a second and exhausted the
    runner (exit 143, no artifact). The oracle process now caps its address
    space at 3 GiB (`mutation_oracle.limit_memory`; the honest suite peaks
    near 110 MB).
  - Existing tests edited, called out: three `baseline` assertions and one
    `killed` assertion in `test_mutation_campaign.py` and
    `test_mutation_reporting.py` now expect the `timeout` argument.
- Mutation results: the full campaign (`mutation_count` 400, 16 shards) is
  green at `248a5e1`. Survivors found on the way got regression tests or,
  where no state could make a condition observable, the condition was
  removed (`target._owner_of`, `seed.derive`, `validation._stack_effect`,
  the command's `executed_artifacts` filter). A coverage pass of the oracle
  over the hosted modules found refusal branches no test reached; each is
  now driven by a wrong input. A mistyped `--entry` is reported as
  `unknown entry` with exit status 1 instead of a traceback. The
  survivor classifications of `self_hosting.py`, `vm.py` and `machine.py`
  were repinned and are confirmed by the green campaign.
- Limitations: generation ancestry is witnessed for function bodies only,
  not for child nodes or closures; execution events record first use of an
  artifact, not every invocation; mutants of `compiler_source.py` all die at
  the manifest check, so their results are not behavioural evidence (the
  differential test is); a mutant that times out counts as killed (#95); the
  recorded timings predate the last fixes.

### Application-level research canaries (GH-99)

- Added six application-level canaries to `docs/corpus.md`, covering genetic programming, workflow evolution, simulations, adaptive agents, semantic tooling and DSLs.
- Recorded comparison and falsification criteria, with genetic programming as the first proposed research experiment.
- Kept these experiments Provisional and outside the committed roadmap.

### Mutation outcomes and a faster campaign (#95)

- A mutant that hangs, exhausts memory or ends without a verdict is no longer
  counted as killed. The oracle writes a status file (`--status`, `--limit`,
  `--first`); `tests/mutation_verdict.py` classifies each run as `killed`,
  `timeout`, `resource_kill`, `abnormal_exit` or `survived`. An abnormal exit
  fails the campaign; a timeout or resource kill is reported, not counted. A
  mutant that breaks a test module's import is a failed test.
- The mutant limit is `max(180 s, 3 x baseline)` instead of a fixed 900 s; the
  baseline has no limit. Provisional: a test running longer than
  `max(30 s, 10 x its baseline time)` is reported as a `timeout` at once
  (hung mutants were 79 % of the CI campaign time). Memory exhaustion that
  escapes the test runner is a `resource_kill`.
- Optional coverage map (`tests/mutation_coverage.py`): modules that execute a
  mutant's line run first, so only the order of a fail-fast run changes. Also
  a non-gating report of executable lines no module executes.
- Reviewed survivors are not run again unless `SHEAR_MUTATE_REVALIDATE=1`
  (needed after any repin); a dispatched campaign turns it on by itself when
  the engine or the survivor catalog differs from `main`. Shard jobs time out
  after 120 minutes.
- `tests/mutation_performance.py` summarizes reports; the workflow builds the
  map once, prints per-shard and campaign summaries, and has dispatch inputs
  `mutation_revalidate`, `coverage_diagnostics`, `coverage_targets`.
- The engine `tests/mutation.py` is unchanged, so its pin and all survivor
  classifications stay valid and nothing needed revalidation.
- CI campaign (150 per target, 16 shards): slowest shard 65 to 13 min, total
  724 to 151 shard-minutes. Cost-aware sharding (#51) not built; see
  `docs/verification_hardening.md`.
- Measured on a 76-mutant sample: wall 2156 s to 655 s, CPU 4103 s to 1024 s,
  mean kill time 31.7 s to 6.7 s (4.7 times, short of the 5 times aimed for).
  Rejected or deferred, with reasons, in `docs/verification_hardening.md`
  section 10: skipping uncovered modules, a shared baseline, fork per mutant,
  de-duplication (5.5 % of sites), Python 3.14 (#53).
- Existing test edited, called out: `test_exact_replay_runs_resolved_mutant`
  in `test_mutation_campaign.py` is now
  `test_exact_replay_runs_resolved_mutant_and_reports_its_outcome`, because
  replay now returns the outcome instead of a bare boolean.

### CI on Python 3.14 (#53)

- CI and the mutation campaign now run on Python 3.14 (`python_version` dispatch
  input default and every job); `CLAUDE.md` follows.
- Evidence: all eight lanes and the golden comparison pass on 3.14.6 locally; the
  exhaustive mutation campaign under 3.14 (4056 mutants, reviewed survivors
  re-run, run 38193089999) succeeded with no unclassified survivor, so the
  survivor catalog holds. A local sample ran about 15 % faster.
- The `python_version` input stays, so a later Python can be tried the same way.
- Timings recorded before this entry (tasks 23, 29 and 30) were measured on
  Python 3.12 or 3.13; compare later costs with them knowing the interpreter
  changed.

### Language-server research canary (GH-108)

- Documentation only. `docs/syntax_notes.md` gains a short Provisional note that a language server is a client of the compiler and VM, and its view-editing statements now say IR and machine-code views are read-only without a defined reverse transformation.
- `docs/corpus.md`: the "Semantic development tools" canary gets a two-stage language-server experiment (powered by SHEAR, then written in SHEAR) with a falsifiable comparison.
- `docs/roadmap.md`: the Later bullet points at it as part of the IDE tooling deferred until after hosted bootstrap. Not a Task 31 requirement.

### Endpoint arity audit (task 21, GH-58)

- Audit only, no change under `shear/`. `docs/relation_model.md` §2 "Endpoint
  arity" classifies one endpoint versus a one-element tuple per family:
  redundant but retained for language relations (Provisional), semantically
  required for kinds the core does not interpret, since constraints observe
  it (Decided), and without meaning for a tuple where the language expects one
  entity (Open, #110). It lists every reader with its category.
- `tests/test_endpoint_arity.py` (lane `cross-boundary`) pins the record
  distinction, the declared arity of every language relation across both
  corpora and their runs, and how a constraint sees a one-element tuple role.
  It fails on an undeclared role or an unclassified kind. Three planted bugs
  are each caught.
- Follow-ups: #110 (tuple link targets and `function` roles fail closed),
  #111 (a code literal holding a constraint makes its node a constraint
  relation; found along the way, not about arity).

### Constraint relations need an endpoint (GH-111)

- A relation is a constraint relation only if its payload is a constraint
  and it has at least one endpoint (`relations.constraint_relations`;
  relation_model.md §7, Decided by the owner). Before, a constraint held as
  program data in a `lit` node, in a `quote` template without holes, or as
  an `arg` name made that node a constraint relation over nothing, so the
  program, or code generated and activated from it, was rejected at load or
  activation. Only states rejected that way change: they now load and
  activate.
- Chosen over wrapping every literal payload, which would have changed the
  identity of nearly every program, and over forbidding constraint literals.
- `tests/test_data_is_opaque.py` (lane `language-runtime`): a value of every
  kind of content, semantic records included, comes back unchanged as a
  literal, quoted, as an argument, in a cell, in a tuple and in activated
  code; a constraint used as a parameter name fails when it runs. A
  recognition test in `tests/test_constraint_relations.py` covers relations
  with no roles and with only an empty role. All fail on the old code, and a
  planted `roles`-for-`endpoints` bug is caught. A further test pins the
  remaining hazard: beside an endpoint, a bare constraint is enforced, and
  one wrapped in a tuple or a map is data.
- Mutation: `shear/relations.py` repinned after re-reviewing its two
  survivors, which the change does not touch. No golden change.

### Reference version audit (task 22, GH-59)

- Audit only, no change under `shear/`. `docs/reference_model.md` §14
  classifies the version in a state-pinned reference as redundant,
  because `StateID` fixes every entity's version; it stays until the
  planned `ref` values choose the reference form (Provisional). §14 also
  lists the premises under which the version would carry information and
  a constraint for references held in semantic content.
- `tests/test_reference_version.py` (lane `cross-boundary`) pins that the
  state and entity determine the version and that only a hand-built
  reference is stale. Three planted bugs are each caught. No golden
  change.


### Live evolution on the hosted route (task 31, GH-67)

A running image changes itself on route B. The SHEAR compiler lowers
every node kind; candidates built by `activate` and `trial` are compiled
by the image's retained compiler and admitted whole before they run or
become active (D5); unchanged nodes reuse their artifacts. A version owns
its artifacts. Retirement during a run releases them immediately; when
a host-held version retires outside a run, the session releases its
artifacts at the next run or query (docs/live_evolution.md section 4.1).
All 29 corpus examples and the live-image scenarios run on admitted
artifacts and agree with ordinary host execution. One instruction table
is shared as metadata by admission, the machine's tests and the
SHEAR-written VM. Update latency and retention are measured in
hosted_bootstrap.md.

### Constraints as functions – bounded experiment (task 24, GH-56)

Tested three approaches to replacing the dedicated constraint evaluator:
direct callable constraints (A), interpretation through ordinary SHEAR
functions (B), and compilation of canonical constraints to functions (C).

The frozen semantic and boundary graders disqualified the bounded
candidates. B lacks canonical-content inspection operations; C executes
a limited subset but lacks budgets, external authority and admission
integration. All 17 boundary scripts were rejected as unsupported,
not successfully executed through candidate-integrated runtimes.

No production mechanism removal was verified (R = 0). C demonstrates
at least one new constraint-to-code translation mechanism. Complete
migration costs remain unresolved.

Independent Review accepted the bounded kill verdict. Retain the
existing constraint evaluator and unchanged semantic contracts.
The result does not establish that every possible function-based
implementation is infeasible.

Added independent acceptance infrastructure, A/B/C experimental probes
and a mechanism-accounting report. No production semantic or golden
record changes. Follow-up #118 addresses actionable outcomes from
negative and inconclusive experiments.

### Actionable task outcomes (GH-118)

- Updated `docs/roadmap.md` Workflow to separate motivating questions
  from bounded acceptance criteria. Research and implementation tasks
  must distinguish demonstrated limitations, missing capabilities,
  architectural obstacles and implementation defects.
- Negative and inconclusive results require evidence-supported
  conclusions and actionable dispositions. They can complete a task
  only when its frozen terminal acceptance criteria permit that
  outcome. Actionability cannot replace mandatory acceptance.
- Publish identifies whether the motivating question was resolved.
  For unresolved questions, it records a concrete successor or owner
  decision, priority, dependencies and expected discriminator.
  Existing follow-up issues can be reused.
- Stopping or indefinitely deferring a substantive unresolved
  architectural question requires explicit owner approval.
- Independently reviewed against Task 24's bounded negative result,
  Task 25's field-identity discriminator, Task 26's consolidation
  decision and issue #116's artifact-reuse verification gap.
- Preserved independent Review, frozen acceptance and historical
  evidence. No production semantics, tests or golden records changed.
  Flexible workflow stages are tracked separately in issue #89.

### Flexible workflow stages (GH-89)

- Clarified the five task roles as responsibilities rather than
  mandatory separate phases or chats.
- A Plan containing the complete deliverable may proceed directly
  to independent Review and Publish, without an empty Execute stage.
- Execute remains required when substantive implementation or
  research work remains. Resolve is conditional on Review findings,
  and corrections require renewed independent Review.
- Publish may run in the same Plan or Execute context, or through
  the owner, after independent Review accepts the deliverable.
  A separate Publish chat is not required.
- Preserved frozen terminal acceptance, Plan-owned file protection,
  independent certification, owner-controlled decisions and
  applicable CI and final-diff verification.
- Publication-only metadata may be finalized after Review, but
  substantive post-review changes require another independent Review.
- Validated the simplified workflow against Task 28 and issue #118.
  No production semantics, tests or golden records changed.


## 2026-10-19

### Restricted execution and SHEAR-defined constraints (task 32, GH-119)

- Demonstrated generic restricted execution of ordinary SHEAR functions
  using the existing compiler and hosted machine, without a separate
  interpreter, constraint-specific VM or Python predicate fallback.
- Integrated authenticated SHEAR-defined named `External` evaluators
  into real cell and relation admission, writes, activation and trials.
  Verified effect preflight, artifact authority, operation-local
  evaluator selection, fail-closed behavior and rollback.
- Retained existing constraint dispatch, evaluation budgets, named
  authority and three-valued semantics. Added generic effect checks,
  authenticated deployment, operation-local selection and exact result
  conversion. No complete constraint replacement or net mechanism
  savings are claimed.
- Independent Execute Review approved `e26430c`. All eight ordinary
  CI lanes and Task 24 golden controls passed. The targeted mutation
  campaign killed all 200 mutations in the two new restricted modules.
- Full constraint semantics, canonical-content introspection and
  generic computation budgeting remain open under #123. Faster,
  decisive experiment planning is tracked under #124.

### Decisive experiment planning and active roadmap (GH-124)

- Prioritized falsifiable architectural questions and short,
  high-information end-to-end experiments over microtask size.
- Allowed cross-module experimental scope without relaxing evidence,
  safety, frozen acceptance, independent Review or owner authority.
- Separated unfinished work into `docs/roadmap_active.md`; retained
  Workflow, architectural decisions and completed task definitions
  in `docs/roadmap.md`.
- Moved Tasks 25–26 into the active backlog alongside #123.
- Reconciled Task 32's merged status (PR #125) without changing
  historical evidence or technical acceptance.
- No production semantics, tests or golden records changed.

## 2026-10-20

### Mutation survivor repin verification (GH-107)

- Require complete survivor revalidation before Review approval and
  Publish when mutation engine or survivor catalog pins change.
- Use existing targeted CI campaigns and JSONL evidence. Verify actual
  execution, outcomes, source pins and engine pins on the reviewed head.
- Reject sampled, skipped or post-merge evidence as insufficient.
- Ordinary PR testing is unchanged. No new mutation infrastructure,
  production semantics, tests or golden records were added.

## 2026-12-23
- GH-246. Track the [Python development loop](tools/loop/README.md) and unify the live console and model audit.

### Scoped constraint specialization (GH-123)

- Added an opt-in candidate that compiles canonical declarations into ordinary SHEAR functions and reuses admitted code across subjects and budgets.
- Added optional exact artifact snapshots with verification at admission, deployment checks and node openings. Unsupported shapes retain full verification.
- Recorded representative warm results and remaining qualification limits in the [specialization report](docs/experimental/GH-123-AUTOMATIC-SPECIALIZATION.md).
- Split long flat conjunctions and disjunctions of determinate leaves into linked functions with absolute budget positions. Added exact-node scaling workloads to the scoped benchmark.
- Retain the immutable child-to-owner index built during state validation. Direct owner lookups now use the index without changing canonical state content.
- Compile long flat groups of two-sided integer ranges into a bounded-range table and a shared SHEAR loop in the opt-in candidate. The VM checks each visited leaf's budget and bounds.
- Preserve authenticated admission across explicit and nested trials. Resolve live callback methods only on VM request so host lookup failures keep their original identity.
- Bind restricted execution to the issued compiler number and session runtime. Report executor and registry provenance from the authenticated proof when live metadata changes during a call.
- Share one authenticated, scope-owned continuation across live callback declarations and budgets. Include it in capacity and release accounting. Measure matched runtime operations with the scoped benchmark.
- Recorded the [scoped audit](docs/experimental/GH-123-SCOPED-AUDIT.md) and a reproducible resource probe. Matched cold and scaling qualification remains open.
- Compile a root External into a small admitted request and resume pair. Nested callbacks retain the general continuation. Each layout occupies a separate scope slot, and both check live authority before resumption.

## 2026-12-25
- GH-246. Track the [Python development loop](tools/loop/README.md) and unify the live console and model audit.

### Recursive relational query (GH-128)

- Refined the [design canaries](docs/corpus.md#recursive-relational-query) with a four-fact ancestor query that tests binding, recursion and duplicate paths using ordinary relations.

### Link endpoint arity (GH-110)

- Reject tuple endpoints when loading a function’s links or defining a replacement link table, including unused targets and singleton tuples.

### Constraint qualification (GH-123)

- Compile short flat groups with registered External leaves using ordinary SHEAR locals for Unknown propagation. Compile negation chains over leaves with a single path-length budget check.
- Measure cold preparation and scope retention, witness each frozen grader route, and distinguish live root callbacks from registered verdicts.

### Authenticated bytecode regions (GH-130)

- Compare expression chunks, function layouts and basic blocks in a [provisional compatibility contract](docs/experimental/GH-130-REGIONS.md). Retain expression chunks pending evidence for a checked function layout.

### Language baseline inventory (GH-138)

- Map the [language contract](docs/language_baseline.md) to executable examples and group open decisions by dependency. Language finalization remains pending.

### Language values, source and failures (GH-140)

- Record the owner's [A1–A5 decisions](docs/language_baseline.md) on names, quotation, exact integers, error values and call depth.
- Configure maximum call depth per run. Preserve the 100,000 default, catchable failures and constant-depth tail calls.

## 2026-12-26
- GH-246. Track the [Python development loop](tools/loop/README.md) and unify the live console and model audit.

### Identity and effects across updates (GH-141)

- Recorded the approved reference rules for ID reuse, active callable
  lookup, captures and retained frames.
- Fixed the trial grant and destination conversion contracts. Added
  observations for nested denial, grant expiry and recovery after a
  missing converter rejects otherwise compatible content.

### Decimal text admission (GH-143)

- Documented host conversion limits and tested exact round trips,
  diagnostics and recovery at two settings in isolated interpreters.

### Language completion audit (GH-146)

- Mapped A1–A5 to reference observations and checked that a rejected
  initializer edit preserves the source and permits a later reader edit.
- Mapped B1–B5 to update outcomes and verified state and contents before
  retrying rejected splits, merges and nested trials.
- Aligned callable value status with B2 and pinned the compiler operation
  sets for expanded expressions and admitted graph nodes.
- Verified B1 error locations across deletion and recreation and corrected
  the error specification for hosted lowering of catch and raise.

### Admitted recovery (GH-148)

- Compared A4 error details, B2 argument writes before missing-target
  failures and B4 trial grant denial with reference execution, including
  recovery on the same runtime.

### Native experiment plan (GH-137)

- Recorded completion of the executable language baseline and fixed the
  two-function experiment, build boundary and expected observations.
