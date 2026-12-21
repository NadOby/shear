# GH-123 checkpoint

Tested revision `2fe5daaf61545ca4103054e2cafca6fb6690a206` on `task/123-complete-constraints` has independent review approval for resource qualification. [Run 50812004834](https://github.com/NadOby/shear/actions/runs/50812004834) and all eight frozen shards passed. These checks do not establish production acceptance or authorize publication.

Authorization A covers replacement of obsolete non-frozen preflight counts with issuance and live checks. Authorization B allows work while the historical inspection-scaling failure stays open.

Warm sampling is complete for all 15 representative workloads at measured revision `d9294aa49379d94e3da38f878a7f1215e1406528`. All exceeded both 1000x ceilings, with median-ratio 95% bootstrap lower bounds above threshold, across 1,800 completed paired blocks. The separate exploratory cold independent-validation measurement remains the ten-context run at `2fe5daa` with a median near 51 ms per workload. See [GH-123 constraint-function warm latency baseline](docs/experimental/GH-123-CONSTRAINT-BASELINE.md) for the full results and limits.

The four-workload VM specialization experiment at clean revision `2c49b618b873e71ddf921bd5d05b582601cee5fb` completed all 480 paired blocks. Generated bodies improved median latency by 11.43–22.77× over the prepared generic VM while retaining live deployment validation. All VM paths exceeded the existing 1,000× median and p95 ceilings. The lowest 95% bootstrap lower bounds were 1,274× at the median and 1,034× at p95. Keep specialization exploratory for GH-123 and leave #130 out of scope. See [GH-123 constraint-function specialization](docs/experimental/GH-123-CONSTRAINT-SPECIALIZATION.md).

Authority and integration plan: [GH-123 execution proof authority](docs/experimental/GH-123-EXECUTION-PROOF-AUTHORITY.md) and [GH-123 execution proof integration plan](docs/experimental/GH-123-EXECUTION-PROOF-INTEGRATION-PLAN.md).
