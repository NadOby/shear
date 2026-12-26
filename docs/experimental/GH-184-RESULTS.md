# Direct LLVM evidence for GH-184

Independent review accepted the [frozen matrix](GH-184-LLVM.md) at
`051644a` before implementation (recorded in `0ca2165`). The reference
files match `7ef7e07`. The system LLVM pilot had already matched all 42
C11 observations via Clang. That established the control pipeline only.

## Reproduction

Run from the root with Python 3.14 and the system tools on PATH. Use a
fresh destination. The experiment is separate from the semantic lanes.

```sh
python3 -m experiments.llvm /tmp/gh184
python3 -m unittest -v experiments.llvm_verify experiments.llvm_negative
for d in /tmp/gh184/*; do
    cat "$d/manifest.json" "$d/program.ll"
    objdump -d "$d/program"
    readelf -d "$d/program"
done
```

Each manifest records the ten node/version and artifact pairs, graph,
generation, compiler, emitter, tool versions, argument vectors, target
and SHA-256 digests. The control builds the unmodified C11 translation.
The direct module gets its addition and branch bodies from admitted
EMIT and CONDITIONAL replies. Python checks the full chunks, exact
replies and provenance, wraps the functions and supplies the tag guard.
Only the direct driver handles CLI conversion and error reporting.
The direct computation never reads the C11 translation.

## Inspection

On x86_64-pc-linux-gnu with Clang and LLVM 23.1.7, both control modules
use signed `icmp slt i64` against zero and branch to a call or identity.
The direct modules reject a nonzero tag before comparing. Only the
negative block calls offset. In both direct executables, `cmp` at
0x11d4 and `jge` at 0x11d8 skip the call at 0x11de to return the saved
input at 0x11e5. The control has the same signed skip at 0x13fa over
the call at 0x1406. The add immediate changes from 7 to 9 at 0x11b3
(direct) and 0x1495 (control). Each ELF lists only libc.so.6 as NEEDED.
These addresses and hashes describe one run, outside the acceptance oracle.

| Build | IR SHA-256 | Executable SHA-256 |
|---|---|---|
| control-7 | `891da23ab7b8e196894101cee62a54da07a029241bb3d90a0958c0dec7ada8a1` | `434cdfb6b9ab7f764e17343d5bd40a24b20514459ac9b63f9ce1d57647f98374` |
| control-9 | `d93abf0f357e666d5fa34010fde6223ee30df368fdfc2de829c5b0b510b74cce` | `17dca654570b0ac900f86c25281705baedd887d6dae245b2dd31a318c2de23dc` |
| direct-7 | `9c563ad77aecdac63f8ed1e44a2ef0b5ec55e9a93ac68f55b49a88a61cc349db` | `0250e01c54d397d15ca7b9f261cbe14bd31d4a4b9554f0596150c5779d93f501` |
| direct-9 | `d20bab0546c1198ceff0a15823645394475fc5f6cafc40ee5fb56658608c865d` | `d1f568c25e14f088ff2831890928c3e2c2a533f4f73b2b66683ed817b1887f3f` |

## Observations by matrix row

* A–C. `Parity.test_revisions` passed. Each repeat used a fresh target
  session under the host lowering prohibition. All three builds agreed
  with the fixed 21 status and stream triples per revision in an empty
  directory and environment. The two language routes matched the five
  integer answers, exact boolean errors and retries. The edit changed
  −1 from 6 to 8 and preserved 0. Source bytes repeated within each
  route. Both LLVM manifests matched the reference graph, compiler,
  generation and ten artifact records, with a distinct direct emitter.
* D–K. All six `Negative` methods passed. The probes distinguish outer
  admission failures from corruptions after validation. The latter
  exercise the admitted terminator, operand, guard, plan and conditional
  checks. Invalid builds reached no command and left the destination
  available for recovery.
* L. `Parity.test_stage_recovery` passed all 20 injected failures.
  For both pipelines, each of the five build commands, four version
  probes and one target query stopped at the failing invocation. Every
  fresh retry at the same path printed 6 for −1. All seven unchanged
  C11 reference tests also passed.

The comparison supports direct admitted emission for these two frozen
graphs through GH-179. The I/O boundary and textual fragments are
experiment-only choices. This resolves the bounded question. Stop here.
The result gives no basis to select a permanent interface, extend the
language or remove the host's full-chunk checks. The separate question
of whole-entry validation remains with [#181](https://github.com/NadOby/shear/issues/181).
