# GH-302 Check the types of parameters and results before activation

`fn take(items: tuple, count: int in 0..) -> tuple:` becomes a promise that SHEAR
proves before the program runs. The [executable acceptance](../../tests/test_checked_types.py)
states the behavior. It covers only what `Runtime`, `run` and `reconcile` show, so the
implementation is free to choose its own structure.

## What is proven

A program is checked when it is loaded into a `Runtime`, activated or tried.

| Claim | Holds for | Who must fix it |
| --- | --- | --- |
| **requires** | each argument of each call of a function with types | the caller |
| **guarantees** | the result of each function with a result type | the function |
| **arity** | the number of arguments of each such call | the caller |
| **removed** | a function with types that running code still calls exists | the caller |
| **signature** | the names on the function line fit the function | the function |

Only Satisfied is accepted. Violated and Unknown refuse the program, as they do for
cells. A parameter without a type may be anything, so passing it on to a typed
parameter is Unknown until the caller declares or tests it. Raising an error is always
allowed. Code that can never run makes no claim.

A function is checked if it has types or calls a function that has. All others are left
alone, and so are programs without types.

## What the checker knows

It follows the code once and keeps the possible values of each name.

- The types of parameters, cells and results of called functions, and literals.
- What tuples are built from, and the parts of a tuple with a known shape.
- What a condition says about a name or a part of it: `e[0] == "lit"` and so `match`,
  `n == 0`, `n < 5`, `len(t) == 2`, `inspect(x)[0] == "int"`, and `and`, `or`, `not`.
- Ranges of integers through `+`, `-` and `*`.

It does not guess what a function without types returns.

## Values from outside

Some calls cannot be seen in advance. Their arguments are checked when the call happens,
against the same types. A failure is an ordinary error that `catch` can handle.

- The host starts a function with `run`, or a `trial` does.
- `apply` calls a function through a reference.
- Code inside a closure calls a function with types. Nobody declares what a closure
  receives. A call there that can only be wrong is still refused before activation.

So `apply(ref(f), (x,))` is also the way to ask for a check at run time.

## Updates while old code runs

A running function keeps its code but calls the new versions. The update is refused if
a running function could then pass a value that the new version does not accept, or
receive one that its old code does not expect. The old version keeps running, and the
same update can be tried again when that function has finished. Cells count too: old
code reads the cells of the new version.

If nothing that the running function relies on has changed, it does not block the update.

## Errors

`ContractRejected` is an `ActivationRejected` with all failures. A program sees the first
one as `("runtime", "contract_rejected", facts, where)`, with `where` naming the
function and the node to blame. The facts are

`clause`, `contract` (whose promise), `parameter`, `constraint`, `failed` (the
smallest part that is not met), `got` (the possible kinds), `result` (`violated` or
`unknown`), `must_fix` (`caller` or `function`), `running` (true if old running code is the
reason) and `failures` (how many there are). A fact that does not apply is left out.

The message for people names the same things in text. It is not part of the value.

## Text

`reconcile` accepts new, changed and removed types and function lines together with the
code. Changing cell declarations stays refused. The comment about unchecked types
disappears from printed programs.

## Not in this step

`with { ... }`, a verbose mode, contracts for closures and other function values, types
inferred for functions without them, relations between two parameters, and the compiler
written in SHEAR, which does not learn these checks. The checker is written in Python like
the rest of the reference model. A checker generated as an ordinary SHEAR function comes with
the contract block, where programs can add their own clauses.

## Amendments

- A result is judged at each place where the function ends, not for the function as a
  whole. The first acceptance test of a wrong result expected `unknown` and now expects
  `violated`, with the node at fault.
- The random programs make more mistakes, so that enough of them are refused.

## Acceptance

1. The acceptance tests pass, including refused updates that later succeed.
2. No accepted random program breaks a type at run time, on its own or across an
   update. Every call that the machine makes is observed.
3. `lower_op.shear` is accepted with types on every function that calls it. Its changes are
   listed in the result.
4. Programs without types behave as before, and all golden records of programs pass.
5. Loading the typed compiler takes less than two seconds longer than before.
