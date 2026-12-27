---
name: shear-verify
description: Run SHEAR's documented repository integration checks from the repository root, individually or as a fail-fast sequence.
---

# SHEAR verification

Run the repository checks from the SHEAR root with Python 3.14 and the
standard library. This skill is suitable for a source archive as well as a
Git checkout; the golden check requires Git history and `origin/main`.

Use the command line below to select checks. `all` runs them in this order:
documentation, lanes, probes, golden. Execution stops at the first failing
check and returns its exit status.

```sh
python3 .agents/skills/shear-verify/scripts/run.py [docs|lanes|probes|golden|all] [--dry-run]
```

- `docs`: `python3 -m unittest tests.test_docs`
- `lanes`: `python3 -m tests.lanes --all`
- `probes`: `python3 -m unittest discover -s tests -t . -p 'constraint_function_*_probe.py' -v`
- `golden`: `python3 -m tests.golden --against origin/main`
- `all`: runs all four checks in the order above.

Add `--dry-run` to print the exact commands without running them. Run the
checks one at a time when retaining separate results or when an archive lacks
the Git history needed by the golden comparison.
