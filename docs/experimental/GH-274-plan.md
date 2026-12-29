# GH-274 Input-independent native functions without a heap

The owner approved this direction on 2026-12-29. The
[executable acceptance](../../tests/native_functions_acceptance.py) states the
interface and uses a [separate harness](../../tests/native_functions_harness.py)
that the implementer does not edit.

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

- The translator receives admitted chunks and parameter names. It receives
  no descriptor, argument, length, tag or test case.
- It selects behavior from instructions, never from entity names. The same
  code handles all three functions.
- Every branch emits both sides. Native execution makes no callback into
  Python. The object may import only `memcmp`, `bcmp`, `memcpy`, `memmove`
  and `memset`. Compiler flags are pinned and recorded.
- The translator must not read any other file, the environment, or start a
  process. `check` may read only `library`.
- An unsupported instruction refuses translation and names its node.
- An untranslated callee is a refusing exit that yields no value.
- The loader compares chunk digests embedded in the image with the admitted
  chunks and refuses a stale image before any call.

## Domain and values

Supported values are None, booleans, 64-bit integers, strings, entity IDs
and tuples of these. `e` must be a tuple when `evals` reads it. Other
indexable kinds, other value kinds and wider integers get a distinct
`unsupported` refusal, never a language error or a wrapped result. A
top-level argument that is or contains an unsupported value gets this
refusal before every other outcome, including when `k = 0` and before a
language error. A string is a supported value, but `evals` refuses it as
unsupported when it reads the length or an item of `e`. The
harness encodes strings as UTF-8 with `surrogatepass`. Tuples holding lone
surrogates are excluded as `mode`, because hosted equality raises a host
encoding error on them. Only the default call depth limit is covered.

Use a provisional 16-byte cell with an 8-byte tag and an 8-byte payload,
aligned to 8 bytes. None, booleans and integers are immediate. Strings and
entity IDs point to length-prefixed bytes and stay distinct types. A tuple
points to an 8-byte count followed by its cells. There is no unwritten
padding. The returned root cell is separate from result storage and
excluded from its size.

## Storage

The caller owns inputs and result storage. Native code allocates nothing
and never modifies an input, including `acc`. Results may borrow from
inputs, image constants and result storage. All three must outlive the
result, including after a stale image is replaced. Storage must not
overlap anything reachable from the inputs.

The translator classifies functions from their chunks, considering only
paths that complete. Classes compose through calls.

| Class | Rule | Here |
| --- | --- | --- |
| Fixed | No recursion on any completing path. The size is constant: zero, or that of the tuples of fixed size the path builds | `upper`, `child`, both zero |
| Computed at entry | A self tail call advances an integer by a positive literal `s` up to the length of an unchanged parameter and appends a tuple of fixed size on each step | `evals` |
| Unknown | Anything else, including a zero, negative or computed step | Refused |

For `evals` let `k = 0` if `i >= len(e)`, otherwise
`k = ceil((len(e) - i) / s)`. When `k = 0` the function returns `acc`
unchanged, whatever its supported kind, and needs no storage. Otherwise the result
needs a count and `len(acc) + k` cells, plus a count and two cells for
each of `k` new pairs.

A native size function returns a size, a language error or a refusal. It
checks in hosted order: `i` is an integer, `e` has a length, the bound,
`acc` is a tuple, the first index is valid. Errors that the hosted run
raises before growth must win over a capacity refusal. Size arithmetic is
checked and overflow returns `unsupported`. When a path reaches an
untranslated callee, the size function may return that refusal or the
predicted size, and the call may leave storage partly written. Its refusal
names the exact call site. The call verifies capacity before its first
write and then appends in place. The tail call becomes a loop that computes every new
argument before assigning any.

Declared limits for functions of unknown size are deferred to a separate
ticket. Growth that cannot be sized at entry also cannot promise to leave
storage untouched when it refuses.

## Acceptance

1. **Fixed image.** Build once and record the image hash. Then draw a fresh
   seed, print it and allow replay. All cases use that image.
2. **Comparison.** Canonicalize both results before comparing them exactly.
   Compare language errors by origin, kind, detail, function and node.
3. **`upper`.** Cover all four matches, near misses, the empty string,
   non-ASCII text, an entity ID spelled like a match and other kinds.
4. **`evals`.** Vary operand count from 0 to 10,000, start index, accumulator
   length and element types, including shapes absent from the compiler.
   Cover a wrong kind for each argument, a boolean and a negative index,
   and a non-tuple `acc` with and without remaining items. Mode `False`
   returns operands. Mode 0 refuses at `lower` only when an item remains
   and only after the hosted checks that precede the call.
5. **Both sides of every branch** run at least once. Coverage comes from
   the hosted trace of cases whose native result matched.
6. **Changed code.** Edit a program of the three functions with a stub
   `lower`, whose unedited chunks equal the compiler's, and admit it again.
   Change one literal and separately the loop step. A rebuilt image must
   match the hosted run of the changed code and the size rule for that
   step. The loader must refuse the old image.
   Restoring the chunk restores the hash and results.
7. **Exact storage.** The harness measures writes itself and never reads a
   count from the image. It repeats each case with complementary fills,
   takes the union of changed bytes and places storage against protected
   pages. The union must equal the predicted extent. Capacities of zero, one
   byte less and eight bytes less must refuse with storage untouched,
   then succeed on a clean retry. Reading past `e` or `acc` must fail.
8. **Fixed stack.** LLVM must report every frame as static and at most 4096
   bytes. The native call graph must be acyclic, with no `.data` or other
   writable section. The 10,000-operand case must pass on a small
   guarded stack. All nested native frames together must fit 16 KiB.
9. **Planted faults.** An extra cell, a hidden stack copy of the accumulator
   and a modified input must each fail.
10. **Unknown size.** Refuse to translate a function that doubles its
    accumulator on each step.
11. **Unseen functions.** After the translator hash is frozen, Review
    supplies functions the implementer has not seen: another step, a
    three-cell element, swapped operands, a different bound parameter,
    renamed entities, a function without recursion and an unsupported
    shape. The hash covers every file the translator process loads outside
    the standard library and committed `shear/`. No edit to those files is
    allowed before these run. At least one comparison and one refusal that
    names the expected node are required.

Hosted execution is independent of this translator but shares the compiler
source, so it cannot reveal a defect in that source.

## Interpretation

The candidate fails if translation needs an argument or an entity name, if
`evals` storage cannot be derived from its instructions, if the unseen
functions need translator changes, or if any mismatch remains. A failure is a useful result when it names the obstacle.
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
