# SHEAR handoff
GH-208 from a628211. Frozen Plan 86c4a99 owns experiments/linked.py and
docs/experimental/GH-208.md (08a0444 clarified before Execute because
lower_op always calls upper). Execute added only experimental observers
and reporting. Review the real resolver rejection, edge counts, oracle
isolation, held target and release with python3 -m experiments.linked.
See docs/experimental/GH-208-results.md for limits. No production edits.

Start with the [active roadmap](docs/roadmap_active.md) and verify the
live issue, checkout and CI. The [development workflow](docs/roadmap.md#workflow)
governs review and publication.

At `7ef7e07`, the [language baseline](docs/language_baseline.md#completion-gate)
covers the executable subset. The [native reference](docs/experimental/GH-137-NATIVE.md)
ends with GH-179. [PR #186](https://github.com/NadOby/shear/pull/186)
merged the [GH-184 parity result](docs/experimental/GH-184-RESULTS.md)
at `6aa9b34`. The Linux ABI and fragments remain experimental.

GH-187 uses that baseline. The GH-187 commit freezes the complete Plan
deliverable, [comparison](docs/experimental/GH-187-SOURCE.md) and
`experiments/source_{view,emission}.py`. No Execute work remains.
Review the seed rejection, round trips and admitted emission independently.
Keep the canonical compiler and seed unchanged.

## Earlier results

- [GH-123](https://github.com/NadOby/shear/pull/134) established scoped
  constraint sufficiency. [Measurements](docs/experimental/GH-123-QUALIFICATION.md)
  document its limits.
- [GH-130](docs/experimental/GH-130-REGIONS.md) is a provisional design.
  Retain expression chunks pending a separate decision.
- [Historical checkpoints](https://github.com/NadOby/shear/blob/7ef7e07/handoff.md)
  preserve the original measurements and superseded instructions.

## GH-189 verification

Base 73e3b25 retains the 6aa9b34 route. Frozen Plan 51c80a9 owns
docs/experimental/GH-189-PLAN.md and experiments/llvm_inputs.py.
No golden declarations. Execute 65110e4 adds only the private campaign.
See [results](docs/experimental/GH-189-RESULTS.md) for reproduction,
counts and limits. Review the independent observations, mirrored fault
sites, rejection stages, recovery and fit to #189 before publication.
No engine, production, CI or catalog changes. Stop after #189.

Review of b3e67ba found a missing-file diagnostic misclassification.
Resolve adds experiments/llvm_diagnostics.py and tightens failure_kind.
See /tmp/189red and /tmp/189green. Successful campaign inputs unchanged.

## GH-188 offline controls

Base f880dc9. Independent Plan review accepted the contract frozen at
9b0a809 (docs/experimental/GH-188-PLAN.md). No golden changes.
Emitter and driver frozen at c86b834 before independent variant design.
Review the [comparison](docs/experimental/GH-188-RESULTS.md), admission
boundary, standalone observations and mutation kills against #188.
Stop at closure. No extension of the subset or permanent interface.

## GH-203

Frozen Plan 7f00281 owns docs/experimental/GH-203.md and experiments/compiler_gap.py. Complete measurement and proposal, no Execute work remains. Review both refusals, recovery, seed and recommendation against #203.

## GH-205

Complete Plan b048fb5 against bb1f8f9 owns docs/experimental/GH-205.md
and experiments/upper{,_native}.py. No Execute work remains. Review
intact graph admission, pre-emission refusal and recovery, SHEAR lowering
and verified parity with distinct buffers. Stop after #205.
