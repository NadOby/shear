# GH-123 constraint-function specialization

The four-workload warm-latency experiment ran from clean revision `2c49b618b873e71ddf921bd5d05b582601cee5fb` on Python 3.14.10 and Arch Linux x86_64. It compares public Python `Constraint.evaluate`, the prepared generic VM evaluator, a handwritten VM body, and a generated VM body. The VM paths use ordinary `RestrictedExecutor.run` with live deployment validation on each call. The generic path reuses one deployment. Each specialized path reuses its conjunction deployment across the three pair workloads.

`int_kind`, `pair_three`, and `pair_two` use the frozen vectors. The primitive checks `IsKind("int")` on 3. The other rows evaluate `AllOf(IsKind("int"), IntRange(0, 10))`. With input 5, budget 3 yields satisfied (`pair_three`) and budget 2 yields unknown (`pair_two`). The additional `pair_short` uses input `True` and budget 2, yielding violated.

Untimed checks witness VM entry and compare verdicts across five subjects and five budgets. An untimed guard-visitation check confirms that the handwritten and generated bodies reach the second child’s budget guard for an integer at budget 2 and short-circuit before it for a Boolean.

Each of three fresh processes uses 30 warmup calls per path, independently calibrates batches against a 20 ms target, and measures 40 paired blocks per workload. Every group of four blocks shuffles a base order and rotates it through all four starting positions. Wall and process CPU clocks cover the loop calling each prepared path and storing each outcome. The outcome list is allocated before timing and each verdict is checked after timing. The table uses wall time per call averaged within each block. Median and p95 ratios divide corresponding path and Python percentiles across 120 blocks per workload. Confidence intervals use 2,000 whole-block bootstrap resamples stratified by process.

## Results

All 480 paired blocks completed. Each latency cell reports median / p95.

| Workload | Python (µs) | Generic VM (ms) | Handwritten VM (ms) | Generated VM (ms) |
| --- | ---: | ---: | ---: | ---: |
| `int_kind` | 1.81 / 3.25 | 54.75 / 87.85 | 2.50 / 4.34 | 2.40 / 4.04 |
| `pair_short` | 2.21 / 3.27 | 65.39 / 83.23 | 4.59 / 6.82 | 5.13 / 7.74 |
| `pair_three` | 3.64 / 4.95 | 81.88 / 106.09 | 5.77 / 8.12 | 7.16 / 9.47 |
| `pair_two` | 2.80 / 4.25 | 77.00 / 103.01 | 5.16 / 7.28 | 5.60 / 8.16 |

Each ratio cell reports the point estimate and its 95% bootstrap interval in brackets.

| Workload | Statistic | Generic / Python | Handwritten / Python | Generated / Python |
| --- | --- | ---: | ---: | ---: |
| `int_kind` | median | 30,192 [28,730–31,333] | 1,378 [1,325–1,410] | 1,326 [1,274–1,390] |
| `int_kind` | p95 | 27,021 [22,707–32,716] | 1,335 [1,034–1,642] | 1,244 [1,081–1,537] |
| `pair_short` | median | 29,546 [28,598–30,273] | 2,076 [2,019–2,130] | 2,317 [2,237–2,436] |
| `pair_short` | p95 | 25,489 [23,540–34,454] | 2,088 [1,903–2,628] | 2,371 [2,208–2,856] |
| `pair_three` | median | 22,473 [21,899–22,916] | 1,585 [1,551–1,637] | 1,966 [1,918–2,006] |
| `pair_three` | p95 | 21,444 [19,532–25,339] | 1,642 [1,460–1,860] | 1,914 [1,748–2,229] |
| `pair_two` | median | 27,516 [26,492–28,583] | 1,845 [1,757–1,949] | 2,000 [1,917–2,070] |
| `pair_two` | p95 | 24,260 [20,423–27,746] | 1,714 [1,482–2,027] | 1,921 [1,659–2,448] |

Relative to the prepared generic VM, the handwritten and generated median speedups were 21.91× and 22.77× for `int_kind`, 14.23× and 12.75× for `pair_short`, 14.18× and 11.43× for `pair_three`, and 14.92× and 13.76× for `pair_two`.

Every VM path exceeded the existing 1,000× ceiling at both the median and p95 on all four workloads. The smallest measured ratios were 1,326× at the median and 1,244× at p95, both for generated `int_kind`. The lowest 95% interval lower bounds were 1,274× at the median for generated `int_kind` and 1,034× at p95 for handwritten `int_kind`. The measured specialization paths miss the GH-123 warm-latency target.

