# GH-123 automatic constraint specialization

The opt-in candidate at `58c4832` compiles a normalized constraint into
ordinary SHEAR. Subjects, budgets and registration values enter the VM on
every invocation. Static calls link nested nodes. Only flat groups of at most
eight determinate leaves use fixed budget positions. Nested folds pass the
actual remaining budget, including after a short circuit or a missing role.
OneOf projects its choices from a typed declaration to preserve distinct
bytes and tuple keys.

## Scope

Use `with candidate.specialization_scope():` around calls to the candidate
adapter or runtime. A scope owns up to 128 deployments by default. Identity
includes canonical declaration bytes, registration tuple, compiler generation
and authority. A full cache rejects new keys. Invalidated entries cannot
silently acquire fresh authority. Exiting clears the scope's references.
Subject and budget changes reuse code. Every verdict still requires an
admitted VM result.

Ordinary initial admission and writes use the selected strategy. Live
callbacks retain the authenticated suspension and resume path. Public
preparation interception, explicit budget tracing and the versioned
reconstruction probe retain their own paths. The shared evaluator remains
the default. Branch CI alone therefore cannot establish scoped coverage.

## Correctness evidence before native snapshots

The generator passed 104 fixed vectors over 55 declarations with both
original and fused verification. Independent review identified a map-key
collision in an earlier OneOf literal. The corrected generator passed 1,297
generated, differential and regression checks across 26 declarations, with
fault injection, substitution, restoration and invalidation on each.
The scoped complete acceptance class passed all four tests, including
304 semantic vectors and all 17 runtime boundaries, with a 256-entry limit
and 114 deployments. These checks cover separate stages of the experiment.

## Warm diagnostics

At `c77feb9`, each verifier measured the same 15 adapter workloads in a fresh
process. Each ran 24 alternating pairs per workload. The original, fused and
snapshot paths met both 1,000× point thresholds on 2, 9 and 15 workloads,
respectively. Each process prepared 14 deployments containing 863 artifacts.
The snapshot experiment's highest median confidence interval extended above
the ceiling, motivating a calibrated repeat.

At `1829491` the test-only snapshot experiment used three sequential fresh
workers with hash seed 0, 30 warmups per path, independent 20 ms calibration
targets and 40 alternating pairs per worker and workload. Per-call wall time
is a batch average. Each ratio divides the VM percentile by the corresponding
public Python percentile. The 2,000 paired bootstrap resamples are stratified
by worker with seed 123. All 1,800 paired blocks completed. The highest
median ratio was 744× and the highest p95 ratio was 730×. The largest upper
95% bound was 841×. The test-only snapshot was captured after preparation.
This does not qualify an integrated verifier.

```sh
python3 -m tests.constraint_functions_specialized_benchmark --check-only
python3 -m tests.constraint_functions_specialized_checks
python3 -m unittest tests.constraint_functions_specialized_scope_checks
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier snapshot --repeat /tmp/gh123-snapshot-rerun
```

The repeat command requires a new output directory. It records per-worker
metadata, input digests, calibration, order, invocation counts, CPU and wall
times, ratios and uncertainty. Local evidence is in
`/tmp/gh123-1829491-snapshot` and `/tmp/gh123-c77feb9-*.jsonl`.

## Integrated admission snapshots

Revision `5df55bb` enables exact artifact snapshots within the optional
specialization scope. Default restricted executors keep full verification.
Capture binds the producer-authenticated ID and original chunk. Publication
rechecks the backing tables. Each invocation checks all current artifact
bindings and each node opening checks the current artifact. Supported shapes
retain field identities and nested identifier types and payloads. Unsupported
shapes use the original verifier. Each worker captured 862 of 863 artifacts.

The native run uses the same calibrated protocol without patching verification.
All 1,800 paired blocks completed. Ratios below show point estimates and
95% intervals rounded to one decimal place.

| Workload | Median × | P95 × |
| --- | ---: | ---: |
| int_kind | 195.5 [188.4–201.3] | 218.3 [180.8–238.7] |
| range_outside | 275.3 [258.6–290.4] | 244.6 [184.3–284.1] |
| length_codepoints | 510.6 [481.1–531.3] | 486.2 [411.3–571.7] |
| one_of_present | 526.6 [515.9–538.7] | 498.7 [457.5–580.5] |
| role_present | 263.8 [256.5–277.8] | 235.6 [212.8–285.8] |
| external_absent | 350.3 [336.2–367.3] | 357.7 [313.6–394.5] |
| external_satisfied | 287.7 [280.6–301.0] | 319.4 [275.3–365.0] |
| not_two | 640.1 [618.1–681.8] | 655.5 [595.7–751.0] |
| pair_three | 282.4 [272.2–297.8] | 247.3 [205.9–344.2] |
| pair_two | 272.7 [257.8–284.9] | 242.4 [230.2–322.8] |
| empty_and_one | 146.2 [136.4–153.1] | 150.6 [98.7–162.8] |
| empty_or_one | 145.1 [139.6–151.1] | 152.9 [129.8–175.6] |
| deduplicated_and | 237.8 [229.9–246.4] | 235.7 [221.1–282.1] |
| and_short_circuit_first | 721.1 [689.7–765.6] | 798.7 [531.1–1005.2] |
| or_late_satisfaction_exhausted | 950.5 [900.0–991.2] | 851.7 [735.0–1000.5] |

