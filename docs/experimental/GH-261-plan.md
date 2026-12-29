# GH-261 Checked literal transport Plan

Baseline `b2ba0313cba19677e5e71c3bdf2196c810ab98e0`. Under roadmap D4
and the language principles on lifetime, test whether the retained G1 LLVM
producer can carry a checked None operand through ordinary G2 staging.
The provisional six-slot literal profile uses an N tag and an 80-byte
payload containing ASCII N followed by 79 zero bytes. Check the entire
operand in LLVM and the entire result field in the decoder. Only the
literal operand gains this representation. Keep the existing profiles,
identity fields, result bounds and storage lifetime. The retained compiler
supplies the instructions.

Run `python3 -B -m tests.compiler_checked_literal_acceptance --report`.
Pack the actual ordinal 39 descriptor, verify all slots and identity fields,
and compare the decoded chunk after producer exit and transport closure
against a separate hosted compiler session. Require LIT None then END
and exact positional equality of 46 five-field supplier openings. Stage
the exact retained chunk with version-bound admission and preserve the
previous 39 admissions. Prohibit host lowering and activation.

Change the produced None field to a valid integer zero at ordinal 39.
Require one typed difference at `$[0][1]`, descriptor identity including
owner and version, and the action to restore the checked LLVM producer
before retrying. Require the same supplier trace and refusal before
construction, admission or production events at ordinal 39. Reject
noncanonical None result padding directly. Require producer exit,
transport closure, discarded staging and preserved runtime, published
sets, reports and production bindings. A fresh restored traversal must
reproduce artifact identities, exact typed chunks, ordered openings,
events and the boundary with fresh artifact and chunk objects.

Continue to the first unsupported descriptor without skipping entries.
Report its ordinal, identity, operands, checked refusal and recovery
action together with the independent hosted result and ordered openings.
A positive result admits at least 40 of 948 descriptors with the refusal
and recovery witnesses above. A mismatch or inaccessible witness leaves
the experiment incomplete. Replay frozen GH-257 and GH-260 acceptance.
Review these claims independently at the implementation head.

G2 stays unpublished and inactive. No C11 expansion or permanent ABI,
heap, syntax, semantics or backend decision is in scope. Cross-cutting
coverage and diagnostics remain with #213 and #214.
