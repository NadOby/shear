# Checked Types and Conditions

**Status: implemented** (types GH-302, conditions GH-304). The
[plan](experimental/GH-302-plan.md) and the acceptance of the
[types](../tests/test_checked_types.py) and of the [conditions](../tests/test_with_block.py)
state the scope.

The types on a function line are the first contract that SHEAR checks. They are proven
before a program runs. This is the *requires* and *guarantees* part of the
[contract model](contract_model.md) for calls. Section 7 adds conditions between
parameters. Every other clause keeps its default.

    fn take(items: tuple, count: int in 0..) -> tuple:
        slice(items, 0, count)

## 1. Meaning

**Decided:**

- A parameter without a type accepts anything. A function without a result type
  promises nothing.
- Types say what a *successful* call receives and returns. A call may always fail.
- A claim does not say that a call ends. `fn f(n) -> int in 5..5: f(n)` is accepted, because it never
  returns anything else. The same holds for functions that call each other.
- Loading, activating and trying a program need every claim below to be Satisfied.
  Violated and Unknown refuse it, as for cells.

| Clause | Claim | Who must fix it |
| --- | --- | --- |
| `requires` | an argument satisfies the type of its parameter | `caller` |
| `guarantees` | what the function returns at this place satisfies its result type | `function` |
| `arity` | the call has the right number of arguments | `caller` |
| `removed` | a function with types that running code calls still exists | `caller` |
| `signature` | the types belong to a function with these parameters, and the function owns all of its code | `function` |

The checker looks at functions that have types or call one that has. It reads the calls in
the code, since a link table that was edited apart need not list them. Programs without
types on function lines are not looked at.

