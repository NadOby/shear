# Contributor reference

## What this is

SHEAR is the skeleton of a systems programming language whose canonical
program is an immutable semantic graph, and whose programs carry their own
compiler and can modify themselves at runtime (Erlang-style hot loading in
spirit). `shear/` is an executable Python *reference model* of the semantic
rules, not the language implementation. `README.md` is the overview; `docs/`
holds one spec per concept; `CHANGES.md` is the architectural log.

## Vision (guidance, not dogma)

- The semantic graph is the source of truth. It generalizes a hypergraph:
  there are no nodes and edges, only entities; a relation is an entity.
- Semantic state is immutable. Changes produce new states; identity never
  depends on history or provenance.
- Runtime is an interpretation of semantic state. Runtime mutation (cell
  content) never changes semantic identity.
- Transformations are explicit: continuity, disappearance, creation, splits,
  merges, conversions. Ambiguity is rejected, never silently resolved.
- Constraints are semantic values; executable evaluators are separate and
  referenced by name.
- Be pragmatic, not pure: minimize the time and implementation needed to
  reach an architectural decision, not merely the size of each task. Defer
  choices experiments do not require; revise the vision when evidence demands.
- Start with the architectural question, falsifiable decision criteria and the
  shortest high-information experiment. Prefer decisive end-to-end tests over
  low-information microtasks, even across module boundaries. Split only when
  necessary, naming the dependency and immediate successor.
- Spend cheap implementation on evidence, not accumulated infrastructure.
  Be less conservative about experimental scope, never about evidence, safety,
  frozen acceptance, independent Review or owner authority. Fix discriminators,
  predictions and falsifiers before testing; record reasons for revisions
  before reruns.

## Conventions

- Commits: one line in smart-commit style: the issue key `GH-<n>` first, then
  a verb (Add / Change / Fix / Remove) and exactly what was done, for example
  `GH-50 Change the workflow to five task roles`. Write `GH-<n>`, not `#<n>`:
  GitHub links both, but git drops a line starting with `#` as a comment
  whenever a message is edited in an editor. No body besides trailers.
- PR descriptions: short, with `Closes #<n>` for each issue the PR completes,
  so that merging closes it. No link to the AI session anywhere: not in PR
  descriptions, issues or commit trailers. If the environment appends a
  session link, remove it.
- Prefer extending the existing workflow (a job, step or dispatch input such
  as `mutation_shards`) over adding workflows or throwaway branches. Remove a
  workflow and its runs once its purpose ends.
- Python, standard library only. Frozen dataclasses for semantic records.
- Around 500 lines is a review threshold for source, test, and configuration
  files, not a hard limit. When a file approaches or exceeds it, consider
  splitting by coherent responsibility or subdomain. Keep it monolithic when
  that is clearer; do not split mechanically just to satisfy a line count.
- Large declarative catalogs should normally separate executable loading and
  validation logic from serialized review data when that reduces churn and
  makes review boundaries clearer. Prefer standard-library-readable formats
  and keep validation fail-closed.

## Testing

CI is the place for the full suite. It has three jobs: `tests`, `generated` and `native`. Before a
push run what the change affects:

| Changed | Run locally |
| --- | --- |
| a module in `shear/` | its tests, `tests.test_corpus` and the golden comparison |
| the parser, the printer or types in text | the two `types_text` commands below |
| how contracts are checked | `tests.checked_types_fuzz`, `tests.conditions_fuzz`, `tests.test_claims`, `tests.claims_fuzz`, `tests.test_shapes` and `tests.shapes_fuzz` |
| the native translator or `programs/` | `tests.native_checks`, `tests.test_programs` |
| `experiments/contracts.py`, `experiments/shapes.py` | `tests.contracts_acceptance`, and two that CI does not run: `tests.shapes_acceptance`, `tests.contracts_fuzz` |
| `shear/compiler.sr` | `python3 -m shear.hosted_bootstrap.seed_cli --write`, then `tests.test_self_hosting`, `tests.test_hosted_pipeline`, `tests.types_text_acceptance`, `tests.native_built_acceptance` |
| `.agents/`, `shear_dev.py` | `tests.test_development_skills` |
| `tools/loop/` | `python3 -m unittest discover -s tools/loop -v` |
| a document | `tests.test_docs` |
| a test or `tests/lanes.py` | the test, `tests.test_lanes` |

[AGENTS.md](../AGENTS.md) lists the commands for everything. The golden
comparison creates a temporary Git worktree. For GH-123 acceptance run
each shard from 0 through 7 and retain each result separately.

    python3 -m tests.test_constraint_functions_complete --shard 0 --shards 8

Run resource qualification separately on an idle machine after the
semantic and security gates.

