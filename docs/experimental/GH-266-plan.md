# GH-266 checked canonical empty tuple acceptance

Base `b25144633b73ab1b4c97372e55c41f2f80a674bb` already stages 62 of 948
descriptors in the [GH-263 replay](GH-263.md). Use ordinary
`rebuild_through(2)` with the retained G1 LLVM producer and an independent
hosted observer under [D3–D5](../roadmap.md#decision-d3-hosted-execution-route).

Run `python3 -B -m tests.compiler_checked_empty_tuple_acceptance --report`.
At ordinal 62, require the pinned `lower_op/0.120` descriptor to produce
the recursively exact canonical empty tuple `LIT` and `END` after the
producer exits and the stream closes. Match all 46 ordered supplier
openings to the hosted observer. Pass the decoded chunk by identity to
construction and staging, with the established provenance checks.

Reuse the 80-byte `T` field with count zero and zero padding, gated by
an opt-in extension of the six-slot checked structured profile. Verify
native input and receiver refusal for malformed markers, count, padding,
and incorrect placement. Native input refusal must precede openings and
result output. Preserve frozen GH-257, GH-260, GH-261 and GH-263 replays.

Emit a valid singleton containing `END` at ordinal 62 as the wrong
native result. Require the exact differing payload path, ordinal,
descriptor, version and corrective action. Refuse before construction
or staging, preserving the 62-artifact prefix and 124 matching trace
events. Retained bindings, seed and active runtime must survive.
Restore the producer and repeat with fresh resources, matching
artifacts, recursive types, openings, events and traversal boundary.

Continue to the next measured gap or traversal completion. Keep G2
unpublished and inactive and preserve lifetime, contract and effect
boundaries. Record evidence for #213 and #214 within this slice.
