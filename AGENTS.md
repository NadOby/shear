# Repository Guidelines

SHEAR’s Python reference model lives in `shear/`. The immutable graph defines the program. Keep state production separate from activation.

## Work efficiently

- Verify `git status -sb`, HEAD and the issue. Check handoff claims. Read relevant sections on demand. Filter logs and diffs. Save raw evidence outside chat.
- Use `gpt-6.3-astra` (high) for planning, design and independent read-only review. Delegate bounded implementation and fixes to `gpt-6-luna` (low). Use comparable available models if necessary.
- Start workers and reviewers without inherited history. Pass SHA, scope, invariants and required checks. Avoid recursive delegation. Checkpoint only material changes.

## Verify locally

Use Python 3.14 and the standard library. Match nearby code. Keep specs and tests aligned. Test failure and recovery first. Register new test modules in one `tests/lanes.py` lane. Preserve frozen tests, thresholds and golden records.

Run affected tests first. Reuse valid evidence for unchanged inputs. At integration run these checks and [task-specific gates](docs/contributor_reference.md#testing).

```sh
python3 -m tests.lanes --all
python3 -m unittest discover -s tests -t . -p 'constraint_function_*_probe.py' -v
python3 -m tests.golden --against origin/main
```

## Deliver

Review the diff. Commit as `GH-<n> <imperative summary>`. Batch pushes. Distinguish local results from CI. Follow the [workflow](docs/roadmap.md#workflow) for independent review and publication. Update `CHANGES.md` and include `Closes #<n>` in the PR.
