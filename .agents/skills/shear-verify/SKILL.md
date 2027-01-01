---
name: shear-verify
description: Run SHEAR verification checks for an implementation, regression or release candidate.
---

## Overview

This skill runs the selected repository checks and stops on the first failure. Use the smallest relevant check while diagnosing a change, then collect the required integration evidence for review.

## Prerequisites

Run the repository checks from the SHEAR root with Python 3.14 and the
standard library. This skill is suitable for a source archive as well as a
Git checkout; the golden check requires Git history and `origin/main`.

## Selecting checks

CI runs the full suite for every pull request. Before a push run only what the
change affects, as listed in the [contributor reference](../../../docs/contributor_reference.md#testing).
Without access to CI run `all` and then the other commands that
[AGENTS.md](../../../AGENTS.md) lists, which `all` does not include.

Use the command line below to select checks. `all` runs them in this order:
documentation, lanes, probes, golden. Execution stops at the first failing
check and returns its exit status.

```sh
python3 .agents/skills/shear-verify/scripts/run.py all --dry-run
```

- `docs`: `python3 -m unittest tests.test_docs`
- `lanes`: `python3 -m tests.lanes --all`
- `probes`: `python3 -m unittest discover -s tests -t . -p 'constraint_function_*_probe.py' -v`
- `golden`: `python3 -m tests.golden --against origin/main`
- `all`: runs all four checks in the order above.

## Preview and recovery

A lane run ends with `all lanes passed` or with a `FAILED lanes` list of every
failed test. Read the whole list and report every entry, not only the last one.

On failure, record the failing case and revision. Isolate timing-sensitive
checks, diagnose the cause and replay the failing case after the fix.

Add `--dry-run` to print the exact commands without running them. Run the
checks one at a time when retaining separate results or when an archive lacks
the Git history needed by the golden comparison.

## When to Apply

- Checking a focused fix or documentation change.
- Replaying a regression and confirming recovery.
- Collecting lane, constraint probe and golden results before publication.

## Resources

- `scripts/run.py` — Check selection, dry runs and fail-fast execution.
- See `AGENTS.md` for integration requirements and `docs/contributor_reference.md` for task-specific tests.