## Scope and reproduction

Deployment artifact counts (generic / handwritten / generated) were 571 / 14 / 14 for the primitive and 571 / 34 / 42 for the conjunction. This compares prepared, warm execution on a primitive and a flat conjunction using a limited set of subjects and budgets. Declaration preparation, deployment, first use, live host callbacks, runtime writes, memory, and full resource qualification remain outside the measurement.

From the repository root at the recorded revision, use a fresh output directory.

```sh
python3 -m tests.constraint_functions_specialization_benchmark \
  --output-dir /tmp/gh123-2c49b61-specialization-rerun
```

The measured run’s raw block timings, per-process environment and setup metadata, and summaries are in `/tmp/gh123-2c49b61-specialization`. The exploratory runner-cleanup run at `/tmp/gh123-73a0592-specialization` used uncommitted changes and served as a cross-check.

## Fused artifact encoding experiment

The `--fused` run at clean revision `8adccd04a7200ab202a094a686b1e9ea827e8c70` completed all 480 blocks with the same four paths, workloads, and sampling protocol. Each worker ran the admitted VM entry, differential verdict, and budget guard-visitation checks with the original verifier during preparation. Before installing the test-only encoding patch, each worker checked canonical byte equality and matching artifact IDs for all 675 artifacts across five prepared deployments. The three timed VM paths still ran the live deployment verifier through `RestrictedExecutor.run` under the patch, and each timed call's verdict was checked after its batch.

| Workload | Python (µs) | Generic VM (ms) | Handwritten VM (ms) | Generated VM (ms) | Generic / Python | Handwritten / Python | Generated / Python |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `int_kind` | 2.80 / 5.36 | 21.34 / 44.15 | 1.20 / 2.31 | 1.14 / 2.45 | 7,617 / 8,239 | 428 / 431 | 406 / 458 |
| `pair_short` | 2.93 / 4.49 | 24.25 / 35.20 | 1.77 / 2.61 | 1.87 / 3.11 | 8,280 / 7,845 | 606 / 582 | 640 / 694 |
| `pair_three` | 5.00 / 7.19 | 32.39 / 45.14 | 2.35 / 3.50 | 2.89 / 4.34 | 6,471 / 6,282 | 469 / 487 | 578 / 603 |
| `pair_two` | 4.31 / 5.57 | 31.51 / 41.79 | 2.16 / 2.92 | 2.40 / 3.24 | 7,318 / 7,500 | 501 / 524 | 557 / 581 |

Each cell reports median / p95. The prepared generic VM exceeded both 1,000× ceilings on every workload, with a smallest 95% bootstrap lower bound of 5,633×. The handwritten and generated VM bodies met both ceilings across the four workloads, with largest 95% bootstrap upper bounds of 656× and 779×, respectively. Generated median latency improved 11.19–18.76× over the prepared generic path in the same run.

The test-only patch combines fused encoding with a warmed 1,024-entry text cache. This result covers prepared warm execution. The encoding equivalence checks cover the sampled deployments, and the admitted-entry and guard-visitation witnesses ran before patching. Production approval, broader semantic and encoding coverage, and full resource qualification remain open.

```sh
python3 -m tests.constraint_functions_specialization_benchmark --fused \
  --output-dir /tmp/gh123-8adccd0-fused-rerun
```

Raw blocks, worker metadata, and the full bootstrap summaries are in `/tmp/gh123-8adccd0-fused`.

## Where warm calls spend time

Two single-process diagnostics used the production and workload code at
`64139d3` with an added test-only profiler. Reproduce in separate processes.

```sh
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_specialization_profile > stages.jsonl
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_specialization_profile --identity > identity.jsonl
```

The first probe paired 24 instrumented calls per case with ordinary controls,
alternating which ran first. Across 288 pairs the median instrumented/control
wall-time ratio was 1.046. Each column below is the median of per-call shares
for generated bodies. Combined verification sums both durations before taking
each share. The VM remainder includes dispatch and computation inside
`_execute` after subtracting nested resolver work. Other costs include proof
lookup, binding checks, resolver overhead, argument preparation and tracing.

