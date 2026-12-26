# GH-137 offline native experiment

## Reading this experiment

GH-137 established the [reference behavior](#scope-and-preimplementation-oracle)
and [standalone evidence](#native-evidence). The sections from
[GH-151](#gh-151-expression-emission) through GH-179 record incremental
validation and token emission in admitted SHEAR. Python still checks the
fixed topology and provenance, packages C and runs the toolchain.
Earlier next steps describe their respective revisions.

For the next comparison see the [active roadmap](../roadmap_active.md#native-execution).
Keep both revisions and the negative cases in
[the experiment suite](../../experiments/verify.py) as the reference.

## Scope and preimplementation oracle

The [language gate](../language_baseline.md#completion-gate) covers this
pure fragment. Use a fresh graph with exactly two plain unary functions,
no contracts, captures, state access, edits during execution or grants.
Use normal call depth with room for both frames. In pseudocode

    entry(x) = if lt(x, 0) then offset(x) else x
    offset(y) = add(y, 7)

Edit only the 7 literal to 9, retaining its entity. Assert the semantic
node diff before rebuilding. Accept this typed shape including either
offset constant. Reject other graphs. Use tagged bool and signed 64-bit
integer values. Inputs are signed 32-bit integers or booleans. Every
addition fits even without branch refinement, preserving exact arithmetic.
These bounds restrict the harness and never redefine SHEAR overflow.

| argv token | original stdout | edited stdout |
| --- | --- | --- |
| -2147483648 | -2147483641 | -2147483639 |
| -1 | 6 | 8 |
| 0 | 0 | 0 |
| 1 | 1 | 1 |
| 2147483647 | 2147483647 | 2147483647 |

Success prints one decimal line and exits 0. Both true and false must
fail at entry's first LT operand, LanguageError, language/wrong_kind,
expected int, message ending in “lt operands must be int”. Compare that
projection against a fixed stderr line and exit 1 with empty stdout.
Retry -1 successfully. Independently run ordinary graph execution and
hosted execution against these hand calculations for each revision.
Exactly one token, canonical decimal (no plus, whitespace, leading zero
or negative zero) or lowercase boolean. Reject bad syntax, missing or
extra tokens and both adjacent out-of-range integers before evaluation
(exit 2, empty stdout). Check range before narrowing.

## Build boundary

Use a fresh HostedSession per revision, prepare generation 1 from the
pinned SHEAR compiler and consume its admitted compile_node products.
Bind the requested active version before translation. Resolve every node
including both arms and the callee through the existing version-aware
resolver and match the actual chunk by identity to the session registry.
Check state, owner, node/version and artifact integrity. Never accept a
caller-provided chunk map. Record compiler source digest, generation,
state ID, entity/version and artifact IDs and source and binary digests
outside semantic identity.

Match complete chunks including END, ARG bindings, literal types, ordered
EVAL and INT guards, LT, BRANCH, unary CALL target and ADD. Validate all
edges and reject cycles, extra nodes and malformed sequences before cc.
Generate expressions from decoded operands with fixed internal identifiers,
ordered temporaries and lazy C branches. Prohibit host lowering fallback.
Test missing or invalidated artifacts, forged admission, stale original
against edited state and unsupported MUL behind a constant false guard.
Require no compiler invocation or usable output on validation failure.
Use fresh temporary directories, fail closed on compiler failure and
repeat a clean valid build after each rejection.

## Native evidence

Choose C11 through system cc on Linux x86-64 (local GCC 16.2.1).
Direct ELF emission would add instruction selection, relocations and
ABI handling before testing the translation. Keep this choice local to
the experiment. Trust Python orchestration, graph loader, pinned compiler,
admission, translator, system compiler, linker, loader, libc and OS.
Record exact commands and versions. Build with -std=c11 -O0 -fno-inline
and warnings as errors. Repeat from clean input and compare generated
source and observations. Inspect generated function bodies and objdump
disassembly for runtime comparison, conditional control flow, direct
call and changed immediate addition. Check ELF dependencies with readelf.
Run the binary alone in an empty working directory by absolute path with
empty environment. Require no Python, VM, graph data or answer table.

Keep code outside production. No activation or backend API change.
Python still drives compilation and admission. A next step toward a
SHEAR backend is emitting one validated C expression in SHEAR. Live
replacement would separately need version retention and active call
resolution under B2/B3. Require independent plan review before coding
and result review before publication.

## Reproduction and observations

From the repository root with Python 3.14 and an unused output path, run

    python3 -m experiments.verify -v
    python3 -m experiments.native /tmp/shear-native
    for n in 7 9; do
        dir=/tmp/shear-native/$n
        cat "$dir/manifest.json" "$dir/program.c"
        objdump -d "$dir/program" | sed -n '/<offset>:/,/<main>:/p'
        readelf -d "$dir/program" | grep NEEDED
    done

On x86_64-pc-linux-gnu with GCC 16.2.1 the entry comparison used
cmp and jge around a direct call to offset. In offset the immediate
loaded before add changed from 0x7 to 0x9. Both binaries listed only
libc.so.6. Each manifest names the compiler source StateID, target
StateID and node pairs [VersionID, artifact ID] alongside the build
command and SHA-256 digests. The driver implements the token protocol.
The translator specializes the validated fixed topology, including
eliding redundant integer guards for known constants and the callee
argument already checked by entry. It uses private hosted internals
only within this experiment. Run verification separately on this host
because it requires a C toolchain.

## GH-151 expression emission

After target validation, a separate admitted SHEAR graph receives the
ADD opcode and integer literal. It emits the C tokens for `y.number + 7`
or `y.number + 9`. Unsupported operations yield an empty tuple and
unsupported literals yield a non-text token. The host checks the exact
tokens against the validated operand before joining with spaces. The
manifest includes the emitter StateID. The earlier disassembly describes
GH-137. The new expression allows the immediate directly in the add.

This moves one instruction selection and literal spelling into SHEAR.
Compiling the compiler still needs general graph traversal and emission
for its full operation set. Python still constructs and admits both
graphs, checks provenance and bounds, supplies fixed names, control flow,
types and the driver, and invokes cc. Neither graph gains tool access.

## GH-153 entry conditional

The admitted emitter now also selects a braced conditional for LT,
integer zero and BRANCH. The host checks both successor IDs and the
offset call target against the frozen graph before requesting tokens.
It accepts only the exact conditional for these fixed names and checks
both responses before invoking cc. The boolean error guard remains in C.

This handles one branch shape. Python still traverses the artifacts,
validates provenance, supplies the surrounding functions and driver,
and invokes cc. A compiler that can translate itself would need to
discover successors and emit nested control flow across its operation
set without a host template for each graph.

## GH-155 ordered successors

Python checks the exact BRANCH chunk and passes its two immutable target
strings in operand order to the admitted planner. SHEAR maps each target
to a call or identity operation. Python accepts only the ordered pair
(call, identity) and passes both operations to the admitted conditional
emitter, which selects each return expression independently. The host
still checks the complete token sequence before invoking cc.

## GH-157 successor instructions

Python still walks both arms by fixed index and verifies exact chunks.
It pairs each node name with a tuple of instructions before END,
converting IDs to strings. SHEAR matches each edge to exactly one description and
recognizes ARG x or EVAL entry/0.5 followed by CALL offset 1.
Missing, ambiguous or unsupported matches yield false in that slot,
so the host rejects the plan before cc. Only the two frozen graphs
are supported.

## GH-159 call argument

Python supplies a third description from the validated argument at
fixed index 5. PLAN matches the EVAL operand against that name and
requires exactly ARG x before selecting the call. Matching renamed
references work at the planner boundary only. Python still traverses
the fixed graph, checks every address and instruction, and controls cc.

## GH-161 comparison operands

CONDITIONAL receives both LT EVAL references and two named instruction
descriptions. It requires distinct references resolving to ARG x then
LIT 0 in either description order. A mismatch returns an empty tuple
and stops the build before cc. Only the planner accepts renamed inputs.
Python still traverses and validates the exact graph and chunks, resolves
the offset addition operands, checks emitted tokens and controls cc.

## GH-163 addition operands

EMIT now uses the same reference matching rule as CONDITIONAL. Both
ADD references must be distinct and resolve to ARG y followed by LIT 7
or LIT 9. Either description order works. The matched literal selects
the decimal token. Unsupported pairs return an empty tuple before cc.
Renaming remains confined to planner tests. Python traverses the fixed
graph, validates chunks and provenance, checks the tokens against the
admitted state and controls compilation.

## GH-165 branch condition

CONDITIONAL matches the entry EVAL reference to the name supplied with
the validated LT comparison before emitting tokens. A mismatch or an
absent target (empty name in planner tests) returns an empty tuple.
Consistent renaming works at this boundary. Python still traverses the
fixed graph, validates exact chunks and provenance, supplies the named
comparison and successor plans, checks output tokens and invokes cc.

## GH-167 binary guards

Python passes the two guard instructions from each validated binary
chunk in operand order. EMIT requires two ("INT", "add") descriptors
and CONDITIONAL requires two ("INT", "lt") descriptors. Either missing
(represented by an empty tuple in emitter tests) or incorrect guard
yields no tokens. Python retains exact chunk and provenance checks and
rejects empty output before invoking cc.

## GH-169 binary evaluations

For ADD and LT, Python passes each EVAL instruction as a pair of its
opcode and the referenced ID’s text. EMIT and CONDITIONAL match both
pairs against distinct named operands in either storage order. Missing,
malformed or mismatched instructions yield no tokens. Exact Python
chunk checks still run first.

## GH-171 root condition

Python passes the root instruction in the same pair format. CONDITIONAL
requires exactly ("EVAL", target) for the nonempty comparison name.
A missing or malformed pair, wrong opcode or mismatched name yields no
tokens. Renaming both sides works only at the emitter boundary. Python
still checks the fixed graph and rejects empty output before invoking cc.

## GH-173 chunk terminators

After provenance and exact chunk checks, Python sends the ten actual
trailing instructions in read order to ENDS. This admitted SHEAR
function compares the whole tuple with ten singleton ("END",) tuples.
Only true permits token emission. The experiment removes or corrupts
each position at this boundary because Python already rejects malformed
chunks upstream. Python retains topology, packaging and toolchain control.

## GH-175 call instruction boundaries

PLAN receives each instruction as its own tuple for both successors and
the argument. It requires exactly (("EVAL", dependency), ("CALL", "offset", 1))
for the call. Moving CALL into the EVAL tuple preserves the flattened
items but fails this comparison, as do missing or extra instructions.
Python still checks provenance and fixed topology before packaging the
instructions and rejects an invalid plan before creating output or running cc.

## Binary operation instructions (GH-177)

EMIT and CONDITIONAL receive the complete fifth instruction of each
validated binary chunk. They require exactly `("ADD",)` and `("LT",)`
respectively. Empty tuples, wrong operations, bare opcode strings and
extra operands yield no tokens. Tests inject these after Python's exact
chunk checks and verify rejection before compiler invocation or output,
then retry cleanly. Python retains provenance checks, fixed traversal,
BRANCH decoding, token verification and packaging.

## Ordered branch targets (GH-179)

PLAN now compares the complete instruction with `("BRANCH", then, else)`
before resolving either successor. Python supplies the ordered names from
the fixed topology independently of the instruction. A wrong opcode,
missing or extra operand, reversed edge or unknown target yields an empty
plan. The successor descriptions can still arrive in either order.
Python retains exact chunk and provenance checks, passes the validated
opcode to CONDITIONAL and verifies the plan and tokens before invoking cc.
