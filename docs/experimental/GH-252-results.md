# GH-252 · Ordinary G2 staging through the integer literal

Run `python3 -B -m tests.compiler_literal_acceptance --report` with the
[LLVM prerequisites](GH-205.md). The report includes full ordered supplier
records with entity, version, owner, artifact ID and typed chunk representation.

The unchanged 948-descriptor manifest stages `child/0.0` through
`child/0.3` in order. The fourth descriptor supplies `("lit", 0)`.
The checked G1 LLVM producer reads the literal return expression, projects
operand 1 and emits a typed integer field. Following successful exit and
transport closure the host decodes `(("LIT", 0), ("END",))`. The artifact
constructor and ordinary staging consume that exact object with the descriptor's
owner, node and version and the retained G1 compiler's provenance. All 46 native
supplier records match the independent hosted G1 run in order. A separate
replay changes the requested operand to 1 and observes the corresponding
integer result under the same bindings.

## Failure and recovery evidence for [#214](https://github.com/NadOby/shear/issues/214)

A distinct executable exits successfully with a well-framed integer 1
in place of 0. Differential checking reports the descriptor and `$[0][1]`
with expected 0 and observed 1 before the fourth artifact is constructed,
and directs the operator to restore the checked LLVM producer and retry.
Replacing both bindings for `lower_op/0.23` with the bindings from
`lower_op/0.22` is refused before literal producer launch or transport creation.
The diagnostic names the supplier, owner, version and both artifact IDs,
and directs the operator to restore both bindings and retry.

Each failure leaves published sets, reports, active generation, productions,
cells and retained holds unchanged, with the producer gone, transport closed
and failed staging collected. Each restored attempt builds fresh staging
and matches the clean result's artifact IDs, chunks, ordered suppliers,
production and admission trace, and subsequent refusal boundary.

## First incompatible prerequisite and [#213](https://github.com/NadOby/shear/issues/213) coverage

The fifth descriptor (ordinal 4) is `child/0.4`, owned by `child`, version
`739ada5911ed45c62676d742ed93a6cea89907c06f9e9d5f491d24daf0e8e0a6`.
Its operands are `("call", EntityID("lower"), EntityID("child/0.5"))`.
The independent hosted G1 result is:

```python
(("EVAL", EntityID("child/0.5")), ("CALL", EntityID("lower"), 1), ("END",))
```

Its 108 supplier openings, in order with inclusive ranges and repeated
openings preserved, are:

```text
compile_node/0.0–0.4
lower_op/0.0–0.6
upper/0.0–0.3, 0.5–0.8, 0.10–0.13, 0.15–0.18, 0.20
lower_op/0.7–0.14, 0.24–0.27, 0.37–0.40, 0.61–0.64,
         0.88–0.91, 0.111–0.121
evals/0.0–0.19
child/0.0–0.3, 0.6
evals/0.20, 0.0–0.4, 0.21
lower_op/0.122–0.133
```

Prioritize a checked witness for this call before extending ordinary staging.
It must account for the admitted `evals` traversal, nested `child` service,
target identity and computed arity. The discriminator is ordinary staging
of the retained LLVM result with exact hosted parity and all 108 ordered
openings. This prerequisite blocks `child/0.5` and `child/0.6`, whose hosted
argument chunks share the established GH-249 mechanism.

The manifest contains 286 literal descriptors (93 integers, 140 strings,
50 canonical nodes and three nulls). The ordinary native prefix covers one
conditional, one equality, one argument and one integer literal. The
separate nonzero operand replay demonstrates dynamic transport on the same
checked return path. Broader literal coverage remains unproved.

Residual host services include the declared seed, canonical graph and
descriptor construction, identity and provenance checks, checked translation
and LLVM toolchain, retained lifetimes, subprocess transport, generic
decoding, artifact construction, structural admission and staging, and
hosted child execution for the first two descriptors. Independent hosted
G1 remains the oracle. G2 is incomplete and unpublished.
