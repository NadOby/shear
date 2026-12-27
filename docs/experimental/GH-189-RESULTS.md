# Direct LLVM fault detection (#189)

The [frozen matrix](GH-189-PLAN.md) at 51c80a9 detected all five
planted faults. The experiment covers the two #184 graphs only.
Run from the root at 65110e4 with Python 3.14.10 and clang, llvm-as,
opt and llc 23.1.7 on Linux. Capture both streams for failure evidence.

```sh
python3 -m experiments.llvm_campaign > smoke.log 2>&1
SHEAR_CASES=32 python3 -m experiments.llvm_campaign > heavy.log 2>&1
SHEAR_SEED=0 python3 -m experiments.llvm_campaign > replay.log 2>&1
```

Explicit seeds override the case budget. The maximum is 256 seeds and
each subprocess has 30 seconds. Each seed supplies 21 CLI rows per
revision including a final clean retry. Twelve also exercise both language
routes. Builds are shared across inputs. Only the first seed exercises the
mutants, once per campaign, with four additional clean CLI retries.

| Seeds | Builds | Clean CLI | Language executions | Mutant CLI | Wall seconds |
|---|---:|---:|---:|---:|---:|
| 0 | 6 | 46 | 48 | 7 | 27.77 |
| 0–31 | 6 | 1348 | 1536 | 7 | 40.12 |

Times include setup and concurrent local checks.

Seven rejections include four rehashed branch chunks (swapped or duplicate
targets on each graph), two clean graph(8) refusals and one later offset
refusal after weakening the graph gate. The last is a validation kill
because the expected rejection site changed. No tool ran on these paths.
Restoring the registry allowed clean builds of both revisions.

Seed 0 generated -492867650. On graph(7) the unsigned comparison,
inverted branch and wrong helper return each printed -492867650 instead
of -492867643. Each reduced to one argument `-1` printing `-1` instead of
`6`. The missing tag guard printed `1` for `true` instead of reporting
wrong_kind. All four passed assembly and verification, exited zero and
had empty stderr. The exact replay above also checks restored results.

No survivors, invalid IR, timeouts or infrastructure failures occurred
in either campaign. Separately, llvm-as rejected a deliberately mismatched
i1 return in an i64 function and the classifier distinguished that diagnostic
from an injected tool failure. Unexpected diagnostics fail closed.
The harness reports the failing row and replay context. Reduction here
uses fixed single-input witnesses for the planted faults, with no general
shrinker for unforeseen failures. The exercise measures neither arbitrary
compiler correctness nor full chunk validation in admitted SHEAR (#181).

Review found that a missing program.ll also matched the original filename
check. Run `python3 -m unittest experiments.llvm_diagnostics` to distinguish
a missing input from malformed IR using real assembler diagnostics. This
failed before the fix and passed after requiring a source location or
explicit verifier failure. The change only affects failed tool calls.