- The deterministic test modules are partitioned into semantic lanes defined
  by `tests/lanes.py`. Run one lane with:

      python3 -m tests.lanes <lane>

  CI runs every lane in one job on Python 3.14, each lane as its own process,
  as many at a time as the runner has CPUs, and prints a per-lane result and
  timing table:

      python3 -m tests.lanes --all

  The `tests` job runs on every pull request update and on `main` after a merge,
  for any changed path, so it can be a required check. It also runs the
  `tools/loop` tests. Mutation campaigns and diagnostics start by hand from
  `.github/workflows/semantic-model.yml`.

- The `generated` job runs `python3 -B -m tests.generated_checks`: the acceptances of types in text and
  of contracts, and random typed programs with a new seed. On a failure it prints the command that
  repeats it.

- The `native` job runs `python3 -B -m tests.native_checks` with the pinned LLVM
  release and a new seed. On a failure it prints the command that repeats it.
  Run the same command locally after changing the native translator, its tests or a
  file in `programs/`.

- After changing the parser, the printer or types in text, also run these two. The
  first compares the compiler, which has types and `match`, with the first compiler, which has
  neither, on every recorded input and on random ones. The second prints random typed programs and
  takes an optional seed.

      python3 -B -m tests.types_text_acceptance
      python3 -B -m tests.types_text_fuzz [SEED] [PROGRAMS]

- After changing `shear/facts.py`, `shear/contracts.py` or how the machine enters
  functions, also run random typed programs. They are updated while they run, and every
  call is observed.

      python3 -B -m tests.checked_types_fuzz [SEED] [PROGRAMS]

  The same with conditions in `with` blocks, also after changing `shear/linear.py` or
  `shear/conditions.py`:

      python3 -B -m tests.conditions_fuzz [SEED] [PROGRAMS]

  And the one that compares which claims there are, also after changing `shear/claims.sr`:

      python3 -B -m tests.claims_fuzz [SEED] [PROGRAMS]

  And the one for the rules that confirm ranges, kinds and shapes, also after changing `shear/shapes.sr`. With the LLVM
  tools, the second one checks whole functions:

      python3 -B -m tests.shapes_fuzz [SEED] [TIMES]
      python3 -B -m tests.native_shapes_acceptance [--seed SEED] [--programs PROGRAMS]

- Every ordinary `tests/test_*.py` module must appear in exactly one lane in
  `tests/lanes.py`. Adding a test module without assigning it to a lane, listing
  it twice, or leaving a stale lane entry makes CI fail.
- Every test module ends with `if __name__ == "__main__": unittest.main()`,
  so `python3 -m tests.test_x` runs one module.
- Generated/property tests use deterministic seeds. Shared generated-test
  infrastructure lives in `tests/generation.py`.
- `SHEAR_SEED=<seed>` replays a generated case. A comma-separated list
  replays several explicit seeds. An explicit seed overrides the generated
  case budget.
- `SHEAR_CASES=<n>` changes the deterministic generated-case budget for
  participating tests. Unset, empty, or `0` means use each test's ordinary
  default budget; a positive integer selects the heavy budget.
- Property tests use `random.Random(seed)` with `subTest(seed=...)`, so
  failures are reproducible. No third-party test libraries.
- A new regression test must fail on the old code. For a property test,
  plant a plausible bug and confirm the property catches it.
- Test semantic contracts, not incidental implementation details.
- CI compares the language layer's golden records (corpus programs,
  continuity cases, public names) with the merge base, or on `main` with the
  commit before the push; nothing is stored or re-recorded.
  `python3 -m tests.golden --against main` runs the same check locally. A
  record may change only when Plan declares its ID (`programs/<name>`,
  `continuity/<name>`, `api/<module>`) in a new file
  `tests/golden_changes/GH-<n>.txt` for the task's issue (other names fail);
  earlier files are history and never change. A change to the recorder in
  `tests/golden.py` is declared with `*`, preferably in a branch of its own.
- Mutation testing (`tests/mutation*.py`, catalog in
  `tests/mutation_catalog_data/`): survivors are classified only when
  reviewed as equivalent or intentionally unspecified, and only for the exact
  pinned target-source and engine versions; a test gap gets a regression
  test, never a whitelist entry. Sampling, sharding, reports and replay
  commands: `docs/verification_hardening.md` section 15.

## Model map

- `canonical.py`: canonical content and serialization; identity is derived
  from canonical bytes. `SemanticRecord` lets model records be values.
- `values.py`, `state.py`: `Value`, immutable `State` (values + ownership);
  `StateID` is derived from content and cannot be supplied.
- `transforms.py`: `TransformationDefinition` (changes, mappings, named
  conversions) → `TransformResult`. Mapped sources are removed unless they
  are mapping destinations; changing a removed entity is rejected; relation
  endpoints and ownership follow declared continuity. `rebase` combines
  two results of one state when their `touched` sets are disjoint, else
  `TransformationConflict`.
- `matching.py`: continuity inference for `define` (`match`, `shapes`):
  unique unchanged subtrees keep their identity, largest first, then the
  edited position by kind (docs/continuity_inference.md).
- `relations.py`: `Relation(kind, roles, payload)` entities; endpoints must
  exist; a constraint payload makes a relation with an endpoint a constraint
  relation. Kinds have no core meaning.
