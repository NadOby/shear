# GH-249 · Retained LLVM argument admission

The [frozen Plan](GH-249.md) adds a checked translation of the admitted
argument return expression from G1. The descriptor carries the argument
name in the existing bounded operand transport. The retained executable
reads that string from slot 1 and emits it with the instruction literals
from the admitted compiler chunks. The generic decoder runs after the
producer exits successfully and its transport closes.

Replay on Linux with Python 3.14 and Clang using
`python3 -B -m tests.compiler_argument_acceptance --report`. The report
prints each supplier's entity, version, owner, artifact ID and typed chunk
representation in opening order. The graph, manifest and declared seed
match the GH-248 baseline.

## Ordinary G2 staging and separate replay

The ordinary rebuild admits three contiguous descriptors into one fresh
staging set. The artifact constructor and staging consume the exact
decoded objects with G1 provenance and the requested node/version binding.

| Ordinal (zero-based) | Entity | Kind | Artifact ID |
| --- | --- | --- | --- |
| 0 | child/0.0 | if | `8d51b60bb6264e0af2e74387585da9ec9c3896bb5f2d8d5be142d7f88f2ec2ff` |
| 1 | child/0.1 | eq | `618c3fd32dd285995ebc678354438cd3b42f626882f0573164d064818289b814` |
| 2 | child/0.2 | arg | `ccbc3372dd3eeb09a2e1ed139b7eb707fff4d14fa045c4ca74118cb4edfad5d5` |

For child/0.2, version
`24d22a382b414cd71426e574b0d1883138cceccbb4c720c2445dcdc15b70fa13`,
both LLVM and independently hosted G1 produce `ARG "mode"; END`.
All 50 ordered hosted supplier records match the checked translation
reads. No hosted child service is called. The two earlier admissions
retain their ordered child services and match their independent hosted
results. The retained argument executable also produces `ARG "x"; END`
for child/0.5 in a separate replay, matching its independently hosted
result and all 50 supplier records. Both argument supplier tuples have
SHA-256 `95241f90b7c90add459e75b825e32c90f42f059315a5cb4cb20600b93be78486`
over their Python representation.

For [#213](https://github.com/NadOby/shear/issues/213), the manifest has 948
descriptors, including 50 conditionals, 49 equalities and 195 arguments.
The ordinary admitted prefix covers one of each. The single separate
argument replay measures reuse with a second operand.

## Failure and recovery

For [#214](https://github.com/NadOby/shear/issues/214), the operand mutant
reads slot 0. It exits, closes its transport and decodes `ARG "arg"; END`.
The differential check identifies child/0.2 and the difference at
`$[0][1]` (expected `mode`, observed `arg`) before constructing its
artifact.

Injecting the admitted lower_op/0.35 artifact and chunk at lower_op/0.36
after the first two admissions causes a pre-native-binding refusal before
launch or transport creation for child/0.2. The diagnostic identifies
lower_op/0.36, its owner and version, both artifact IDs, and instructs the
caller to restore both bindings and retry. Both attempts preserve published
sets, reports, active generation, productions, cells and retained holds.
No producer, open transport or failed staging survives. Fresh ordinary
staging after restoration reproduces the original admitted artifact IDs,
typed chunks, ordered suppliers, trace and refusal.

## Next dependency

The next request is ordinal 3 (zero-based) in canonical state
`f8af019d219572f3c2115e4524bb03bc81435924c46e77e1b7146add93bc7b6c`.
It is child/0.3, owner child, version
`dc182bd7eefdd0237c4bcef432dd41ee460d4179beb6318da12c6dcf936afea9`,
with kind and operands `("lit", 0)`. Checked LLVM translation refuses it
with `no admitted LLVM translation for lit`. Independent hosted G1
returns the typed chunk `(("LIT", 0), ("END",))`.

The complete 46-record hosted supplier tuple is printed by the replay
and has SHA-256
`6929a0d9a1a226d5c88cd5152109f188d9450d8cf555154462a5c038a68233a4`
over its Python representation. The ordered entity keys below refer to
the admitted G1 inventory of the pinned graph and seed. Each range is
inclusive and expands in ascending order.

```text
compile_node/0.0–0.4
lower_op/0.0–0.6
upper/0.0–0.3, upper/0.5–0.8, upper/0.10–0.13,
upper/0.15–0.18, upper/0.20
lower_op/0.7–0.23
```

The measured gap is a checked literal return path with typed operand
and result transport. The next Milestone 3 discriminator is a retained
G1 producer of this exact typed chunk, independently compared and
admitted in the same ordinary traversal after the three established
admissions. The zero witness alone cannot establish general literal
coverage. This is a proposed dependency on the current evidence.

Residual host services include the declared seed and canonical graph,
descriptor construction, identity and provenance verification, checked
translation and the LLVM toolchain, retained lifetimes, subprocess
transport, generic decoding, artifact construction and structural
admission, and hosted child execution for the first two descriptors.
Independent hosted G1 remains the differential oracle for the replay.
G2 remains unpublished at the measured boundary.