In a program with types, each function must own [all of its nodes](graph_form.md#4-node-identity-and-ownership). Program text
always gives such a graph, but one built by hand may not. Why refuse it? The checker looks at the nodes that a function owns, so it
would miss a call in other code, or a change of it. The hosted route refuses to run such code too.
Defining the function again gives it code of its own.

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

A call of a function without a result type can return anything.

Comparisons of integers also leave a *relation* between sums, such as
`i - len(t) + 1 <= 0`. The sums are made of names, lengths, parts, results of calls and
products of two unknown numbers. The length of a tuple that is built, joined or sliced is a
sum too. Its first 32 items are known as well, as far as their places are certain: `[x, ...s]`
starts with `x`, followed by the items of `s`, and `s[1:]` starts with `s[1]`. What follows a part of
unknown length is not known. A number times itself is not negative. A claim about integers holds if its
opposite contradicts the relations, the ranges and the promises of the calls that are involved. So after
`a < b`, the value `b - a` is an `int in 1..`. Products of sums are multiplied out, up to 16 parts.
The exact value of a product with more than 65,536 binary digits is forgotten, only its sign stays. Why: squares of squares double the
length each time, and a check must not take as long as the program.

The same holds for the parts of a value that is built, down to four levels: after `if n <= s.stock:`, the
record `State(s.stock - n, s.gone)` keeps a type with `stock: int in 0..`. Without this, a program had to give
the field a weaker type to be accepted ([#377](https://github.com/NadOby/shear/issues/377)). It does not
hold for an item behind a part of unknown length, as in `[...all, State(a - b, 0)]`, for one that is joined
to a named list, as in `p ++ [a - b]`, for the items after the first 32, and for an inline `if` as a part.
There a function with a result type, such as `State`, can make the item. Only the shapes of a type that can
still fit are tried, and the first proof that gives up ends the search, so that a type with hundreds of
shapes takes little time.

A guarantee may say something else in each case, as `result == none if x == none else result <= x`.
Each case may hold several conditions, joined with `and`.
A proof learns the guarantees of the calls before it again, also for each case that it looks at. This
needs calls that have certainly happened: after `let a = f(x) if d else x`, the guarantee of `f`
says nothing in cases.

Tests with `==` and `!=` are remembered for values of any type. After `if a == b:`, a function
that requires `a == b` can be called. Two values are also equal if they are made in the same
way, such as two times `(x, 1)`, and no value differs from itself. Of two different tuples one is not empty.

The arithmetic is exact for integers that are only added, except that it may give up. It
keeps up to 64 relations and 64 equations, and a proof that needs too many steps is Unknown. A product of two
unknown numbers is one unknown number.

A type that contains itself is compared with another by assuming the claim for the parts of
a value while proving it for the whole. Values are finite, so this is sound.

Tests that are joined with `and` and `or` may be long. Conditions inside each other, such as an
inline `if` in the test of another, teach something down to 12 levels.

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

An argument that fits its type is remembered, so the same content is normally held to the type
only once for each parameter and version. Conditions are checked at each call. Nothing is
remembered if the host gives evaluators, a budget or a context of its own, because their answers
may change. The number of remembered arguments is limited.

A failure has the kind `contract_rejected` and `catch` can handle it. So a program asks
for a check of one call at run time with

    apply(ref(f), [x])

A function asks for it for all its calls with `on_unknown: check` (section 7).
Writing to a cell with a type is another way.

Data may be nested to any depth, such as a linked list with thousands of items. Cells take
them too.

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
| `condition` | the condition of the `with` block, as code, instead of the two above |
| `failed` | the smallest part of the type or condition that is not established |
| `got` | the kinds that can arrive |
| `result` | `violated` or `unknown` |
| `must_fix` | `caller` or `function` |
| `running` | true if old running code is the reason |
| `gave_up` | true if a question about integers in this claim took too much work, so the claim may still hold |
| `failures` | how many claims failed |

A fact that does not apply is left out. The text of the exception says the same for people:

    count of take needs int in 0.. and gets int in -1.. (at main/0.4)
    pick needs i < len(items), but i is 5; len(items) is 2 (at main/0.0)

If a list breaks its type, the text also says which item does. `item [1][2]` is item 2 of item 1. For lists
inside each other it gives the outermost wrong item and the innermost one, and leaves out those in between,
because they only repeat that the item is wrong. Each step looks at all that is inside, so in large data the search
ends before the innermost one, and names the last one it found:

    s of area needs Shape and gets tuple; item [0] is "Circle", not "circle" | "dot" (at area/0.0)
    l of total needs Links and gets tuple; item [2] is tuple, not Links; item [2][2][1] is "x", not int (at total/0.0)

## 6. Limits

- Closures and other function values have no types. Applying one returns anything.
- A running program can change code with `activate`, but not types.
- Checks at run time are not part of the hosted compiler's artifacts or of native code.
  The VM and the compiler written in SHEAR do not know types on function lines.
- What the checker knows about one list holds at most 2000 alternatives, and a part counts in each
  place. So a tree that one function writes out with more than about eight lines like
  `let b = Node(a, a)` is refused: its inner parts are forgotten. Build it with a function that
  declares its result. Why a limit: without one, such lines would double the work each time.
- The checker is Python, like the rest of the reference model.

`shear/facts.py` holds what is known about values, `shear/linear.py` decides about sums
([method and limits](experimental/GH-322.md)) and
`shear/contracts.py` follows the code. Each proof about sums is a list of steps that a small checker
[confirms](experimental/GH-391.md), so a mistake in the search cannot make a false claim pass. That page also
says what must still be trusted. `python3 -m tests.checked_types_fuzz [SEED]
[PROGRAMS]` writes random typed programs, updates them while they run and observes every
call. `tests.conditions_fuzz` does the same with conditions.

## 7. Conditions and policies

    fn copy(e: tuple, i: int in 0.., acc: tuple) -> tuple:
        with {
            requires: i <= len(e),
            guarantees: len(result) == len(acc) + len(e) - i,
        }
        if i < len(e):
            copy(e, i + 1, [...acc, e[i]])
        else:
            acc

**Decided:**

- `requires` is about the arguments of a call and adds to the types of the parameters. The
  body may rely on it.
- `guarantees` is about the result and adds to the result type. The body must establish it
  at every place where the function returns. Callers may rely on it.
- `on_unknown` says what happens to a call whose requirements are Unknown. The default is
  `refuse`. With `check` the program is accepted, and the arguments are checked when the
  call happens, as in section 3. A call that is certainly wrong is refused in both cases.
- A clause that is left out has its default. An unknown clause is an error.

A condition holds if it is true. If it cannot be evaluated, as `a[0] == 1` for an empty
`a`, it does not hold. A condition is a pure expression: it calls no function and reads no
cell. [syntax.md](syntax.md) lists what it may contain.

`on_unknown: check` does not cover guarantees. They must always be proven.

**Provisional:**

- The check at run time is an ordinary SHEAR function whose body is the condition. It is
  made when it is needed first and runs on its own. The types of the arguments are checked
  before it by the constraint evaluator. A proven call runs no check.
- An old running function that calls a newer version of a function with `on_unknown: check`
  is always checked. What was proven about it belongs to the old version.
- A condition is stored in the `signature` relation as code in the input format. It is not
  made of graph nodes, so an edit of a condition replaces all of it.
- The checker does not claim that the operations in a body succeed. `requires: i < len(e)`
  makes `e[i]` safe, but nothing refuses an `e[i]` that is not.

**Open:**

Which form the policies for a violation and for an update that breaks running code get. They have their defaults: a structured error, and the update is refused and can be
tried again.

## 8. Explaining a program

This prints the contract of every function and what the checker did with each claim. Names of
functions may follow [the files of the program](syntax.md#9-running-a-program), to see only those.

```sh
python3 -m shear.explain programs/graph.sr programs/shared/graphs.sr reachable
```

```text
    relies on
        reach_from  returns "full" | Nodes; result == "full" or len(found) <= len(result) and ...
    call reach_from(graph, [start], 0, 1, steps - 1, limit)  (at reachable/0.4)
        graph: Graph       gets Graph       proven by its type
        steps: int in 0..  gets int in 0..  proven by its type
        i <= end             proven
```

**Decided:**

- A contract is printed in full. Each clause is `written` in the program or a `default`.
- `relies on` lists the promises of other functions and the types of cells that the proofs may use. A
  function without a result type `returns anything`.
- Each part of a condition joined with `and` has its own answer. A part may rely on the parts before it,
  as if they held, except one that contradicts what is known. So look at the first refused part first.
- `python3 -m shear --check` is shorter: it says only what is wrong, with [line and column](syntax.md#9-running-a-program).
- It also works for a program that is refused, and says which claims are the reason. The verdict is
  always about the whole program, with the first values of its cells. So it is the same as that of
  `python3 -m shear`.
- Explaining never changes what is accepted. `shear/explain/` follows the same walk as the checker and
  writes down its claims.

| Answer | Meaning |
| --- | --- |
| `proven by its type` | everything that can arrive has the type |
| `proven by what is known about integers` | the relations between integers show it |
| `proven since this place is never reached` | the conditions before it contradict each other |
| `proven` | a part of a condition that holds here |
| `checked when it happens` | a call in a closure, or one that `on_unknown: check` allows |
| `refused` | not established, with the reason at the end of the function |

`explain(state)` gives the same as data, and the text is a view of it. The command ends with status 0 for
an accepted program, 1 for a refused one and 2 if there is nothing to explain.

**Provisional:**

- The wording and the layout.

A call of a function that is a value (`apply`) or with other definitions (`trial`) is listed without
claims, since the checker does not know what will run. If what is called has a contract, its arguments are checked
when it happens. Code that the types rule out is not listed at all.

It does not list what can go wrong inside a body, such as an `e[i]` that is out of range, since the
checker makes no claim about that (section 7). It names the promises that a proof may use, not
those that one proof did use.
