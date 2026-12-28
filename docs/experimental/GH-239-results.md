# GH-239 · Linked native compiler entry result

The [frozen Plan](GH-239.md) exercises the actual G1 compiler entry for
`gh66_target/0.6`. From the repository root with Python 3.14 and Linux LLVM
tools, run:

```sh
python3 -B -m tests.compiler_entry_acceptance
python3 -B -m experiments.compiler_entry
```

The second command prints the admitted supplier identities, native image
digests, ordered helper bindings, and the refusal and recovery. The
[GH-238 root probe](GH-238-results.md#first-compiler-entry-boundary)
reproduces the linked call and local binding before native translation.

## Observation

The complete two-part descriptor crosses into LLVM. The entry projects
`d[0]` and passes it and mode `1` to `lower_op`. The latter binds
`op` by projecting `e[0]`. It calls the native `upper` specialization,
then takes the supported branch and invokes the admitted hosted `child`
with `.7` and `.8` in order, both in node mode. The helper resolves
`child/0.0, .1, .2, .3, .6` for each call. LLVM copies both results
and each other field into bounded output, carrying row arity and
scalar tags for strings and symbolic entity IDs.

The producer overwrites its descriptor and native output buffers after
copying the bytes to the process transport. The receiver waits for process
exit and closes its transport before it returns the generically decoded
chunk from the experimental compiler hook. Independent hosted G1
production runs on a separate prepared session. All instructions and
their typed operands agree:

```text
EVAL EntityID("gh66_target/0.7")
INT "add"
EVAL EntityID("gh66_target/0.8")
INT "add"
ADD
END
```

The ordinary `HostedTarget._produce` records this invocation's decoded
chunk. Ordinary admission retains that exact object, with artifact ID
`dd68e91ad9d350851b4045d5441629ec3d3c31bb493bbcb976f57d4d35f1b935`.
Reopening through the owning version resolves the retained chunk and
both admitted child chunks. The translator checks each used instruction
sequence including the binding checks and continuations. It verifies
the admitted roots against the pinned graph definitions and checks
the fresh callee's parameters before representing the local bindings
as LLVM SSA values.

## Failure and recovery

The separately verified child-index mutant places `.8` at `$[0][1]`
and `.7` at `$[2][1]`. The differential harness rejects it before
production evidence or admission. The discriminator compares ordered
symbolic operands even though addition is commutative.

Substituting the still-valid admitted `child/0.0` record at the
`lower_op/0.0` binding yields a host admission refusal at
`pre-native-binding`. The diagnostic identifies owner, node version,
expected and observed artifact identities, and restoration of the
binding. The launch count and completed native observations stay fixed.
Pre/post snapshots around the injection and refusal include active and
loaded versions, cells, holds, admission validity, records and chunk
bindings, and outstanding production evidence. Only the deliberate
injection changes these snapshots. Restoring the original binding
permits the same prepared sessions and loaded image to reproduce the
full chunk, dependency sequence, child resolutions and artifact ID.
The transport, process and compiler-helper failure classes have separate
paths.

## Boundary and next dependency

Each prepared session uses 948 declared seed host lowerings and 948
admitted G1 artifacts. The replay verifies the manifest inventory and
forbids ordinary host lowering after preparation. Host work includes
parsing and graph construction, runtime identity and version services,
descriptor formation, the bounded translation and LLVM tooling,
execution services for the admitted child helper, the Linux fork and
transport, generic decoding, admission and diagnostics.

This covers the first linked compiler entry prerequisite for milestone 2.
The warranted next discriminator is a scoped clean-checkout build
through this entry, with inventory of other required compiler paths.
That dependency remains proposed. The witness is limited to this
descriptor, admitted shape and Linux experiment. See [#213][coverage]
for route coverage and [#214][diagnostics] for actionable diagnostics.
The snapshot checks concern these attempts and their scoped cleanup.

[coverage]: https://github.com/NadOby/shear/issues/213
[diagnostics]: https://github.com/NadOby/shear/issues/214
