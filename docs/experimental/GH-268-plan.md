# GH-268 Checked retained LLVM result extent

At base `01174a660532f1cf9e84a73d912aae7228c751d9`, the
[GH-266 replay](GH-266.md) stages 173 of 948 descriptors. Can the retained
producer and checked receiver admit the 1,061-byte result at ordinal 173
through ordinary `rebuild_through(2)`?

Under [D3–D5](../roadmap.md#decision-d3-hosted-execution-route), use a
provisional opt-in finite result bound that accommodates the observed
extent. Check the bound before launching a specialization that cannot fit,
size the native output allocation consistently, and verify framed extent
before decoding after producer exit and stream closure. Keep result and
trace envelope limits explicit. Preserve the existing profiles, frozen
replays, golden records, retained bindings, lifetimes and effect boundaries.

Run `python3 -B -m tests.compiler_checked_result_transport_acceptance --report`.
At ordinal 173 require `lower_op/0.220` with its pinned version and owner.
Match the recursively exact typed chunk and all 213 ordered openings to
independent hosted execution. Compare opening entity, version, owner,
artifact identity and chunk representation. Require the decoded chunk by
identity at construction and admission, with matching dependency binding,
state, artifact identity, generation 2 and producer generation 1.

Inject a successful producer exit with an invalid result extent at that
ordinal. The checked receiver must refuse before construction and
admission. The diagnostic identifies ordinal, descriptor, version,
transport origin, measured extent, applicable bound or expected extent
and a retry action. Match all 173 earlier artifacts, chunks, openings
and 346 production and admission events to the clean prefix. Confirm
staging releases resources and retained and active state survive. Restore
transport and replay with fresh staging and producer processes. Require
the same artifacts, exact types and chunks, openings, events and boundary.

Positive evidence admits ordinal 173 and identifies the first subsequent
unsupported descriptor and its prerequisite, or reaches traversal
completion. A checked refusal in the unmodified positive run is a
negative result for this candidate capability. Missing independent
observations or unavailable native tooling make the experiment inconclusive.
Stop at the first subsequent unsupported boundary. Record coverage evidence
for #213 and diagnostic and recovery evidence for #214. Keep G2 unpublished
and inactive. Public ABI, heap policy, syntax, semantics, C11 and backend
selection are outside this experiment.

Independent Review verifies real traversal, receiver ordering, prefix
and recovery provenance, unchanged frozen profiles and the measured
dependency. Execute supplies the transport and replay evidence.