- `constraints.py`: three-valued semantic constraints (strong Kleene),
  `Evaluator` behind `External(name)`, step budgets.
- `operations.py`: the one table of operation shapes (arity, code roles,
  ordered roles, positional build); `lang`, `continuity` and `syntax` derive
  from it, and `tests/test_operations.py` checks every implementation agrees.
- `lang.py`, `bytecode.py`, `machine.py`: the language layer. `lang.py` keeps
  code as graph form (`load`, `define`, `function_at`; `define` infers what an
  edit keeps and can create, remove and relink functions); `bytecode.py` lowers
  each node to a chunk, kept with the node's `Value`; `machine.py` runs chunks
  with explicit stacks. Dependencies point one way: machine → bytecode →
  lang, with `lang.run` the one lazy call into the machine.
- `fold.py`: constant folding as a graph transformation that declares its
  merges (`fold_constants`, `sources_of`).
- `continuity.py`: the continuity corpus: cases with expected continuity
  per operation (`CASES`, `check`); a `gap` case would record inference
  still missing; all 21 hold (docs/continuity_corpus.md).
- `examples/ledger.py`: executable measurements for the graph ledger:
  incremental lowering counts, continuity-corpus identity claims and fold
  provenance (`docs/graph_ledger.md`).
- `syntax/`: text syntax version 0 over `lang.py`, split into `lexer`,
  `parser`, `files` (programs on disk), `printer`, `layout` and shared `types` and `forms`:
  `parse` (text to the input format, over an optional base), `parse_files` (one program from several texts), `render` and `render_program` (graph
  form to text, `raw(...)` for what the syntax cannot write). Import-only.
- `reconcile.py`: edited complete source to a graph transformation
  (`reconcile`): parses and resolves the edited program, preserves
  top-level identity for declarations that keep their name, edits types and
  function lines with the code, delegates
  code-node continuity to `lang.define`, treats a bare top-level rename as
  remove plus create, and rejects cell declaration edits until migration
  semantics are specified (`docs/name_resolution.md`).
- `facts.py`, `linear.py`, `conditions.py`, `contracts.py`: contracts of functions
  (`docs/checked_types.md`). `facts` describes the possible values of an expression and
  judges them against a constraint; `linear` decides whether sums of integers can satisfy
  some relations, and writes down why not; `conditions` holds the clauses of a `with` block and makes the function
  that checks a condition at run time; `contracts` follows each function and proves its calls and results, also for
  code that is still running. `runtime` imports it when it checks, because it reads graph
  form.
- `proof.py`, `proof.sr`: the same small checker in Python and in SHEAR. It confirms the steps of `linear`
  (`docs/experimental/GH-391.md`). Change both together: `tests/test_proofs.py` compares them.
- `claims.py`, `claims.sr`: list every claim that contracts make about a function, as a second opinion about `contracts`
  (`docs/experimental/GH-401.md`). `claims.py` only describes the code. Only tests use them.
- `shapes.py`, `evidence.py`, `shapes.sr`: `evidence` writes down what `contracts` finds about the value of each node, and
  `shapes.sr` checks it (`docs/experimental/GH-406.md`). `shapes.py` describes types and code for it. Only tests use them.
- `explain/`: prints the contracts of a program and how each claim is established, by observing
  the walk of `contracts`. `python3 -m shear.explain FILE.sr ...`.
- `command.py`: runs a function of a program in one or more files.
  `python3 -m shear FILE.sr ... FUNCTION ARGUMENT ...`
  (`docs/syntax.md` section 9).
- `problems.py`: what is wrong with a program, each problem with its place in the text and a hint.
  `syntax/hints.py` holds what to write instead of a word of another language. A new first mistake that a user or an
  agent makes gets its hint there, and a case in `tests/test_messages.py`.
- `language.sr`: what `python3 -m shear --language` prints. It is also all that a model knows about SHEAR in a
  usability trial, so it stays below 6,000 characters. It teaches with whole examples, because small models learned
  little from rules in sentences. The examples at its end helped most at the first
  attempt. [#375](https://github.com/NadOby/shear/issues/375) has the numbers and their limits.
- `tools/usability/`: the usability trial. `tasks.py` holds the tasks with their hidden cases, and
  `python3 -m tools.usability.trial --model NAME` lets a model of ollama write the programs. The workflow
  `usability.yml` runs it by hand, one job for each model, so that it is fetched once. Its results decide no merge,
  because they differ from run to run. Each run writes its attempts, answers and programs to a directory of its own.
  The model never hears what a hidden case is. `attempts.jsonl` has it under `full`.
- `cells.py`, `runtime.py`: `CellDeclaration(constraint, initial)`;
  `Runtime` holds cell content outside `StateID`, checks constraints
  (anything but Satisfied rejects), activates transformation results
  atomically (two-version bound, holds, retirement), rebases a result
  from an earlier active state over those activated since, and runs trials.
