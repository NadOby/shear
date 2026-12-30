# GH-282 Contracts as constraints with roles

Can the compiler prove enough about ordinary code for contracts to be pleasant to
use? An unproven clause is refused by default, so honest code that ends in Unknown
is the cost to measure. The [executable acceptance](../../tests/contracts_acceptance.py)
states the interface.

## Scope

A contract lists existing [constraints](../constraint_model.md) by role. A requirement
binds the caller, and a guarantee binds the function. A missing clause means any
value. The policies keep their defaults: raise when violated, refuse when Unknown,
and do not activate a breaking update.

The subject is the seven node compiler functions of [GH-277](GH-277.md). `lower`
stays outside with a default contract. Contracts are Python data beside the
program. Nothing in `shear/`, the syntax or activation changes.

## Checking

A fact describes every value an expression can have: its possible kinds, integer
range, length range and, when few, the values themselves. Facts flow through a body
from the requirements. A call contributes the callee's guarantee and never its body.
A recursive call may rely on the guarantee being checked, because that concerns only
calls that return.

| Claim | Satisfied means | Bound party |
| --- | --- | --- |
| requires | every value the argument can have meets the clause | caller |
| guarantees | every value the body can return meets the clause | function |
| operation | the built-in operation cannot raise at this node | function |

Each claim stands alone and never assumes that an earlier one held.
Violated means that no possible value meets the clause, so the node fails whenever
it runs. Everything else is Unknown. Operation claims are counted apart, because
raising is allowed by default.

Each constraint becomes an ordinary SHEAR function from facts to one of the three
results. The declaration stays the source of truth.

Three levels show what each technique adds:

1. `kinds` uses kinds and literal values only.
2. `branches` also learns from the condition of an `if`, on both sides.
3. `ranges` also tracks integer ranges, lengths and `index < length`.

What `kinds` already proves is trivial and is reported so.

## Explanations

An error is a flat list of named facts: contract, clause, parameter, constraint, the
part that failed, what is known, who must fix it and where. An Unknown names the
missing fact. If a constraint on one parameter of the caller would settle it, adding
that constraint must do so. Otherwise it names the expression that no constraint can
describe. A failing input is offered only after a run has reached the failure.

## Updates

An update is checked in two parts: the claims of the new program that depend on a
change, and every call that a running old function can still make against the new
contracts. A running function may hold a result from before the switch, so it is
checked with the old and the new guarantee of each callee together. It may lose no
claim that was satisfied, including an operation that could not raise.

The new program is checked where a body, its contract or a callee's contract
changed. There, a requirement or guarantee that is not satisfied refuses the update
if its body or clause is new, or if it was satisfied before. An Unknown that the old
program already had does not block an unrelated change. Running functions come from
the frames the runtime already holds. A refusal leaves the runtime unchanged.

## Solved results

A map stores a decided result under the constraint, the facts used and the checker
version. It counts hits, and misses that a stronger stored fact would have answered.
An Unknown caused by an exhausted budget is never stored.

## Acceptance

1. **Checkers.** On facts of one value a generated checker agrees with the existing
   evaluator. On facts of several, Satisfied and Violated hold for all of them.
2. **Soundness.** A separate interpreter runs the compiler and random programs. No run
   contradicts a claim. Planted wrong rules must be caught by the same comparison.
3. **Usefulness.** Small programs with one intended technique each get the stated
   verdict at each level. A higher level never loses a decided claim.
4. **Compiler.** Report every claim by level and the Unknowns by missing fact. No
   count is required. That is the result.
5. **Errors.** Three planted violations and one missing fact name the right clause,
   party and node.
6. **Weakened guarantee.** Only the claims of dependents are checked again.
7. **Running caller.** The update is refused, then accepted after the caller finishes.
   Without the check the same update makes the running caller fail.
8. **Solved results.** The map never changes a verdict. An exhausted budget gives
   Unknown, and a later check with enough budget decides.

## Interpretation

A wrong Satisfied or Violated fails the trial. A large share of Unknown on honest
calls is a valid result and shows which facts contracts must be able to state. The
seven functions take loosely shaped tuples, so the trial says little about records or
variants. The owner decides the next step.
