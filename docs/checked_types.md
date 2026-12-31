# Checked Types

**Status: implemented** (GH-302). The [plan](experimental/GH-302-plan.md) and the
[acceptance](../tests/test_checked_types.py) state the scope.

The types on a function line are the first contract that SHEAR checks. They are proven
before a program runs. This is the *requires* and *guarantees* part of the
[contract model](contract_model.md) for calls. Every other clause keeps its default.

    fn take(items: tuple, count: int in 0..) -> tuple:
        slice(items, 0, count)

## 1. Meaning

**Decided:**

- A parameter without a type accepts anything. A function without a result type
  promises nothing.
- Types say what a *successful* call receives and returns. A call may always fail.
- Loading, activating and trying a program need every claim below to be Satisfied.
  Violated and Unknown refuse it, as for cells.

| Clause | Claim | Who must fix it |
| --- | --- | --- |
| `requires` | an argument satisfies the type of its parameter | `caller` |
| `guarantees` | what the function returns at this place satisfies its result type | `function` |
| `arity` | the call has the right number of arguments | `caller` |
| `removed` | a function with types that running code calls still exists | `caller` |
| `signature` | the types belong to a function with these parameters | `function` |

The checker looks at functions that have types or call one that has. It reads the calls in
the code, since a link table that was edited apart need not list them. Programs without
types on function lines are not looked at.

## 2. How a claim is proven

**Provisional:**

Which facts the checker keeps. It may learn more later. It must never accept a program
that breaks its types when it runs.

The checker follows the code of a function once. It keeps a *fact* for each name: a set
of alternatives that covers every possible value. A fact may cover too much. Then a claim
is Unknown and the program is refused, although it would run.

Facts come from literals, the types of parameters, cells and results, tuples that are
built, joined, sliced and read, and ranges through `+`, `-` and `*`. A condition teaches
about the names in it and their parts:

| Condition | What is known where it holds |
| --- | --- |
| `e[0] == "lit"`, so also `match e` | the shapes of `e` that begin with `"lit"` |
| `x == none`, `x == y` | what both sides have in common |
| `n < 5`, `n >= m` | integers, and the range |
| `len(t) == 2`, `len(t) > n` | the number of parts |
| `inspect(x)[0] == "int"` | the kind of `x` |
| `a and b`, `a or b`, `not a` | what follows from the parts |

The same holds after `let op = e[0]`, `let kind = inspect(x)[0]` and
`let ok = inspect(x)[0] == "int"`. A value that was read
from a cell twice may have changed, so testing a cell teaches nothing. Bind it with `let`.

A call of a function without a result type can return anything. Relations between two
names, such as `i < len(t)`, are not kept.

A type that contains itself is compared with another by assuming the claim for the parts of
a value while proving it for the whole. Values are finite, so this is sound.

Large facts are simplified, and a judgement that takes too many steps is Unknown. A fact
holds up to 512 shapes. A shape with an optional field counts twice. Beyond that only the
kinds are kept, so a `match` on a larger type learns nothing and its branches are refused.

## 3. Values from outside

**Decided:**

Some callers cannot be seen. Their arguments are checked when the call happens, with the
constraint evaluator that also checks cells.

- the function that the host starts with `run`, and the call of a `trial`;
- `apply` with a reference to a function;
- calls inside a closure, because nobody declares what a closure receives. A call there
  that can only fail refuses the program.

A failure has the kind `contract_rejected` and `catch` can handle it. So a program asks
for a check at run time with

    apply(ref(f), (x,))

Writing to a cell with a type is the other way.

A value nested too deeply for the evaluator is Unknown and refused. For a list built from
pairs that is about a hundred levels. Cells have the same limit (#295).

## 4. Updates while code runs

**Decided:**

A running function keeps its code, calls the new versions and reads the new cells
([activation_model.md](activation_model.md) section 5). An activation also proves that this
code can go on. Its calls must satisfy the new parameters, and its own result type must
hold with both the old and the new results, since a call may already have returned.

If that fails the update is refused with `running` in the facts. The old version stays
active and the same update can be tried again after those functions have finished. The
check does not know how far a function has come, so a call that is already over can still
block. A function never blocks if its calls and the cells it reads keep their types.

One version can be superseded at a time, so running code always belongs to the version
that is being replaced.

## 5. Errors

`ContractRejected` is an `ActivationRejected`. Its `failures` hold every claim that is not
established. A program sees the first:

    ("runtime", "contract_rejected", facts, (function, node))

The function and the node are the ones to blame. For a refused update they belong to the
program that was refused.

| Fact | Meaning |
| --- | --- |
| `clause` | which claim, as above |
| `contract` | the function whose types make it |
| `parameter`, `constraint` | the parameter and its type, or the result type |
| `failed` | the smallest part of the type that is not established |
| `got` | the kinds that can arrive |
| `result` | `violated` or `unknown` |
| `must_fix` | `caller` or `function` |
| `running` | true if old running code is the reason |
| `failures` | how many claims failed |

A fact that does not apply is left out. The text of the exception says the same for people:

    count of take needs int in 0.. and gets int in -1.. (at main/0.4)

## 6. Limits

- Closures and other function values have no types. Applying one returns anything.
- A running program can change code with `activate`, but not types.
- Checks at run time are not part of the hosted compiler's artifacts or of native code.
  The VM and the compiler written in SHEAR do not know types on function lines.
- The checker is Python, like the rest of the reference model.

`shear/facts.py` holds what is known about values and `shear/contracts.py` follows the
code. `python3 -m tests.checked_types_fuzz [SEED] [PROGRAMS]` writes random typed programs,
updates them while they run and observes every call.
