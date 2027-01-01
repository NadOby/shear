# Repository Guidelines

For a new session, read [handoff.md](handoff.md) before choosing work.
Use [development skills](docs/development_skills.md) for routine work. If skill discovery is unavailable, run `python3 shear_dev.py --help` from the repository root.


SHEAR’s immutable graph defines the program. Keep state production separate from activation. Use Python 3.14 and the standard library in `shear/`. Use frozen dataclasses for semantic records.

## Development

- Check `git status -sb`, the issue and HEAD against the handoff.
- When delegating, use a strong model for design, implementation and independent review. Use a lower-cost one only where it costs neither quality nor speed. Start with fresh context.
- Keep specs, tests and code aligned. Update every document about what you change in the same PR, and search for text that is now false.
- Plan with the [questions to ask](docs/questions.md). Every decision says why. Test failure and recovery. Preserve frozen acceptance, golden records and thresholds.
- Register each new `tests/test_*.py` in one lane in `tests/lanes.py`.

## Integration

CI runs the full suite for every update of a pull request. Before a push run only the checks that
the change affects, see [testing](docs/contributor_reference.md#testing). Merge only if every CI job
passed on the last commit, also those that GitHub does not require. Without access to CI, run
everything from the repository root:

```sh
python3 -m tests.lanes --all
python3 -m unittest discover -s tests -t . -p 'constraint_function_*_probe.py' -v
python3 -m tests.golden --against origin/main
python3 -B -m tests.generated_checks
python3 -B -m tests.native_checks
python3 -m unittest discover -s tools/loop -v
```

## Delivery

Review the diff. Commit as `GH-<n> <imperative summary>` and batch pushes. Report local checks and CI separately. Follow the [review and publication workflow](docs/roadmap.md#workflow). Update `CHANGES.md` and include `Closes #<n>` in the PR.
