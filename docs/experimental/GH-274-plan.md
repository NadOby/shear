# GH-274 Input-independent native functions without a heap

Status: draft. Acceptance is not frozen and no implementation exists.

Can admitted SHEAR functions be translated to LLVM once, then run
correctly on inputs the translator never saw, in storage sized before the
call? The [GH-269](GH-269.md) route cannot answer this. Its
[translator](../../experiments/compiler_call_llvm.py) interprets G1 bytecode
in Python for each descriptor shape.

## Scope

Translate `upper`, `evals` and `child` from admitted G1 chunks. `upper`
exercises string comparison and branches. `evals` adds integers, indexing,
a call, a growing tuple and a recursive tail call. In mode 1 `child`
returns its operand. In mode 0 it calls `lower`, which stays untranslated,
so native code stops with an explicit refusal. `lower_op` is the follow-up
that tests whether the translator generalizes.

## Translation

- The translator receives admitted chunks, parameter names and declared
  limits. It receives no descriptor, argument, length, tag or test case.
- It selects behavior from instructions, never from entity names. The same
  code handles all three functions.
- Every branch emits both sides. Native execution makes no callback into
  Python. The object may import only `memcmp`, `memcpy` and `memmove`.
- An unsupported instruction refuses translation and names its node.

## Values

Use a provisional 16-byte cell with a tag and a 64-bit payload. None,
booleans and integers are immediate. Strings and entity IDs point to
length-prefixed bytes and stay distinct types. A tuple points to a count
followed by cells. Integer arithmetic checks overflow and refuses results
beyond 64 bits instead of wrapping, because SHEAR integers are exact.

## Storage

The caller owns inputs and result storage. Native code allocates nothing.
Results may borrow nested values from inputs, so inputs must outlive them.
Inputs are never modified, including `acc`.

The translator classifies each function from its chunks.

| Class | Rule | Here |
| --- | --- | --- |
| Fixed | No growth on any path | `upper`, `child` |
| Computed at entry | A self tail call advances an integer by a positive constant up to the length of an unchanged parameter, and appends a tuple of fixed size on each step | `evals` |
| Unknown | Anything else | Refused without a declared limit |

For `evals` let `k = max(0, len(e) - i)`. The result needs a header and
`len(acc) + k` cells, plus a header and two cells for each of `k` new pairs.
A separate native size function computes this from the arguments. The call
receives the storage and its size, checks capacity before its first write,
then appends in place. The tail call becomes a loop with a fixed frame.
Checked arithmetic covers the size itself.

A declared limit is an obligation and not evidence of use. It is checked
like any other capacity.

## Acceptance

1. **Fixed image.** Build once and record the image hash. Then draw a fresh
   seed, print it and allow replay. All cases use that image.
2. **`upper`.** Compare all four matches, near misses, the empty string,
   non-ASCII text and non-string values with the hosted machine.
3. **`evals`.** Vary operand count from 0 to 10,000, start index, accumulator
   length and element types, including shapes absent from the compiler.
   Compare typed results exactly. Compare language errors for a wrong type
   and a negative index. Mode 0 must refuse at `lower`.
4. **Both sides of every branch** run natively at least once.
5. **Changed code.** Change one admitted literal and separately the loop
   increment. A rebuilt image must match the hosted run of the changed code
   and differ from the original. The old image must be refused as stale.
   Restoring the chunk restores the hash and results.
6. **Exact storage.** The harness fills storage with a pattern and guards
   both ends. Bytes written must equal the prediction. One byte less must
   refuse with storage untouched, then succeed on a clean retry.
7. **Meter faults.** Planted images that write one extra cell, copy the
   accumulator to hidden stack storage, or modify an input must each fail.
   Stack use reported by LLVM must be fixed and independent of input size.
8. **No heap.** Imported symbols contain no allocator.
9. **Unknown size.** A small function that doubles its accumulator on each
   step must be refused without a limit, and accepted with one. A use just
   beyond the limit must refuse.
10. **Name independence.** Renaming the functions and parameters must give
    equal results through the same translator.

Hosted execution is independent of this translator but shares the compiler
source, so it cannot reveal a defect in that source.

## Interpretation

The candidate fails if translation needs an argument or an entity name, if
`evals` storage cannot be derived from its instructions, or if any mismatch
remains. A failure is a useful result when it names the obstacle.
Missing native tools leave the result inconclusive.

A positive result covers three small functions in one storage class. It
does not establish a native compiler, a general size analysis, a permanent
layout, or storage for closures, cells and retained versions.

## Work

One translator module, one native harness, one acceptance module and the
result document, estimated at 500 to 700 lines. Design and Review use the
reasoning tier. The coding tier implements the translator. The economy tier
can prepare input tables. Put a short smoke case in CI only if LLVM tools
are available there.
