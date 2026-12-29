# GH-263 checked structured canonical literals

Milestone 3 asks whether ordinary G2 staging can carry a structured canonical
literal through the retained G1 LLVM producer. At base
`2f79497785ea6174ddda961b985f21e68ee0bd69`, the frozen GH-261 replay stages
43 of 948 descriptors. Read-only hosted comparison confirms ordinal 43,
`lower_op/0.103`, returns a canonical singleton tuple containing `"END"`
in a LIT instruction followed by END, with 46 ordered supplier openings.

[D4 and D5](../roadmap.md#decision-d4-hosted-bootstrap-workload-and-boundary)
govern producer attribution and admission. The
[hosted literal contract](../hosted_bootstrap.md#3-provisional-integration-choices)
preserves canonical operands provisionally. The
[lifetime principles](../language_principles.md#lifetime-and-deployment)
govern ownership. Retain the G1 artifacts and version-bound supplier
bindings during compilation. Decode an independently owned immutable
value after producer exit and transport closure. Pass the decoded chunk
itself to artifact construction and admission.

The experimental six-slot profile extends checked None with one bounded
shape. An exact canonical tuple node with one nonempty ASCII string is
encoded in operand slot 1 of a two-field lit descriptor. Its 80 bytes
contain T, count 1, S, byte length 1–76, string bytes 1–127, and zero
padding. LLVM validates and copies the field while following retained
instructions. Python validates the returned field independently and
decodes it only as a LIT operand. Encoding and producer specialization
are independent of the string value and descriptor identity.

## Acceptance

Run `python3 -B -m tests.compiler_checked_structured_literal_acceptance --report`.
The ordinary staging traversal starts at zero over the 948-descriptor
manifest. Pin ordinal 43 by identity, including owner and version, and
inspect its six packed operand slots and four identity fields. Require
at least 44 contiguous admissions, with the first 43 preserved. Compare
exact recursive types and data with an explicit LIT/END witness and an
independent hosted session. Match all 46 five-field supplier openings in
order. Prove artifact identity, version-bound admission and retained
contents after producer exit, stream closure and staging disposal.

Reject plain tuples and malformed canonical shapes in descriptor encoding.
Reject invalid markers, count, element tag, length, ASCII bytes and
padding in both LLVM input and Python result decoding before those
fields can be used. Reject structured output outside a two-field LIT.

Inject a valid structured mutation in the native result at ordinal 43
by changing the final element byte from D to X. The independent comparator
must report exactly `("$[0][1][2][0]", "END", "ENX")`, with descriptor
identity and the action “restore the checked LLVM producer, then retry”.
Require unchanged prior admissions and events, 46 ordered openings at
the focus, refusal before artifact construction, cleanup and unchanged
runtime and published state. Fresh traversal must reproduce the clean
boundary, artifact IDs, recursively typed results, openings and events,
with fresh artifacts and decoded chunks.

Stop at the first unsupported descriptor in actual contiguous traversal.
Ordinal 62 (`lower_op/0.120`, canonical empty tuple) is the predicted
boundary. Report its identity, checked refusal and recovery action,
hosted chunk and ordered suppliers. A deterministic failure of a required
validation, provenance, lifetime or recovery check is a bounded negative
result. Missing tools or comparison evidence make the result inconclusive.

Independent review must verify retained provenance, exact typed comparison,
fail-closed validation and recovery on the pinned head. Preserve frozen
GH-257, GH-260 and GH-261 replays and their acceptance thresholds. G2
publication and activation, C11 expansion, new host lowering, unrelated
descriptors and permanent ABI, heap, language or backend choices are
outside the experiment.
