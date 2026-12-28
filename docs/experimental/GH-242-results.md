# GH-242 · Execution through the retained compiler entry result

Run the [frozen Plan](GH-242.md) from the repository root on x86-64
Linux with Python 3.14 and `llvm-as`, `opt`, `llc` and `clang` on
PATH. The local witness used Python 3.14.10 and LLVM/Clang 23.1.7.

```sh
python3 -B -m tests.compiler_entry_execution_acceptance
python3 -B -m tests.compiler_entry_execution_acceptance --report
```

The second command includes the image and supplier identities, the
bounded refusal and difference records, and the full ordered compiler
dependency trace. The default prints the acceptance outcome and
dependency count.

## Exact execution

The unchanged GH-66 target state is
`a6795a4a9de0953a27f01e89d0ec3f74974fa55d7fa758f11c6cca14601cc010`.
The compiler state is
`f8af019d219572f3c2115e4524bb03bc81435924c46e77e1b7146add93bc7b6c`.
The checked-in
[seed manifest](../../shear/hosted_bootstrap/manifest.json)
has SHA-256 `c46e7f778e7f0a40dc2deefb5a218054cb895ce61cf40efb83992bbc50fbceab`.
Each session prepares 948 declared seed host lowerings and 948
G1 artifacts. The separate hosted control prepares its own runtimes and
admissions and produces and admits `.6` through hosted G1.

The [GH-239 producer](GH-239-results.md) exits and closes its transport
before generic decoding. Ordinary admission replaces the original
hosted chunk for `gh66_target/0.6` with that invocation's decoded
object. The actual hosted machine opens `.0` through `.13` once each
under the owning target version. Its `.6` opening returns the retained
native-produced object, and the `.7` and `.8` openings return their own
admitted chunks. The other thirteen target chunks come from hosted G1.
Compilation and host lowering are guarded during execution.

Both native-produced runs match the separate hosted control on ordered
openings and artifact contents and provenance. The recursively typed
result is `(("quote", (7, ("unquote", ("arg", "x")))), 9223372036854775808, False)`.
Active and loaded versions, canonical states, holds, cells, admissions
and production handles agree across sessions and stay fixed across each
execution. The observed executions return normally, with activation
guarded and empty stdout and stderr. The witness concerns this case's
effects. See [GH-211](GH-211.md) for the broader host effect boundary.

## Refusal and recovery

The native child-index mutant changes both ordered `EVAL` operands
before production evidence is created. The chunk comparison catches the
swap even though integer addition is commutative. The deliberate stale
binding at `lower_op/0.0` yields a host admission refusal at
`pre-native-binding`. It identifies the owner and version and the
expected and observed artifact identities, and says to restore the
binding. The refusal precedes a producer launch. The mutant and stale
attempts both precede target execution. Admission membership, record
and chunk identity, activation state and holds stay fixed around each
refusal apart from the deliberate temporary injection.

Restoring the original binding on the same sessions permits an exact
retry with the same loaded image, descriptor and argument. The retry
machine opening consumes its own decoded object. Three producer launches
yield two integrated target runs and one rejected mutant. There is one
separate hosted control run. Producer transports close, child processes
exit, the temporary build directory is removed, production handles and
holds are cleared, and scoped substitutions are restored. The producer's
existing distinct language, admission and tool failure paths are
documented in [GH-239](GH-239-results.md).

## Compiler rebuild dependency

The witness enumerates the 948 G2 input descriptors using the manifest
order of [the actual rebuild loop](../../shear/hosted_bootstrap/generations.py).
All 948 are outside the target-specific entry gate. The first is the
`if` descriptor of `child/0.0`, owned by `child`, with children
`child/0.1`, `child/0.4`, `child/0.6`. Hosted G1 produces this chunk
through 87 observed compiler openings:

```text
EVAL EntityID("child/0.1")
BRANCH EntityID("child/0.4") EntityID("child/0.6")
END
```

The narrow milestone 3 prerequisite is to exercise actual `if` lowering
for this first manifest descriptor and compare its full ordered output
and observed dependency bindings with this hosted control. Relaxing the
target descriptor gate alone cannot supply the missing lowering path.
The manifest kind counts and ordered opening trace are reproducible via
`--report`.

Remaining host work includes seed lowering, parsing and graph
construction, runtime identity and version services, descriptors,
bounded native translation and LLVM tools, the admitted hosted
`child` service, Linux process transport and generic decoding,
ordinary admission, hosted target execution and failure reporting.
This evidence advances milestone 2 on one existing case. The next
dependency is proposed. #194 remains deferred and #181 still requires
whole-entry evidence.

## Coverage and diagnostics

For [#213](https://github.com/NadOby/shear/issues/213), this adds the
LLVM producer → ordinary admission → hosted target execution route on
one GH-66 input, with actual object consumption after producer exit.
For [#214](https://github.com/NadOby/shear/issues/214), the integrated
stale refusal exposes the failed boundary, affected version, artifact
identities and recovery step. The diagnostic report is opt-in. The same
refusal and retry assertions run in both modes.
