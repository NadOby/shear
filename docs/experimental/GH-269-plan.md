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
Match seven ordered typed EVAL rows, MKTUPLE 7 and END. Compare all
265 ordered openings to independent hosted execution, including entity,
version, owner, artifact identity and chunk representation. Construction
and admission use the decoded chunk by identity, bound to generation 2
and producer generation 1.

Exercise insufficient checked capacity on that same ordinary traversal.
Require refusal at ordinal 206 before preparing or launching its native
producer. Give the descriptor, version, required eight slots, available
six slots and a recovery action. Match the first 206 admitted artifacts,
exact typed chunks, openings and 412 production and admission events
to the clean prefix. Check released staging resources, unchanged retained
bindings and unchanged active state. Restore capacity and require a fresh
candidate and fresh producers to replay the same artifacts, exact
chunks, openings, events and stopping boundary.

Seed one targeted input transport fault in the eight-slot profile to
show that the oracle detects lost or misordered fields beyond slot six.
Require refusal before artifact construction or admission for that
descriptor, a matching prefix and fresh recovery.

A positive result admits ordinal 206 and either measures the next
unsupported descriptor and its immediate prerequisite or completes
the traversal. A clean checked refusal at ordinal 206 is a negative
result for the candidate. Missing independent observations or native
tooling leave the result inconclusive. Keep G2 unpublished and inactive.
C11 expansion and permanent ABI, heap policy, syntax, semantics and
backend decisions are outside the experiment.

Independent Review verifies real traversal, capacity and field checks,
provenance, failure ordering, exact recovery, unchanged prior profiles
and the measured next dependency. Record coverage evidence for #213
and diagnostic evidence for #214.
