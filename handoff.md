# SHEAR handoff

Start with the [active roadmap](docs/roadmap_active.md) and verify the
live issue, checkout and CI. The [development workflow](docs/roadmap.md#workflow)
governs review and publication.

At `7ef7e07`, the [language baseline](docs/language_baseline.md#completion-gate)
covers the executable subset. The [native reference](docs/experimental/GH-137-NATIVE.md)
ends with GH-179. [#184](https://github.com/NadOby/shear/issues/184) defines
the LLVM parity experiment. Independent plan review accepted the frozen
[contract and matrix](docs/experimental/GH-184-LLVM.md) at `051644a`
before implementation. Plan owns that specification. Preserve the reference
acceptance in `experiments/verify.py`, `native.py` and `driver.c` unchanged.

See the [GH-184 results](docs/experimental/GH-184-RESULTS.md). The reference
and rows A–L passed locally. Review should trace admitted fragments into
the linked code, check all ten artifacts and verify failure recovery. The
Linux ABI and textual fragments are provisional within this experiment.
Stop after comparison and review.

## Earlier results

- [GH-123](https://github.com/NadOby/shear/pull/134) established scoped
  constraint sufficiency. [Measurements](docs/experimental/GH-123-QUALIFICATION.md)
  document its limits.
- [GH-130](docs/experimental/GH-130-REGIONS.md) is a provisional design.
  Retain expression chunks pending a separate decision.
- [Historical checkpoints](https://github.com/NadOby/shear/blob/7ef7e07/handoff.md)
  preserve the original measurements and superseded instructions.
