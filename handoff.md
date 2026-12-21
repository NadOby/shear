# GH-123 checkpoint

Tested revision `2fe5daaf61545ca4103054e2cafca6fb6690a206` on `task/123-complete-constraints` has independent review approval for resource qualification. [Run 50812004834](https://github.com/NadOby/shear/actions/runs/50812004834) and all eight frozen shards passed. These checks do not establish production acceptance or authorize publication.

Authorization A covers replacement of obsolete non-frozen preflight counts with issuance and live checks. Authorization B allows work while the historical inspection-scaling failure stays open.

Warm sampling is complete for two workloads. Paired warm candidate medians are 60–64 ms. Separate exploratory independent-validation measurements across ten cold contexts had a median near 51 ms per workload. These measurements are distinct and exploratory. Warm median ratios are 29,955x (`int_kind`) and 29,661x (`range_outside`). P95 ratios are 28,179x and 27,428x. Both exceed the 1000x ceilings. The full performance protocol remains outstanding.

The next proposed decision is whether to investigate the per-invocation cost of full admitted artifact validation without weakening live checks. Do not pursue #130 as part of this work.

Authority and integration plan: [GH-123 execution proof authority](docs/experimental/GH-123-EXECUTION-PROOF-AUTHORITY.md) and [GH-123 execution proof integration plan](docs/experimental/GH-123-EXECUTION-PROOF-INTEGRATION-PLAN.md).
