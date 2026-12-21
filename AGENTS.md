# Repository Guidelines

## Project Structure

SHEAR models a program as an immutable semantic graph. The Python reference
model lives in `shear/`. Start with `state.py` for semantic state,
`transforms.py` for transformations, and `runtime.py` for execution.
Keep producing a candidate state separate from activating it. Runtime cell
updates must preserve semantic identity.

Use `README.md` for orientation, `docs/` for concept specifications, and
`shear/examples/` for example programs. Keep specifications, tests, and
implementation in sync when changing a semantic rule.

## Development and Testing

Use Python 3.14 from the repository root. Follow the local workflow in
`docs/roadmap.md`. Reproduce failures locally, run focused tests after edits,
then check affected lanes and inspect the diff before committing. Batch
commits for CI at integration checkpoints. See `CLAUDE.md` for the full
ordinary job and GH-123 acceptance shards. Report local and remote results
separately. Preserve frozen tests, independent review and publication gates.

- `python3 -m tests.test_state` runs the focused state tests.
- `python3 -m unittest discover` runs the local discovery suite.
- `python3 -m tests.lanes --all` runs all deterministic test groups as in CI.
- `python3 -m tests.golden --against origin/main` checks golden data changes
  against the main branch.

Use standard-library `unittest`. Name modules `tests/test_<topic>.py` and
register each ordinary test module in exactly one lane in `tests/lanes.py`.
End each module with a guarded `unittest.main()` so it runs independently.
Use `random.Random(seed)` and `subTest(seed=seed)` for reproducible generated
cases. If a rule changes, rename affected tests to describe the new behavior
and explain the change in the PR.

## Coding Style

Use four spaces, type annotations, `snake_case` for functions and variables,
and `PascalCase` for classes. Follow existing identifier spellings such as
`StateID` and `EntityID`. Name tests after the behavior they verify, such as
`test_state_identity_is_history_independent`.

## Commits and Pull Requests

Start each one-line commit message with the issue key and an imperative verb,
as in `GH-107 Require complete survivor revalidation before Publish`.
Reserve additional lines for trailers.

Keep each PR focused on one coherent change. Append an entry to `CHANGES.md`,
summarize the change and verification briefly, and include `Closes #<n>` for
each completed issue. Omit AI session links from commits, issues, and PRs.
