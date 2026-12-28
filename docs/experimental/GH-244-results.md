# GH-244 First compiler rebuild admission results

Replay the [frozen contract](GH-244.md) with
`python3 -B -m tests.compiler_rebuild_acceptance --report`. The real
`rebuild_through(2)` traversal passed the retained LLVM result for
`child/0.0` to normal compiler artifact construction and staging
admission after producer exit and transport closure. The admitted chunk
object was the exact decoded producer result. Independent hosted G1
returned the same typed ordered `EVAL child/0.1; BRANCH child/0.4 child/0.6; END`.
The traversal emitted one G2 production/admission pair before the next
descriptor refused. Published generations remained G0 and G1.

## Supplier evidence

The report prints each ordered record with entity, version, owner,
artifact identity and the admitted chunk representation. The independent
hosted run opened 87 chunks. Its 72 non-service openings correspond in
order to actual admitted reads during native translation. Three hosted
`child` calls account for the remaining 15. Each reopened
`child/0.0 → child/0.1 → child/0.2 → child/0.3 → child/0.6`
with mode 1 and its own operand. Reuse of the same LLVM binary on
`evals/0.0` matched independent hosted G1 with successors
`evals/0.5` and `evals/0.21` after condition `evals/0.1`.
This second descriptor was a translation-only check.

| Ordered record sequence | Count | SHA-256 of report tuple |
|---|---:|---|
| Hosted first descriptor | 87 | `cf0154a27431a1c4aa098e0d41566c719b9cd57dae8755b77bda0c4625205339` |
| LLVM translation | 72 | `8bfbe507bfa7b553db7aaf24e1843d58c8f3f5a130fb40cb5ec6e097df7f333f` |
| Hosted service openings | 15 | `d3773a44ceba57da2e0e5e160cbb09d81a3801629635084c07a4a9e6fb4bd206` |
| Hosted next descriptor | 75 | `2649cb89baad353bb1af36ae04dbdfdc5611e9b5aabcfb975a79022413a71d86` |

## Coverage and diagnostics

[#213](https://github.com/NadOby/shear/issues/213) gains one real
compiler-rebuild staging admission through the retained LLVM entry.
Coverage remains one integrated descriptor out of 948. The manifest
contains 50 conditionals.

[#214](https://github.com/NadOby/shear/issues/214) gains a pre-native
binding refusal at `lower_op/0.75` with its version, expected and
observed artifact identity and restoration action. A separate LLVM mutant
ran and decoded with both typed successors swapped, then failed semantic
comparison before artifact construction. The stale attempt created no
producer or transport. Restoring both bindings recovered the same
invocation evidence and artifact identity in fresh staging. Publication,
activation, process and hold checks ran around all attempts. Compiler
supplier details are available in the opt-in report.

## Next dependency

The next invocation was `child/0.1`, `eq child/0.2 child/0.3`.
The native gate reported `no admitted LLVM translation for eq`.
Independent hosted G1 returned `EVAL child/0.2; EVAL child/0.3; EQ; END`
and opened 75 suppliers in report order. There are 49 equality descriptors
in the manifest. The milestone 3 discriminator for a follow-up is to
extend the actual traversal through this equality dependency with the
same ordered oracle, exact retained admission and refusal/retry evidence.

Remaining host work includes seed lowering, canonical graph and descriptor
services, checked native translation and LLVM tools, the admitted hosted
`child` helper, process transport, decoding, admission and diagnostics.
The rebuild still requires coverage of the remaining manifest. #194 stays
deferred and #181 still requires whole-entry evidence.
