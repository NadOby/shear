# GH-269 Checked retained LLVM input capacity

The [GH-268 replay](GH-268.md) establishes the baseline at
`84cbc00e23d352c77c20e4f443d4c79a3caa8cff`. Ordinary
`rebuild_through(2)` admits 206 of 948 descriptors using the retained LLVM
G1 producer. Can a reusable checked eight-slot input carry the first
refused descriptor through that traversal?

Use a provisional opt-in eight-slot profile over the existing checked
result profile. Carry capacity consistently through the pre-launch
check, ordered encoding and padding, native slot layout and reads, and
any specialization cache key whose inputs can vary within a run.
Keep descriptor identity and version binding and the existing result
and trace envelope limits. Apply [D3 and D4](../roadmap.md#decision-d3-hosted-execution-route)
to each produced artifact. Retain the independent hosted execution
oracle, prior profiles, frozen acceptance and goldens.

Require admission at ordinal 206 for `lower_op/0.250`, owner `lower_op`,
version `cf29425a61ff261a029e9a044ef3b1894b8d6e547969469790e8c754576cc5ad`.
Match the seven ordered typed EVAL rows, MKTUPLE 7 and END frozen in
[executable acceptance](../../tests/compiler_checked_input_transport_acceptance.py). Compare all
265 ordered openings to independent hosted execution, including entity,
version, owner, artifact identity and chunk representation. Construction
and admission use the decoded chunk by identity, bound to generation 2
and producer generation 1.

Run the insufficient-capacity attempt with the actual six-slot profile.
Require refusal at ordinal 206 before entering preparation, even on a
cache hit, or launching its native producer. Give the descriptor,
version, required eight slots, available six slots and a recovery action.

In the eight-slot profile, swap encoded operand indices 6 and 7 only on
ordinal 206, with the opcode at index zero. Preserve the descriptor,
identity suffix, specialization shape and independent hosted oracle.
Require native execution and decoding to succeed and record both
reversed EVAL operands and their mismatch paths before construction.
Compare the complete opening sequence with the hosted oracle using
`a3.exact` even on the seeded swap.

Exclude preflight from attempt counts. The six-slot refusal must have
206 preparations, launches, decodes, constructions and admissions,
with 412 events. The swap must have 207 preparations, launches and
decodes, 206 constructions and admissions, and 412 events. Compare both
prefixes against the clean traversal by artifact ID, exact typed chunk,
ordered openings and events.

After each failure require a separate clean recovery with distinct
candidate and producer objects. Check released candidate weak references,
closed transports and no surviving producer children. Require unchanged
retained artifact and chunk identities, generation sets, reports,
production bindings and active state. Require fresh artifact and chunk
objects and exact replay of IDs, chunks, ordered openings, events and
stopping boundary. Correctly keyed compiled images may be reused.

A positive result admits ordinal 206 and either measures the next
unsupported descriptor and its immediate prerequisite or observes all
948 admissions and 1,896 staging events. On traversal completion, a
witness-only stop after the final ADMIT must precede assignment to
`_sets[2]` and preserve reports and activation state. A clean checked refusal at ordinal 206 is a negative
result for the candidate. Missing independent observations or native
tooling leave the result inconclusive. Keep G2 unpublished and inactive.
C11 expansion and permanent ABI, heap policy, syntax, semantics and
backend decisions are outside the experiment.

Independent Review verifies real traversal, capacity and field checks,
provenance, failure ordering, exact recovery, unchanged prior profiles
and the measured next dependency. Record coverage evidence for #213
and diagnostic evidence for #214.
