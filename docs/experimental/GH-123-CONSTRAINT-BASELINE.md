# GH-123 constraint-function warm latency baseline

This report records the representative warm-latency run at `d9294aa49379d94e3da38f878a7f1215e1406528`. It compares the public incumbent `Constraint.evaluate` path with warm candidate `semantic()` calls, including declaration normalization on each adapter call.

The representative suite used 3 processes, 40 paired blocks per process and workload, 30 warmups per path, and 2,000 bootstrap replicates with seed 123. Each block contributes its average time per call. Ratios divide the candidate percentile by the corresponding incumbent percentile across the 120 blocks per workload. The interval covers the median ratio.

On Python 3.14.10 on Arch Linux x86_64 with an Intel Core i7-4600U, all 15 workloads exceeded both 1,000× ceilings, and every median-ratio 95% bootstrap lower bound was above the threshold. All 1,800 paired blocks completed. In the separate 75-call diagnostic, the median of individual validation shares was 77.7%.

| Workload | Incumbent median (µs) | Candidate median (ms) | Candidate p95 (ms) | Median ratio | P95 ratio | Median ratio CI95 | Median validation share |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `and_short_circuit_first` | 4.28 | 105.08 | 163.94 | 24550× | 24345× | 23264–25698× | 67.3% |
| `deduplicated_and` | 2.87 | 81.50 | 207.17 | 28435× | 34532× | 26152–30320× | 73.8% |
| `empty_and_one` | 1.73 | 70.87 | 104.30 | 40955× | 42655× | 39577–43809× | 83.2% |
| `empty_or_one` | 1.65 | 69.82 | 126.74 | 42187× | 44151× | 40176–44821× | 83.3% |
| `external_absent` | 1.70 | 72.54 | 139.10 | 42583× | 44902× | 40838–45472× | 85.4% |
| `external_satisfied` | 2.99 | 74.68 | 114.73 | 24947× | 24590× | 23593–26091× | 82.4% |
| `int_kind` | 2.42 | 75.44 | 122.41 | 31164× | 27883× | 29345–33097× | 87.8% |
| `length_codepoints` | 2.69 | 77.26 | 128.41 | 28669× | 27639× | 26324–30734× | 83.3% |
| `not_two` | 2.66 | 77.29 | 108.58 | 29081× | 29494× | 27148–30896× | 70.9% |
| `one_of_present` | 5.71 | 76.50 | 141.25 | 13408× | 13063× | 11828–14211× | 76.2% |
| `or_late_satisfaction_exhausted` | 4.61 | 110.30 | 216.97 | 23924× | 26228× | 22701–25308× | 60.2% |
| `pair_three` | 4.17 | 96.60 | 126.16 | 23183× | 21554× | 22043–24199× | 62.9% |
| `pair_two` | 3.43 | 91.51 | 130.55 | 26678× | 26157× | 25514–27999× | 66.6% |
| `range_outside` | 2.49 | 77.62 | 141.00 | 31170× | 31157× | 26917–32947× | 86.8% |
| `role_present` | 8.36 | 77.91 | 119.05 | 9314× | 9604× | 8970–9809× | 71.8% |

Validation share is the median across the separate stage diagnostic's five measured calls per workload of `check_s / total_s`. The diagnostic records one `_check_deployment` call and one `machine.run` call for each call. It used the same actual challenger call path and is not part of the representative suite's qualification samples. The value indicates the fraction spent in deployment checking, not the combined fraction spent in validation and VM execution.

The representative result compares warm `semantic()` with the public incumbent method. It does not characterize live host callbacks, cold preparation, first use, runtime writes, memory, or mechanism accounting. It does not replace full qualification. The existing 1000× ceiling is unchanged.

Reproduce the representative suite from the repository root using:

```sh
python3 -m tests.constraint_functions_comparative_benchmark --suite representative --processes 3 --blocks 40 --warmups 30 --bootstrap 2000 --seed 123 --output-dir /tmp/gh123-d9294aa-representative
```

Run the separate five-call-per-workload stage diagnostic using:

```sh
PYTHONHASHSEED=0 python3 -m tests.constraint_functions_stage_baseline
```
