# Can seeded observations detect silent direct LLVM errors?

Freeze before measurement against #184 at 6aa9b34 (unchanged at 73e3b25).
The 49 tests.mutation_catalog.TARGETS are shear/ modules including hosted
bootstrap and compiler examples. None covers experiments/llvm_emitter.py.
Keep catalog, engine, existing oracles, golden records and production fixed.

Provisional experiment only. For each seed and n in 7,9 expect signed
32-bit inputs x to print x+n below zero and x otherwise with newline,
status zero and empty stderr. Compare ordinary and admitted results too.
Include extrema, neighbors, both signs, zero and random magnitudes.
Both booleans must yield wrong_kind (native 1 and frozen diagnostic).
Malformed spelling, arity and overflow must yield 2. Errors print no
stdout and malformed inputs have empty stderr. Retry cleanly.

Isolate five emitter source mutations, one at a time at n=7.
Change both token and matching mirror for slt to ult and swapped branch
labels so template checks cannot mask execution. Return %y instead of
%sum in offset. Each must verify and print -1 instead of 6 for -1.
Bypass the boolean tag check (compare zero with zero) and require
successful integer output instead of wrong_kind. Extend the translator
allowlist to 8. Require graph(8) to escape the subset gate and reach
offset rejection, never credit that later rejection as proper admission.
Also reject integrity-consistent invalid branch targets at chunk validation
before tools. Require clean rebuild and replay after rejection.

Fail on any survivor, unexpected rejection, invalid IR, timeout or tool
failure. These cannot establish a semantic kill. Review replay, counts,
layer attribution and recovery independently. Success only establishes
sensitivity to these faults on this subset.
