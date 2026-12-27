# Direct LLVM control comparison

Yes for the [frozen subset](GH-188-PLAN.md). After independent plan
review (9b0a809) and the abs discriminator, c86b834 froze the emitter.
A separate author without emitter access supplied early_margin in
b982a40. All four clean translations used admitted emitter state
`8ae6a38cc780fc058ee8ce9c2a8ddc73365b7a6494dd1770f5cd4f48bdf81580`.

## Replay

From b982a40 with Python 3.14.10 and the planned LLVM tools, run

```sh
SHEAR_CASES=32 python3 -u -m experiments.control_campaign > heavy.log 2>&1
SHEAR_SEED=0 python3 -u -m experiments.control_campaign > replay.log 2>&1
```

The log includes IR, graph and compiler identities, per-node versions
and artifact IDs, then SHA-256 of driver, IR and executable. Builds are
temporary. Four clean binaries and six faulty binaries served seeds
0–31 (mutants on seed 0 only). Each seed permutes signed extrema,
ties and a generated triple, including reversed limits. All 2,336
generated rows, 15 fixed steps and six clean retries agreed with
ordinary graph execution. The fixed steps also matched their stored
answers. These are execution counts including repeats.

| Graph | Inspected IR in positional order | Unsigned mutant input | Expected → observed |
|---|---|---|---|
| abs_value | a < 0, true returns 0 − a | MIN | 2147483648 → MIN |
| max_of_two | a < b returns b or a | MIN, 0 | 0 → MIN |
| clamp | only false arm of a < b tests c < a | MIN, 0, MAX | 0 → MAX |
| early_margin | only true arm of a < c tests b < a | MIN, 0, MAX | 0 → MIN |

MIN and MAX denote signed i32 endpoints. Each condition used icmp slt
and br i1. Only the inner true block in early_margin subtracts a from c.
Reversing subtraction returned MIN for abs(MIN) and −2147483647
instead of MAX for early_margin(0, MIN, MAX). All six verifier-valid
faults died within 28 mutant executions. Boundary rows alone sufficed.
Equal max operands mask a non-strict predicate. The variant's fixed
outer and inner ties distinguish those choices. Laziness evidence is
structural because the permitted arms are pure and total.

The driver rejected 53 wrong-kind, malformed, out-of-range or wrong
arity rows before computation. This checks domain refusal, not language
error parity. The subset gate rejected a boolean literal, add and a
truncated sub. On every graph a swapped root branch failed integrity
with stale evidence and failed full chunk comparison after rehashing.
Restoring the registry allowed clean translation and execution.

## Limits and disposition

Inventory at b982a40 admitted 3 of 29 examples. All remaining programs
have multiple input entities and fail that first gate. No deeper
classification or claim about their intrinsic compilability follows.

* factorial, fibonacci, sum_to_n, gcd, collatz_step_count, deep_loop,
  deep_recursion
* counter, account, power_compiler, checked_compile, replace_self
* insertion_sort, let_bindings, map, fold, sort_swap, map_long_tuple
* make_adder, compose, compiler, instrument, bootstrap, safe_install,
  account_report, lookup

Python still checks the single loaded tree and authenticated generation,
traverses ordered edges, assigns fresh names, supplies tail position,
joins fragments, wraps the function and invokes tools. SHEAR selects
operands, instructions, predicates, successors and returns. C handles
only the integer CLI. The comparison disables host bytecode lowering
during translation. Admission alone cannot guarantee correct emission,
as the admitted mutants demonstrate.

The first demonstrated barrier to wider coverage is the single-function
gate. Supporting multiple entities would need a separately selected
workload and evidence for its binding and execution semantics. No such
extension is needed to answer #188. Stop here, with no proposed successor
or production adoption. The independent graph is outside the corpus.
