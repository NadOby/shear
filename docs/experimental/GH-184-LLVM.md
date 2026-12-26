# GH-184 direct LLVM experiment

## Preimplementation contract

Can the two frozen [GH-137](GH-137-NATIVE.md) revisions run as standalone
Linux executables with direct admitted LLVM emission and preserve the C11
checks through GH-179? The baseline is `7ef7e07`. The experiment files are
unchanged at `875a669`. Keep the C11 emitter, driver and verifier intact.
Under [D3](../roadmap.md#decision-d3-hosted-execution-route), the graph
remains authoritative. This offline experiment neither activates native
artifacts nor establishes a permanent ABI, performance result or wider subset.

First reproduce the control by compiling the unchanged generated C11 with
Clang to textual LLVM IR. Exercise assembly, verification, object generation,
link and execution. The LLVM 23.1.7 pilot informs this sequence only.
Record independent review of this contract before implementing.

### Direct path

* Python prepares fresh hosted sessions and retains the exact frozen graph,
  registry and full-chunk checks of `native.translate`. It traverses all ten
  nodes, strips END after validation, converts IDs to names and supplies
  independent expected edge and condition names. Keep the four admitted
  function signatures and argument ordering from `native.prepare_emitter`.
* SHEAR checks the tails (ENDS), resolves both ordered operands and guards
  (EMIT and CONDITIONAL), and resolves the ordered branch and dependency
  (PLAN). EMIT returns LLVM text fragments for the actual i64 addition with
  the resolved literal. CONDITIONAL returns LLVM fragments for signed
  `icmp slt`, conditional `br` and both successors selected by the plan.
  Only the call block calls offset and returns its result. Identity returns
  the input. Preserve invalid replies and alternate order in isolated probes.
* Python checks exact replies against the frozen subset and joins the
  returned fragments into LLVM function scaffolding. Inspect the data flow
  from admitted replies into the compiled module during review. No C input,
  parsing C tokens, host lowering, or substituting expected answers on this
  path. LLVM handles runtime tag rejection before the signed comparison.
* Use an experiment-local Linux ABI with `i64 @entry(i64 %boolean, i64 %x)`
  and internal `i64 @offset(i64 %y)`. The separate C I/O object parses the
  existing CLI grammar, passes the tag and payload, and prints the result.
  The LLVM error block calls a nonreturning driver reporter `void @wrong_kind()` for the fixed
  diagnostic and status 1. No SHEAR test, call selection or arithmetic in C.
* After translation, stage files privately. Assemble with llvm-as, verify
  with opt's verify pass, lower with llc at O0, and link with Clang. Compile
  the direct driver separately. Publish only after every tool succeeds.

## Frozen assertion matrix

Each row names the corresponding method of `experiments.verify.Native`.
Retain every parameterized case from that method. Change output assertions
only where LLVM syntax or the tool pipeline requires it. For **every** build
rejection below assert the original exception category and matched reason
where specified, zero external commands (including probes), and no destination.
After each mutation group rebuild at the same path and run the original
recovery inputs. Inject mutations at the indicated layer so a host rejection
cannot stand in for an admitted check.

| Row | Baseline | Required evidence |
|---|---|---|
| A | test_revisions, graph and build | Equal keys, only `offset/0.2` changes 7 to 9. Two fresh builds per revision under `no_host_lowering`. Compare repeat source bytes within each route. Inspect actual add immediate, signed test, lazy call and identity return in emitted source. |
| B | test_revisions, language routes | Both ordinary and admitted runs map INT32_MIN, −1, 0, 1, INT32_MAX to (−2147483641 or −2147483639), (6 or 8), 0, 1, INT32_MAX respectively. Both booleans raise LanguageError. Compare exact domain, wrong_kind, ordered expected/int, got/bool, operation/lt, path entry and entry/0.1, and message. Retry −1 after each. |
| C | check_cli and test_revisions | Run by absolute path in an empty directory with empty environment. Compare status and both streams against fixed expectations and across C11, Clang control and direct binaries. Five integers print decimal plus newline with status 0. Each lowercase boolean yields status 1 and exact ERROR on stderr, followed by successful −1. All 12 original malformed lists yield silent status 2 (arity, empty, plus, both spaces, leading zero, negative zero, case, both range violations, 100 nines). All unspecified streams empty. 21 observations per revision, 42 per pair, repeated for repeat builds. |
| D | test_terminators | Verify the sole emitter invocation receives ENDS and ten singleton ENDs. After host checks inject each missing, empty, STOP or overlong END at every position. Retry −1 and 1. |
| E | test_invalid_successors | Rehash the root artifact with missing, reversed, duplicated or unknown targets. Require rejection at entry/0.0 even with valid digest. Retry −1. |
| F | test_binary_instructions | Intercept both operations. Check original slots and individually corrupt both INT guards (empty, BOOL, wrong operation), singleton opcode (empty, swapped, extra, scalar), and each ordered EVAL (all five shapes). Require empty admitted reply and operation-specific build rejection. Retry −1. |
| G | test_invalid_emission, condition | Reject GT and JUMP directly. Check exact valid IR with renamed condition and both descriptor orders. Inject all eight malformed, mismatched or empty condition bindings and five bad operand pairs (reversed EVALs, missing name, duplicate, wrong ARG, wrong literal). |
| H | test_invalid_emission, successors | Probe renamed dependency, both description orders and alternate call placement. Verify reversed conditional emits opposite arms. Check precise False slots for duplicate or unresolved names, unknown callee, four dependency errors and five broken EVAL/CALL splits. Require empty reply for all five malformed BRANCH forms. Replay invalid descriptions and edges through build. |
| I | test_invalid_emission, forged replies | Inject bad offset and truncated conditional replies plus short, reversed, duplicate and unknown plans after successful ENDS. Reject before compilation. Retry −1 after G–I. |
| J | test_unsupported_operand | Reject graph(8). Probe valid y + 9 with renamed reordered descriptors and y + 7 in order, and reject SUB. Replay all five bad pairs as in G for ADD including x and 8, both directly and inside build. Retry graph(9) at −1 for 8. |
| K | test_rejections, admission | Missing or forged untaken entry/0.6, invalidated registry and foreign active version raise AdmissionRejected. Dead MUL raises ValueError. Retry fresh graph(7) at −1 after each. Review active identity, generation 1, exact state IDs, ten resolved artifact identities, integrity, TARGET domain, state, owner, node/version, producer, generation, reuse and canonical typed full chunks. |
| L | test_rejections, tool failure | Extend the cc failure test to every subprocess stage including driver, metadata and control commands. Fail one stage at a time with CalledProcessError, check exact invocation prefix, no later command or publication and successful fresh retry at −1 after each. |

### Additional evidence and stop

Record compiler and emitter state IDs, generation, graph state, all ten node
versions and artifact IDs. Compare common provenance with C11 and identify
the distinct direct emitter. Check manifests against files, including SHA-256
of IR and executable, driver source where applicable, command lines, versions
and target. Inspect IR and disassembly for runtime signed comparison, lazy
branch, actual call and changed immediate. Inspect ELF dependencies for
standalone operation. Binary identity is not required.

Record commands, results, independent review and integration checks. Claim
parity only with evidence for every row. Otherwise isolate the smallest
mismatch, responsible layer and decision needed. Stop at this comparison.
