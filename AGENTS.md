# Repository Guidelines

SHEAR’s Python reference model lives in `shear/`. The immutable semantic
graph defines the program. Keep state production separate from activation.

## Develop locally

- Check `git status -sb` and the task issue. Verify handoff claims against HEAD.
- Use Python 3.14 and the standard library. Match nearby code. Use frozen
  dataclasses for semantic records.
- Reproduce the problem, make a focused change and test failure and recovery.
  Keep specs, tests and code aligned. Explain changes to existing test
  expectations and keep unrelated follow-ups separate.
- Preserve frozen acceptance tests, golden records and thresholds.

## Verify

Run from the repository root. Start with the affected module, for example
`python3 -m unittest tests.test_restricted_execution_lifecycle`.
Register each new `tests/test_*.py` in one lane in `tests/lanes.py`.

At integration checkpoints run the ordinary branch checks.

```sh
python3 -m tests.lanes --all
python3 -m unittest discover -s tests -t . -p 'constraint_function_*_probe.py' -v
python3 -m tests.golden --against origin/main
```

See [testing details](docs/contributor_reference.md#testing) for task-specific gates.

## Deliver

Inspect the diff. Commit coherent steps as `GH-<n> <imperative summary>`.
Batch pushes. Report local results and remote CI separately.
Follow the [workflow](docs/roadmap.md#workflow) for independent review and
publication. Update `CHANGES.md` and include `Closes #<n>` in the PR.