All point estimates met the initial ceilings. The p95 interval for
`or_late_satisfaction_exhausted` crosses 1,000×. This remains a representative
warm diagnostic. Cold and retained costs, runtime and callback workloads,
8/64/256 scaling, mechanism accounting and terminal acceptance remain open.

```sh
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier native --repeat /tmp/gh123-native-rerun
```

Local evidence is in `/tmp/gh123-5df55bb-native`.

## Scaling flat constraints

The scoped compiler now links groups of up to eight determinate leaves
for flat top-level AllOf and AnyOf declarations. Each group receives the
original budget. Leaf index *i* (zero-based) can run only after the root
and *i* earlier leaves have consumed one unit each. An equal budget of
*i* + 1 therefore returns Unknown before evaluating that leaf. Earlier
decisive results bypass all subsequent groups. External and nested forms
still use the general fold because their remaining budget or verdict can
depend on runtime execution.

Run the exact-node workloads with one root and 7, 63 or 255 distinct
IntRange leaves. Each input uses subject 5 and an unbounded budget.

```sh
python3 -m tests.constraint_functions_specialized_benchmark --scope --verifier native --scaling --repeat /tmp/gh123-scaling
```

### Exploratory scaling results at `09f6cfc`

Three fresh processes collected 40 alternating paired blocks each per
graph. Ratios compare the candidate to the public incumbent. Brackets
show stratified 95% bootstrap intervals (2,000 replicates, seed 123).
Local tests ran concurrently, so these results cannot establish isolated
performance or qualify the candidate.

| Nodes | Admitted artifacts | Warm median × | Warm p95 × |
| ---: | ---: | ---: | ---: |
| 8 | 202 | 508.2 [477.7–532.7] | 523.1 [334.0–677.7] |
| 64 | 1,798 | 605.0 [560.3–686.6] | 456.1 [326.0–771.9] |
| 256 | 7,270 | 547.1 [521.7–575.7] | 446.9 [313.9–543.7] |

All six point estimates were below 1,000×. Preparation remains costly.
A separate single 256-node first call took 91 seconds including deployment.
The worker logs include guarded first calls, which include instrumentation
and cannot substitute for separate cold-stage measurements. Local raw
records are in `/tmp/gh123-scale-09f6cfc/`.

### Cold ownership diagnostic at `571a064`

Each graph ran once per revision in a fresh Python process with hash
seed 0. Timings cover the first scoped candidate call including source,
deployment, proof issuance and execution. They exclude interpreter
startup. These single observations under variable load are exploratory.

| Nodes | First call before (fbfbeb5) | First call with index |
| ---: | ---: | ---: |
| 8 | 1.57 s | 1.60 s |
| 64 | 5.41 s | 4.80 s |
| 256 | 52.03 s | 16.76 s |

A separate instrumented 256-node run counted 38,246 direct owner queries
in both revisions. Cumulative lookup time fell from 36.56 s to 0.26 s.
State now retains the validated parent dictionary, costing one entry per
owned entity. The 7,270 production and admission calls remain. Full cold
qualification still requires repeated observations and memory accounting.

### Bounded integer range tables at `adbd9db`

For flat top-level AllOf or AnyOf with more than eight canonical IntRange
leaves, each with both bounds, the scoped compiler now emits a table and
a shared SHEAR step function. The step checks the absolute budget position
before reading each pair and short-circuits on a decisive verdict. Other
flat determinate declarations keep the grouped implementation. The table
grows with the declaration even though the number of functions stays fixed.

| Nodes | Artifacts | Cold median [min–max], s | Warm median × | Warm p95 × |
| ---: | ---: | ---: | ---: | ---: |
| 8 | 202 | 1.291 [1.192–1.526] | 448.5 | 456.0 |
| 64 | 55 | 1.072 [0.848–1.299] | 769.8 | 729.4 |
| 256 | 55 | 1.310 [1.127–1.686] | 743.1 | 690.0 |

Cold observations used ten fresh processes per graph in repeated 8/64/256
order with hash seed 0. The first scoped call includes stage timing wrappers
and excludes interpreter startup. The 256-node median compiler rebuild alone
took 0.844 s. The previous indexed first call was a single observation.
The same three-worker warm scaling command above yielded 120 paired blocks
per graph. Both larger graphs had higher warm ratios than the earlier
grouped measurements under different machine load. All point estimates
remain below the ceiling. Small tables, mixed workloads, memory and runtime
integration need separate evaluation before choosing a default strategy.

Local evidence is in `/tmp/gh123-scale-adbd9db/`,
`/tmp/shear-cold.py` and `/tmp/table-cold-adbd9db.jsonl`.
