# GH-235 A3 native replay

The [frozen Plan](GH-235.md) defines the identities and terminal checks.
Replay from the repository root with Python 3.14 and the
[LLVM tools](GH-205.md) on x86-64 Linux.

```sh
python3 -B -m experiments.a3
python3 -B -m tests.a3_native_acceptance
python3 -m experiments.build_probe
python3 -m experiments.lower_return
```

The two A3 preparations independently reconstruct the GH-234 target
and seed. Hosted execution uses the existing admitted machine. A
separate G1-admitted SHEAR emitter checks the 14 target instruction
records and composes LLVM fragments in the frozen evaluation order.
The fragments specialize the exact topology, integer guards, literal
payloads, and quote template. The quote writer fuses hole evaluation
with writes to the corresponding output slots, preserving the nested
unquote as literal syntax. The driver supplies the argument and I/O.

LLVM computes both sums at signed width 128 and compares the second
sum with zero. Its output distinguishes tuples, UTF-8 strings,
little-endian signed integers and Booleans. The receiver decodes the
stdout bytes after the producer exits and the build directory is
removed. The negative decoder checks cover truncation, surplus data,
bad tags, bad Boolean values and a truncated string.

The replay compares the entire native result against both the hosted
result and the frozen literal. Its mutation uses wrapping i64 addition
and sign extension at both sites and changes the integer to
`-9223372036854775808` and the Boolean to `True`, preserving the quote.
Both modules use the same verified build and transport.

The attempt inventory holds the target, emitter and each compiler's
loaded version through use. The CLI reports domain, state, owner, node,
version, producer, generation, reuse status and artifact ID. The
module provenance digest covers the IR, states and complete admitted
inventories. Immediately before execution, the witness rechecks
admission identity and resolved chunk identity, and verifies the built
executable and source identities. A genuine non-root artifact injected
under the root binding after linking is rejected at
`pre-native-binding`. The diagnostic identifies the node and both
artifact IDs. The refusal starts no native process. The temporary
directory and holds unwind, and the same session restores the single
binding and repeats execution with the original inventory and result.

The declared seed inventory remains
[`manifest.json`](../../shear/hosted_bootstrap/manifest.json). Host
services still include graph loading and canonicalization, version and
cell management, seed lowering, descriptor conversion, structural
admission, resolution and hosted instruction execution. Python also
supplies instruction descriptor extraction, emitted text assembly,
build orchestration, temporary files, diagnostics, decoding and
comparison. LLVM tools produce the executable and the C driver supplies
bounded storage and stdout. The subprocess lifetime covers native code
and producer storage. The replay does not claim rollback of file or
external effects.

The experiment specializes one unchanged case with fixed output slots.
It leaves general lowering, arbitrary-width integers and a broader
transport or storage policy open. The next Milestone 2 dependency is
native parity over a growing unchanged corpus.
