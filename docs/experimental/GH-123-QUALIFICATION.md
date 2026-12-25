# GH-123 scoped measurements

The candidate specializes ordinary SHEAR programs inside an explicit
scope. Public evaluation remains the control. Read this alongside the
[route audit](GH-123-ROUTES.md), [fixed-rule ledger](GH-123-SCOPED-AUDIT.md)
and [measurement protocol](../constraint_functions_complete_benchmarks.md).

## What changed the result

A successful live write took 857.3× the incumbent median at `c170257`.
A direct call to `External("check")` on 7 uncovered a larger cost.
The old path measured 4,302× median and 4,759× p95 in a diagnostic run
at `3aeb0c4`. Its callback recorded subjects on both sides. This run
identified a bottleneck and is excluded from qualification. A root
External has no parent frames, yet START and RESUME each authenticated
a deployment containing 904 artifacts.

At `95fdbac` the compiler generates a smaller program for this root.
The callback still runs only on an admitted request. Nested declarations
keep the original continuation. At `1bede06` after integrating main, the
root needed 24 artifacts, 19,670 canonical payload bytes, 60 VM dispatches
and a maximum 5,536 incremental warm Python bytes across three calls.
The former counts were 904, 744,172, 257 and 6,824. Both deployments
authenticate original chunks and recheck live authority on resume.
The direct comparison now excludes callback recording from the clock.

Two additional cases at `2215239` exceeded the initial limit. The fold
with a duplicate registered External measured 1,042× median and 1,196×
p95. A double negation over IntRange measured 986× and 1,304×. Their
generated programs used 149 and 112 artifacts, respectively. Both paid
for intermediate calls and explicit remaining-budget tuples even though
the visit order was fixed. The follow-up at `636795c` moves the short
fold's running result into SHEAR locals and emits a path-length budget
check for negated leaves. The same workloads and thresholds are used
below. No rerun replaces a result for the same implementation.

## Cold preparation and re-admission

Each row uses ten fresh Linux processes. Sides alternate first position.
The cold total starts after scope entry and includes input handling,
source construction, compilation, admission, proof acquisition and the
first operation. The post-admission interval starts at deploy return.
Changing the compiler generation from 1 to 2 forces a second deployment
inside the same scope. The incumbent has no corresponding compiler step.
Columns are independent medians in milliseconds and need not add up.

| Case | Incumbent | Source | Compile + admit | Post-admission | Cold total | Re-admit + run | Cold / warm |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 0.0496 | 20.56 | 1371.71 | 74.05 | 1470.31 | 2080.27 | 336.9× |
| 64 | 0.0997 | 8.38 | 1201.62 | 90.92 | 1289.57 | 1711.54 | 21.7× |
| 256 | 0.2982 | 11.04 | 1208.33 | 234.60 | 1524.64 | 1914.57 | 7.0× |
| live | 0.0290 | 3.36 | 1406.03 | 19.39 | 1435.52 | 1635.99 | 1929.7× |

The scaling inputs at `3aeb0c4` use the same generator, normalized ranges
and specialized entry as the integrated warm runs. The leaf change only
affects live continuations. Main also added a scalar link check during
load. These scaling preparation observations predate that check. The
live row uses `1bede06`. Ratios of total cold time to median warm time
include compilation. CPU is an Intel Core i7-4600U, Python 3.14.10,
Linux x86-64, hash seed zero. Cold records include process limits and
affinity. Results describe this host and include process scheduling noise.

## Retention and release

At `c170257` one fresh process admitted 128 distinct IntRange declarations
in one default scope. RSS in KiB was 29,544 before admission, 32,868 at
one key, 46,164 at eight, 95,696 at 32, 162,032 at 64, 228,392 at 96 and
294,772 at 128. After exit and two collections RSS was 74,340. All 384
weak references to executors, deployments and traces cleared. This path
is independent of the live continuation layout. Different declarations
can retain much larger programs.

At one fixed key, another 1,024 eight-node calls retained 1,024 events
and 271,857 traced bytes. The integrated live leaf retained 2,048 events
and 506,608 traced bytes for 1,024 calls. These counts include normal
recording, list growth and tracing noise. The cache bounds keys only.
Trace memory grows with calls until scope release. No steady-state memory
bound for arbitrarily long sessions is claimed.

## Warm results after the short-fold and negation changes

All 35 workloads and the separate live repeat have observed median and
p95 ratios below 1,000×. The 64-node p95 confidence interval extends to
1,007.1×. The point estimate is 849.8×. The representative and edge
follow-up workers ran on `41949bf`. Some overlapped local mutation triage,
so these results carry additional scheduling uncertainty. Scaling, runtime
and the direct repeat reuse `2215239` on unaffected paths.

Each workload uses three fresh processes, 30 warmups per side, independent
20 ms calibration and 40 alternating pairs per process. Statistics pool
120 block averages. Values are candidate latency divided by incumbent
latency at the same percentile. Brackets give paired, process-stratified
95% bootstrap intervals using 2,000 replicates with seed 123. A 20 ms
calibration target does not guarantee every later block lasts 20 ms.
All blocks are retained. The drivers label summaries exploratory. The
separate summary tool checks order, calibration, counts and input stability
and preserves that label. A passing timing ratio alone cannot certify
the architecture.

