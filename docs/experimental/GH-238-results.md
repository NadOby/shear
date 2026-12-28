# GH-238 · Shared admitted LLVM corpus replay

Replay the [frozen Plan](GH-238.md) from the repository root on x86-64
Linux. The witness used CPython 3.14.10 and LLVM/Clang 23.1.7. It needs
`llvm-as`, `opt`, `llc`, `llvm-readobj` and `clang` on PATH.

```sh
python3 -B -m tests.corpus_native_acceptance
python3 -B -m tests.a3_native_acceptance
python3 -B -m experiments.corpus_native > /tmp/shear-238-evidence.log
```

A3 and all three unchanged `max_of_two` cases agree exactly with
separate G1-hosted runs under forbidden ordinary host lowering. A3
preserves the nested quote, the integer `9223372036854775808` and the
Boolean `False`. The corpus cases `(3, 5)`, `(5, 3)` and `(-2, -7)`
return `5`, `5` and `-2` through one executable, taking the true,
false and false destinations. The independently built signed-comparison
mutants yield `True` at A3 result position `$[2]` for `(7,)` and
`3` at `$` for corpus input `(3, 5)`.

## Provenance and bounds

The seed manifest and original G1 compiler state are unchanged. The
witness records seed lowering and admission, G1 production and admission,
and the target, emitter and both compiler inventories per translation,
including generation-zero seed admissions. The two emitter sessions
execute the same `corpus_emit_signed_lt/0.0` version on A3 node .9 and
corpus node .1. The SHEAR function checks each ordered guarded comparison
and its operand node bindings before its descriptor is accepted. It
supplies the signed i128 opcode and operands for the common LLVM
instruction. A3 consumes the comparison in its structured output. In the
corpus case an admitted root emitter checks the intact ordered branch
chunk and supplies dispatch and the join. The two destination emitters
supply reads from their declared argument slots. This is branch evidence
for the tracked topology, within the boundary discussed in #181.

The CLI reports the source artifact and supplying emitter artifact for
each ordered fragment, with the emitter dependencies observed at actual
chunk opening. Assembly, LLVM verification, object generation, linking
and invocation check the inventory and build digests. Both target and
emitter inventories retain their compiler inventories. Resolved chunks
and artifact identities are checked before entry. The hosted seed uses
the [declared manifest](../../shear/hosted_bootstrap/manifest.json);
Python still loads and canonicalizes the graphs, manages versions and
cells, prepares descriptors, handles structural admission, runs the
hosted machine, assembles fragment text, orchestrates tools and owns
diagnostics and decoding. The fixed C driver parses signed i64 inputs
and transports results. The LLVM kernel uses signed i128 arithmetic
and no native calls or dynamic allocations.

The admitted graphs have maximum evaluation depths of four and three
nodes, respectively. Stack metadata from the linked kernel object and
Clang's static driver frame report, plus the red zone and return-address
allowance, give 624 bytes for the experiment frames on both builds under
the 1 KiB check. Startup and libc frames remain toolchain services.
The driver has two 128-byte buffers with one guard byte on each side.
The result envelope carries one branch byte and at most 128 encoded
bytes. On success the receiver decodes its own stdout bytes after the
producer exits, following [GH-209](GH-209.md) and [GH-218](GH-218.md).
The executable and build intermediates live in a scoped build directory.
Each invocation waits for its one subprocess, closes its pipe and
releases its temporary directory and holds.

## Refusal and recovery

At capacity 16 the corpus driver reports that input `(3, 5)` needs
17 bytes and the destination and guards are intact. The scratch output
does not become an accepted result. After linking, substituting the
original admitted .5 artifact at binding .4 fails before native entry.
The diagnostic identifies both nodes and their original admitted
artifact IDs. Restore the .4 artifact, then retry `(3, 5)` on the same
executable. Both failures recover `5` with the original target and emitter
sessions, and the snapshots match the prepared baseline across failures
and retries. The witnesses distinguish result capacity from an admission
refusal and from native tool or process failure. They exercise neither
activation nor external-effect rollback. See [GH-210](GH-210.md),
[GH-211](GH-211.md), [#57](../activation_model.md#4-mutable-cell-content),
[#213](https://github.com/NadOby/shear/issues/213) and
[#214](https://github.com/NadOby/shear/issues/214).

## First compiler-entry boundary

Inspect the actual admitted G1 nodes in the unchanged compiler:

```sh
python3 -B - <<'PY'
from experiments import a3

compiler = a3.inventory(a3.fresh(), compiler=True)
roots = {
    artifact.entity.value: a3.descriptor(artifact.chunk)
    for _, artifact in compiler.records
    if artifact.entity.value in {"compile_node/0.0", "lower_op/0.0"}
}
assert roots["compile_node/0.0"] == (
    ("EVAL", "compile_node/0.1"), ("EVAL", "compile_node/0.4"),
    ("CALL", "lower_op", 2), ("END",),
)
assert roots["lower_op/0.0"] == (
    ("LETCHECK", "op"), ("EVAL", "lower_op/0.1"),
    ("LETBIND", "op", "lower_op/0.4"), ("END",),
)
print(roots)
PY
```

The first entry dependency is the linked `compile_node` call to
`lower_op`, including descriptor evaluation and the callee's local
binding. The corpus fragment vocabulary cannot represent this entry.
[GH-208](GH-208-results.md) covers the hosted linked-call lifetime, and
[GH-218](GH-218.md) covers a narrower native arithmetic call and escaping
result. As a proposed P0 milestone 2 dependency, replay one actual
compiler-entry descriptor through the linked path and admit the complete
returned chunk after the producer exits. A hosted/native whole-chunk
comparison and a stale-binding refusal with exact retry distinguish that
dependency from further corpus-only lowering.
