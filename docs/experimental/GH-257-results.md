# GH-257 · Ordinary G2 staging through checked calls

Replay with Python 3.14 and the LLVM tools listed in
[GH-205](GH-205.md):

```sh
python3 -B -m tests.compiler_literal_acceptance --report
python3 -B -m tests.compiler_call_acceptance --report
```

[GH-252](GH-252-results.md) stages four of 948 descriptors on
`b8f222d2586eaf28739fcddfa2afc32b989f4a14`. This experiment extends the
ordinary G2 staging prefix to 29. Each exact decoded native chunk is
handed to the existing artifact constructor and admitted into temporary
staging after the producer exits and the transport closes.

| Ordinal | Descriptor | Result | Ordered openings |
| ---: | --- | --- | ---: |
| 4 | `child/0.4` | `EVAL child/0.5; CALL lower 1; END` | 108 |
| 5–6 | `child/0.5`, `child/0.6` | `ARG x; END` each | 50 each |
| 7 | `compile_node/0.0` | `EVAL compile_node/0.1; EVAL compile_node/0.4; CALL lower_op 2; END` | 134 |
| 29 | `evals/0.5` | Hosted `CALL evals 4` after four child evaluations | 186 hosted |

The checked translator specializes the admitted control flow by opcode,
operand types and transport width. It unrolls the bounded `evals`
traversal, emits runtime length checks for the taken and terminating
branches, and emits the accumulated child results as typed rows. LLVM
counts the populated operand slots and subtracts the offset from the
admitted length expression to produce the call arity. The call target
comes from the typed descriptor field. The compiler's retained hosted
`child` service still resolves each child in mode 1.

The native entry reopens suppliers in translated instruction order.
Hosted child openings enter that same stream synchronously at each
service invocation. The independent hosted compiler trace validates the
result after exit. The retained argument translator supplies one
executable for `child/0.2`, `child/0.5`, `child/0.6` and the later
argument descriptors. The frozen witness checks typed results and every
ordered supplier record for ordinals 4–29, including the hosted boundary.

## Failure and recovery

Separate well-framed LLVM mutants change the first call target from
`lower` to `lower_op` and its arity from one to two. The differential
refusal reports the descriptor, mismatch path and recovery before
constructing its artifact. Replacing both required `evals` bindings
produces a supplier, version and artifact diagnostic before launch.
The replay compares published sets, reports, active versions, productions,
cells and holds before and after each failure. It checks process exit,
transport closure and collection of failed staging. Each fresh recovery
matches artifact identities, chunks, ordered openings, production and
admission trace, and the same capacity refusal.

## Boundary and next discriminator

Ordinal 29, `evals/0.5`, needs six operand slots. The four-slot transport
refuses the descriptor in ordinary staging before encoding, launch or
artifact construction. Its hosted result and 186 ordered openings are
available as a discriminator. G2 remains incomplete, unpublished and
inactive.

Proposed P1 milestone 3 follow-up under
[#213](https://github.com/NadOby/shear/issues/213) coverage. First validate
a bounded transport that can carry the six slots and resulting rows and
trace. Then stage this descriptor with its exact four-child result and
all 186 ordered openings, and locate the next refusal. Reuse
[#214](https://github.com/NadOby/shear/issues/214) for transport failure
diagnostics and recovery evidence.

Residual host services include the declared seed, descriptor construction,
retained binding checks and lifetime management, LLVM toolchain,
subprocess transport and decoding, structural admission and staging, and
the hosted child helper. The checked translation and transport are
experiment scope under D3–D5.