| Workload | Median × | p95 × |
| --- | ---: | ---: |
| int_kind | 193.2 [175.5–208.3] | 175.8 [155.0–212.9] |
| range_outside | 275.0 [259.3–295.3] | 262.9 [182.3–298.4] |
| length_codepoints | 487.1 [458.8–539.4] | 622.2 [457.4–903.9] |
| one_of_present | 572.7 [529.6–619.4] | 514.4 [489.4–575.3] |
| role_present | 271.5 [255.8–283.2] | 241.1 [227.9–271.3] |
| external_absent | 342.2 [316.3–360.8] | 339.1 [315.6–396.8] |
| external_satisfied | 292.9 [281.5–303.7] | 281.8 [227.4–367.6] |
| not_two | 273.6 [259.9–287.5] | 290.9 [256.8–343.4] |
| pair_three | 296.4 [275.0–321.8] | 242.3 [218.5–307.7] |
| pair_two | 276.1 [242.9–295.7] | 281.1 [231.6–348.3] |
| empty_and_one | 146.8 [139.2–150.8] | 136.2 [114.4–160.5] |
| empty_or_one | 144.6 [133.9–157.7] | 121.4 [103.5–130.1] |
| deduplicated_and | 232.9 [209.9–252.6] | 226.5 [200.3–245.9] |
| and_short_circuit_first | 380.7 [362.3–402.1] | 400.1 [344.9–469.8] |
| or_late_satisfaction_exhausted | 360.5 [343.9–381.1] | 409.4 [309.9–479.3] |
| all_of_nodes_8 | 459.6 [437.2–489.6] | 411.1 [380.8–538.2] |
| all_of_nodes_64 | 784.4 [728.5–824.7] | 849.8 [743.4–1007.1] |
| all_of_nodes_256 | 769.5 [733.8–796.4] | 822.3 [541.0–989.5] |
| leaf_zero | 199.6 [179.5–216.5] | 147.8 [118.1–272.6] |
| and_short_circuit_reordered | 358.8 [330.3–414.2] | 388.6 [275.2–439.8] |
| and_mixed_duplicate | 662.2 [597.3–785.6] | 638.3 [580.8–736.1] |
| nested_negation | 252.3 [235.6–268.1] | 211.9 [191.7–268.6] |
| live | 335.2 [309.5–381.5] | 322.2 [205.3–414.9] |
| cell_load | 18.6 [16.9–20.0] | 17.2 [15.3–19.5] |
| cell_write | 39.6 [36.6–42.0] | 38.0 [30.5–41.4] |
| cell_activate | 9.6 [8.8–10.6] | 8.5 [6.5–10.5] |
| cell_trial | 9.8 [8.8–11.7] | 9.7 [5.9–10.8] |
| relation_load | 48.7 [42.3–57.6] | 45.2 [39.0–71.3] |
| relation_write | 68.5 [61.8–77.3] | 66.3 [60.1–80.1] |
| relation_activate | 33.4 [29.4–36.8] | 36.8 [27.5–52.9] |
| relation_trial | 34.4 [32.4–36.6] | 31.3 [25.2–49.1] |
| external_load | 32.4 [29.2–35.8] | 27.1 [18.2–35.2] |
| external_write | 63.4 [60.6–66.8] | 55.9 [47.7–73.8] |
| external_activate | 17.2 [14.8–18.6] | 15.3 [11.2–19.4] |
| external_trial | 16.6 [14.8–17.7] | 16.2 [14.1–19.4] |
| live repeat | 333.2 [319.7–367.0] | 357.0 [285.4–403.6] |

Across the 4,320 pairs, 940 incumbent blocks and 889 candidate blocks ran below 20 ms after calibration.

## Reproduction

Run from the root with unused output directories. For warm measurements
use `41949bf` for representative and edge cases and `2215239` for
scaling, runtime and the direct-only repeat. These latter cases never
enter the short registered fold or negation branches. The cold and memory tools export their pinned revisions
from Git. The default cold tool includes the earlier live implementation.
Use the leaf flag for its replacement. The direct-only repeat is a
separate sensitivity check and is never pooled with the edge suite.

```sh
python3 tests/constraint_functions_scoped_cold.py > cold.jsonl
python3 tests/constraint_functions_scoped_retention.py > retention.jsonl
for probe in cold resources retention; do
  GH123_LIVE_LEAF=1 python3 tests/constraint_functions_scoped_${probe}.py > leaf-${probe}.jsonl
done
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier native --repeat representative
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier native --scaling --repeat scaling
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier native --runtime --repeat runtime
mkdir edges direct
for i in 0 1 2; do
  PYTHONHASHSEED=0 python3 -m tests.constraint_functions_scoped_edges "$i" > edges/worker-$i.jsonl
  PYTHONHASHSEED=0 python3 -m tests.constraint_functions_scoped_edges "$i" --live-only > direct/worker-$i.jsonl
done
python3 -m tests.constraint_functions_scoped_summary representative scaling edges runtime direct > warm.json
```
