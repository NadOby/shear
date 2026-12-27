# GH-187 · Reading the compiler in SHEAR

Can v0 support maintenance alongside the tuple builders? At `6aa9b34`,
require stable text and the existing scenario oracle for a readable view.
For transparent replacement also require unchanged functions, links and
loaded identity, and acceptance under the existing seed. A single mismatch
rules out that replacement. Passing these finite examples cannot establish
equivalence for arbitrary edits.

Run `python3 -m experiments.source_view /tmp/shear-187` with a **new**
directory. It writes one view per corpus program plus the two files below.
Read the printed lists as differences from the original. Input changes
compare pre-load records. Function comparisons collapse graph bodies
with `function_at`, links compare resolved tables, and ID compares the
entire loaded state. Reconciliation starts from that original graph,
independently of fresh parse and parse with the original input as base.

## Where the decisions live

- `lowering.shear` comes from [compiler_entities](../../shear/examples/compiler_source.py).
  Python builds functions and links. SHEAR's lower and compile_node enter
  lower_op in expanded and node modes. upper identifies arithmetic, child
  handles recursion or references, evals, seq_code and named_tail assemble
  chunks. self_lower reads and lowers lower's body.
- `llvm-emitter.shear` captures the four functions built inside
  [prepare_emitter](../../experiments/llvm_emitter.py) before load.
  SHEAR ends checks terminators, emit selects addition tokens, plan maps
  successors and conditional emits branch fragments. Python prepares
  hosted sessions, checks admission and exact chunks, supplies operands,
  validates results and wraps fragments in the LLVM module in translate.
  [build and pipeline](../../experiments/llvm.py) handle files and external
  tools. This probe stops at IR. [GH-184](GH-184-RESULTS.md) covers binaries.

## Evidence

All three unchanged compiler views print identically. All retain resolved
links but change lower_op and named_tail and the loaded ID. Two controls
separate the causes.

1. Delete only upper.links and named_tail.links. Both are empty relations.
   Loading gives the original ID. Even base parsing drops these input
   records for redeclared functions.
2. In those two changed bodies replace literal tuples such as
   `("lit", ("END",))` by `("tuple", ("lit", "END"))`, and
   `("lit", ())` by `("tuple",)`. This explains the entire remaining
   difference. Both END forms print as `("END",)`. Code inspection can
   distinguish their bodies even when evaluation returns the same tuple.

On every graph lower_op in expanded mode emits LIT 7 and END, then RAISE
"unknown operation" and END for an unknown op, then succeeds again.
This checks the failure chunk, without executing it. self_lower produces
the same chunk because it inspects the unchanged lower wrapper. The first
declared seed node passes [SeedGate](../../shear/hosted_bootstrap/seed.py)
on the original only. The gate binds the whole compiler source ID.
Changing LIT to EDIT by reconciliation changes the emitted instruction.
Malformed syntax is rejected. Restoring the text restores LIT and the
printed view but does not restore the original ID. Keep the original graph
for exact rollback.

All 29 corpus examples passed the [existing play and render oracle](../../tests/test_syntax.py)
in all three modes. Fresh parsing changed 13 loaded IDs, including eight
examples with changed link tables. The emitter retained its functions,
links and ID throughout. Each independently prepared emitter produced
identical IR and target provenance for graph(7) with ten admitted nodes.
Injecting JUMP instead of BRANCH at the hosted plan call returned an
empty tuple and translate rejected the successor plan. The same session
then reproduced its original output.

## Recommendation

Use v0 now for review and isolated edit trials. Retain the builders and
pinned graph for reproducibility under [syntax §6](../syntax.md#6-round-trip)
and [D3](../roadmap.md#decision-d3-hosted-execution-route). The compiler
counterexample rules out transparent regeneration today. It says nothing
about all possible source formats. No owner decision is needed for views.
Only if exact source replacement becomes a priority should the owner
choose whether to preserve tuple distinctions explicitly or accept a
reviewed graph migration. Changing existing tuple interpretation could
alter code inspection and invalidate seeds. Defer that choice until
exact replacement is required.