| Workload | Deployment verify | Node verify | Combined verify | VM remainder | Node openings |
| --- | ---: | ---: | ---: | ---: | ---: |
| int_kind | 43.1% | 38.4% | 81.7% | 3.8% | 12 |
| pair_short | 62.8% | 24.5% | 87.5% | 2.3% | 16 |
| pair_three | 45.4% | 39.9% | 85.1% | 3.1% | 35 |
| pair_two | 58.4% | 28.5% | 87.2% | 2.4% | 20 |

Combined `Artifact.verify` shares ranged from 82.2–86.4% for handwritten
bodies and 88.2–93.6% for the generic evaluator.

The second probe timed direct calls from the artifacts module over 16
generated executions per workload. Relative to inclusive `artifact_id` time,
median shares across workloads were 69.4–69.9% for canonical serialization,
19.3–19.5% for canonicalization and 4.3–4.4% for the SHA-256 constructor
(excluding final hex conversion). Parent times include timer overhead.
These measurements identify where to investigate and do not predict savings.

## Generic snapshot diagnostic

Run `PYTHONHASHSEED=0 python3 -m tests.constraint_functions_snapshot_experiment`
in an isolated process. This separate experiment uses the original encoder
during preparation and builds a temporary reference from the 571 verified
generic artifacts. For supported plain tuples and immutable leaves, it
checks field identity and nested identifier types and payload identities at
both verification sites. Unsupported shapes use the original verifier.
The full live backing-map scan remains. Equal replacement objects can fail
the stricter identity checks.

The probe rejected a changed nested ID, a Boolean substituted for the producer
generation, a copied chunk and a copied backing artifact before VM entry.
It also rejected a producer change during node opening. Each restoration
allowed another successful invocation. These witnesses cover a subset of
the authority contract. The temporary reference does not demonstrate atomic
issuance or reclamation in production.

One process measured 40 alternating pairs per workload with 2,048 incumbent
calls and one generic call per block. Median ratios were 1,359× for
`int_kind`, 1,853× for `pair_short`, 1,769× for `pair_three` and 1,989×
for `pair_two` (raw file `/tmp/gh123-snapshot-3.jsonl`). All miss the median
ceiling. This is exploratory evidence without calibrated batches, multiple
processes or confidence intervals. The next discriminator is whether cheaper
per-node resolution can close the gap while preserving every live check.

## Shared evaluator with indexed lookups

The next diagnostic preindexes the admitted bindings and the permitted
nodes of one prepared proof. It keeps the full backing scan, per-opening
lifetime and policy checks, snapshot verification and original resolver.
The compact SHEAR evaluator charges the budget in the dispatch function.
It shares 549 artifacts across declarations within a registration scope.
Subject, constraint, budget and registrations remain runtime operands.

```sh
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_compact_experiment --representative
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_compact_experiment
```

Both commands first check 104 fixed vectors across all nine forms with
indexed checks and the admitted-entry guard active. The representative
command measures the full adapter on 15 pinned workloads, alternating
24 pairs of batches per case with 2,048 incumbent calls and one VM call.
The other command repeats the five snapshot rejection and recovery probes
and measures 40 pairs on each of four prepared workloads. Both runs passed
the verdict checks. No indexed resolver fallback was recorded.

| Adapter workload | Median ratio | Adapter workload | Median ratio |
| --- | ---: | --- | ---: |
| int_kind | 1,085× | external_absent | 1,846× |
| range_outside | 1,194× | external_satisfied | 1,155× |
| length_codepoints | 1,287× | not_two | 1,380× |
| one_of_present | 718× | pair_three | 1,442× |
| role_present | 485× | pair_two | 1,610× |
| empty_and_one | 1,469× | empty_or_one | 1,547× |
| deduplicated_and | 1,685× | and_short_circuit_first | 1,329× |
| or_late_satisfaction_exhausted | 1,523× | | |

The prepared medians were 1,044× for int_kind, 1,390× for pair_short,
1,370× for pair_three and 1,473× for pair_two. These single-process
measurements have no qualification intervals or calibrated batches.
Raw files are local to the measuring host at
`/tmp/gh123-compact-final.jsonl` and `/tmp/gh123-compact-final4.jsonl`.

A separate 20-call-per-case probe using the stage profiler on the compact
indexed adapter found median deployment-check shares of 62.6% for int_kind
and 28.1% for pair_three. Opening nodes and definitions accounted for
24.8% and 52.4%, respectively. Timer overhead is included. Both validation
sites remain important. This experiment provides no production approval
or evidence that the resource ceiling is unattainable.
