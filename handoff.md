# GH-123 checkpoint

Current candidate `636795c` incorporates main at `e2cb46c`. See the
[qualification report](docs/experimental/GH-123-QUALIFICATION.md) and
[route evidence and owner decisions](docs/experimental/GH-123-ROUTES.md).
The live root cost was reduced. Recheck the two flagged edge workloads,
all eight CI shards and the complete nine-target mutation campaign
(1,709 sites, 87 classified survivors) before final independent review.
Keep #123 open until positive acceptance. Raw measurements are retained
locally in `.local/gh123-*`.

## Earlier checkpoint

Tested revision `2fe5daaf61545ca4103054e2cafca6fb6690a206` on `task/123-complete-constraints` has independent review approval for resource qualification. [Run 50812004834](https://github.com/NadOby/shear/actions/runs/50812004834) and all eight frozen shards passed. These checks do not establish production acceptance or authorize publication.

Authorization A covers replacement of obsolete non-frozen preflight counts with issuance and live checks. Authorization B allows work while the historical inspection-scaling failure stays open.

Warm sampling is complete for all 15 representative workloads at measured revision `d9294aa49379d94e3da38f878a7f1215e1406528`. All exceeded both 1000x ceilings, with median-ratio 95% bootstrap lower bounds above threshold, across 1,800 completed paired blocks. The separate exploratory cold independent-validation measurement remains the ten-context run at `2fe5daa` with a median near 51 ms per workload. See [GH-123 constraint-function warm latency baseline](docs/experimental/GH-123-CONSTRAINT-BASELINE.md) for the full results and limits.

The original-verifier experiment at `2c49b61` exceeded both 1,000× ceilings on all four workloads. The test-only fused encoding run at `8adccd04a7200ab202a094a686b1e9ea827e8c70` completed all 480 paired blocks. The prepared handwritten and generated VM bodies met both ceilings, with largest 95% bootstrap upper bounds of 656× and 779×. The generic VM exceeded both ceilings on every workload. Each worker checked encoding and identity equivalence for 675 artifacts across five deployments, with the semantic witnesses run before patching. Production approval remains open, and #130 stays out of scope. See [GH-123 constraint-function specialization](docs/experimental/GH-123-CONSTRAINT-SPECIALIZATION.md).

Authority and integration plan: [GH-123 execution proof authority](docs/experimental/GH-123-EXECUTION-PROOF-AUTHORITY.md) and [GH-123 execution proof integration plan](docs/experimental/GH-123-EXECUTION-PROOF-INTEGRATION-PLAN.md).

The shared evaluator diagnostic in the [indexed lookup results](docs/experimental/GH-123-CONSTRAINT-SPECIALIZATION.md#shared-evaluator-with-indexed-lookups) passed 104 fixed vectors and five mutation/recovery checks. Thirteen of 15 adapter medians exceeded 1,000×. Both the full live scan and per-node checks remain material. Keep test-only patches out of production pending authority review and qualification.

The [native specialization run](docs/experimental/GH-123-AUTOMATIC-SPECIALIZATION.md) at `5df55bb` completed 1,800 pairs. All 15 representative workloads met the median and p95 point thresholds. One p95 interval crossed 1,000×. The shared evaluator is still the default. Complete full qualification before any acceptance decision.
