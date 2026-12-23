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
