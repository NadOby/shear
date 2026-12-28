# GH-248 · Retained equality in ordinary rebuild staging

Replay with `python3 -B -m tests.compiler_equality_acceptance --report`.
The [frozen Plan](GH-248.md) operates on the original graph and seed
at `f2da888f25a6063d37eeb613b4b44c4e09515b06`. The
[GH-244 profile](GH-244-results.md) still stops at equality.

## Admissions and reuse

Ordinary G2 traversal stages `child/0.0` and `child/0.1` in one fresh
staging set using the post-exit decoded objects. Construction and admission
preserve object identity and G1 provenance. The equality artifact is
`618c3fd32dd285995ebc678354438cd3b42f626882f0573164d064818289b814`.
Its typed chunk is `EVAL child/0.2; EVAL child/0.3; EQ; END`, with
entity operands. Independent hosted G1 produces the same typed chunk.

On the replay toolchain, the intact equality library SHA-256 was
`76162e54c1fdc8b072fcc36bcd393fc78986aa467ce9e8446ab0e4b80da80fb3`.
The same loaded executable compiled `lower_op/0.62` with distinct operands
`lower_op/0.63` and `lower_op/0.64`, matching the independent hosted
chunk and ordered suppliers. This separate replay supports reuse across two
real equality descriptors. Actual staging covers 2 of 948 descriptors,
including 1 of 49 equality descriptors.

| Equality supplier sequence | Count | SHA-256 of report tuple |
|---|---:|---|
| Hosted G1, full order | 75 | `2649cb89baad353bb1af36ae04dbdfdc5611e9b5aabcfb975a79022413a71d86` |
| Checked LLVM translation | 65 | `ab193521567eb36c5af9e467f5a3b7e4faa5cacc9ab10b58d02aa2b08398e5c1` |
| Admitted hosted child services | 10 | `42eff12340795c4235455773aedb1a27cc78a3e03c0f80a211b7030838bc15cd` |

Both node-mode service calls open `child/0.0 → child/0.1 → child/0.2 →
child/0.3 → child/0.6`. The comparison accounts for every opening at
its full sequence position, including repeated suppliers.

## Refusal and exact retry

The swapped library SHA-256 was
`4c7369fce78d10a2ed3fe90ec41cf03b1fe4b13e8925ca36e5100ae3cdc7741f`.
It runs and decodes successfully. Comparison rejects it before equality
artifact construction. Only `$[0][1]` and `$[1][1]` differ, with the
two entity operands exchanged.

After conditional admission, replacing both entries for the equality
supplier `lower_op/0.58` with the admitted `lower_op/0.51` entries
causes `pre-native-binding` refusal before equality launch or transport.
The diagnostic identifies owner `lower_op`, version
`5dce3ff544360f8ed275902369f0f58e8c95799830b19c1b8844d54391eda4c3`,
expected artifact
`caf0ea4456f4c526db5be6be2f98ce827d37f502ec148dbd64bc55d07d85df22`,
observed artifact
`5ddded985b9c855c8ab95dffa17b3d4deb08ba1dd8947b11af0479607eec9576`
and directs restoration of both bindings before retry. The restored
traversal reproduces the original admitted artifact identities, chunks,
supplier records, trace and refusal with fresh staging and decoded objects.

Both failures preserve publication, bound generation, activation, cells
and retained holds. Producers exit and close before decode, transports
close, and failed staging is unreachable after traceback collection.
G2 remains unavailable through the published artifact API.

## Next dependency

Ordinary traversal requests `child/0.2`, version
`24d22a382b414cd71426e574b0d1883138cceccbb4c720c2445dcdc15b70fa13`.
The LLVM gate refuses `arg`. Hosted G1 returns `ARG "mode"; END` and
opens 50 ordered suppliers with report tuple SHA-256
`95241f90b7c90add459e75b825e32c90f42f059315a5cb4cb20600b93be78486`.
This is the next Milestone 3 dependency.

[#213](https://github.com/NadOby/shear/issues/213) gains the route and
coverage evidence above. [#214](https://github.com/NadOby/shear/issues/214)
gains the typed mismatch, authority diagnostic and restoration evidence.
Residual services include the declared seed, canonical graph and descriptor
construction, identity and admission checking, checked LLVM translation
and toolchain, admitted hosted child execution, subprocess transport,
generic decoding, lifetime management and diagnostics.
