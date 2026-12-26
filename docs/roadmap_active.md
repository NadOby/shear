# Active Roadmap

This is a short index of selected work, not a task specification.
GitHub issues are authoritative for definitions, status and completion.
Update this index only when priorities or dependencies change; merging
a PR alone requires no roadmap edit.

Workflow, decisions and historical definitions:
[Roadmap](roadmap.md).

## Native execution

The [language baseline](language_baseline.md#completion-gate) passed for
the current executable subset. [D3](roadmap.md#decision-d3-hosted-execution-route)
names LLVM as the first machine-code producer for Linux. The semantic
graph remains authoritative. A custom MLIR dialect is optional.

[**#184 — Direct LLVM IR parity**](https://github.com/NadOby/shear/issues/184)
is the proposed next experiment. Compare the same two graph revisions
against the [C11 reference](experimental/GH-137-NATIVE.md), then stop for
review. Preserve admission, failure behavior, provenance and standalone
execution. Generating IR from C with Clang gives a comparison baseline.
Direct emission must generate the computation without C.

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
