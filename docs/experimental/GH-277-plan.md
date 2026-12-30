# GH-277 One native image of the node compiler

Can the [GH-274](GH-274.md) translator produce one image that compiles every
compiler descriptor, without a heap and without seeing a descriptor? The
[executable acceptance](../../tests/native_compiler_acceptance.py) states the
added interface. The GH-274 [Plan](GH-274-plan.md) still governs values,
errors, statuses, stack and the rule that the translator selects behavior from
instructions and never from names.

## Scope

One image holds `compile_node`, `lower_op`, `upper`, `evals`, `child`,
`seq_code` and `named_tail`. `lower` stays an untranslated callee, so expanded
mode refuses when it needs a child. `self_lower` stays out. Python supplies
inputs and compares results.

## What must be added

| Obstacle | Rule |
| --- | --- |
| A wrong size corrupts memory | Every storage write first checks the end of storage. Failure returns status 6. |
| `concat` onto a loop result | The size routine also reports the kind and length of the result. Reading its contents stays refused. |
| `seq_code` recurses inside `concat` | Treat it as a loop, as described below. |
| `label` calls `lower_op` again | Accept structural descent, as described below. |
| The stack estimate adds exclusive branches | Values of sibling branches do not live together. Count the larger branch. LLVM's own frame report must confirm the bound. |
| Descriptors hold version and state IDs | Tags 8 and 9, stored as entity IDs are and distinct from them |

### Prefix recursion

`f(..) = if c then base else concat(prefix, f(..))` becomes a loop that
appends each prefix, then `base`. This is valid when

- the recursive result is used only as the right operand of that `concat`, and
  the call is the last thing evaluated before the `concat`
- the prefix and `base` are proven tuples, so the kind check after the call
  cannot fail
- an integer parameter advances by a positive literal, and every continuing
  step has already indexed an unchanged parameter with it successfully

The last condition bounds the steps by the length of that parameter. It replaces
the guard `i < len(e)`, which `seq_code` does not have. The order of errors is
unchanged, because hosted evaluation completes each prefix before the call.

Every self call of such a function must have this form, advance the same
parameter and use the same bound.

The hosted machine allows 100,000 waiting calls and then reports a language
error. A native loop has no waiting calls. A prefix recursion of more than
99,936 calls therefore returns `unsupported`. Translated functions may not
nest more than 63 deep. Waiting calls add up, so a prefix recursion that can
reach another one through its prefix, base or callees is refused.

### Structural descent

`label` needs a loop that grows nothing. Every self call must replace the same
parameter by an item of itself. One call at a time is not enough: two calls that
swap parameters can repeat a state forever. Values are finite and acyclic, so the
descent ends. Hosted items of a string are strings without end, but reading one
is unsupported in native code.

## Storage

There is still no heap. The size routine runs before the first write. A loop
result that is copied into a larger tuple leaves its first copy behind. This is
allowed once. For every compiler function the predicted size must be at most
twice the bytes of the result that lie in storage, and every predicted byte must be
written. The unused copy is reclaimed with the caller's storage.

The predicted size is not trusted for safety. `image.limited` names a second
entry for each function that skips the comparison of prediction and capacity and
shares every other instruction with the ordinary call. With any smaller
storage it must return status 6 at the write that does not fit, having written
nothing outside.

Status 6 can leave storage partly written. Inputs stay unchanged and
a retry with enough storage succeeds.

## Acceptance

1. **Fixed image.** Build once from the seven functions. Record its hash before
   drawing a seed.
2. **All descriptors.** Compile each of the 948 seed descriptors natively. The
   result must equal the hosted run and, once decoded, the chunk that Python
   lowering gives. The count must match the seed manifest.
3. **Every operation.** Compile generated descriptors for every node kind,
   `label`, `invalid` and unknown operations, with missing, extra and wrongly
   typed operands, in node mode, expanded mode and other modes. Every node of the
   seven functions must run at least once in a matching case.
4. **Direct calls.** Exercise `seq_code` with up to 10,000 operands, every start
   index and wrong kinds. Check both sides of the recursion limit. The hosted run is
   quadratic there, so that result is computed and its formula checked at 50.
5. **Storage.** Apply the GH-274 write measurement and protected pages to every
   case, plus the size bound above.
6. **Checked writes.** For sampled cases call the limited entry at every
   8-byte capacity below the prediction. A descriptor refused for its last
   bytes must show earlier writes, and a retry in that storage must succeed.
7. **Stack.** Every frame is static and at most 4096 bytes. The sum of
   LLVM's reported frames along the deepest call path must fit 16 KiB.
8. **Changed compiler.** Change an opcode, an operand order and the prefix step
   in the compiler source. A rebuilt image must follow the hosted run, and the
   loader must refuse the old image.
9. **Refusals.** Refuse a prefix recursion with a zero step, one whose steps never
   index the bound, one that reaches another, a self tail call without progress,
   two calls that undo each other and nesting beyond 63. Controls that differ
   only in the step must translate and match.
10. **No regression.** The GH-274 acceptance and both files of tracked unseen
    functions still pass.
11. **Unseen functions.** After the translator is frozen, an independent
    reviewer supplies new functions with prefix recursion, appended loop results
    and structural descent.

Report native and hosted time for the 948 descriptors. No threshold applies.

## Interpretation

The candidate fails if it needs a descriptor, an entity name or a declared
limit, or if any mismatch remains. A pass means the node compiler runs natively
for its own source. Python would still translate the compiler, build descriptors, admit
chunks and run the resulting program. It would not establish a permanent
layout or a memory policy for retained values.

## Work

Extend `experiments/native_functions.py`. Its size should grow by less than half.
The reasoning tier designs and reviews. The coding tier implements.
