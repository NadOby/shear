# Corner cases

**Status: in use.** People and agents test what they think of. This page is for the rest: a list of
questions to ask on purpose, and what was found so far.

## When

**Decided:**

- **After each step** of the [order of work](roadmap_active.md#order-of-work), before the next one
  starts. An agent with a fresh context does it, one that did not write the change.
- **In each plan** for a language or compiler change. The plan answers the questions that fit and says which
  cases it leaves out.
- **After a surprise.** If someone finds a case that this page would have missed, add the question.

## How

1. Take what changed since the last scan, and the features that it touches.
2. Go through the questions. Write the smallest program for each answer that has no test yet.
3. Run it on each [route](bytecode.md#9-where-each-instruction-runs): the Python machine, the
   machine written in SHEAR and native code. Compile it with both compilers, which must agree.
4. Sort the results:

| What happens | What to do |
| --- | --- |
| the routes agree and the result is right | add a test if the case is not covered |
| a route refuses it with a clear message | note it below, and check that the documents say so |
| a wrong result, a crash, an endless run or an unclear message | open a ticket with the program |

Spend at most a few hours on one scan. Stop when the questions are done, and say which were left out.

## Questions

**One, two, many**

- Does it work for two things that need each other, not only for one that needs itself? For three in
  a circle? For a tree, where each one needs both?
- What about none, exactly one, and as many as the limit allows? One more than that?
- Are two uses of it in one expression, or one inside another, still right?

**Values**

- Empty lists, lists in lists, a value shared by two places, a list of 100,000 items, a hundred
  thousand levels.
- 0, -1, the largest and smallest number of 64 bits, and the next one after each.
- `true` next to `1`, an empty text, a text with characters beyond ASCII, `none`.

**Together with other features**

- Does it work inside an `if`, a `let`, a `closure`, a `quote`, a `catch`, a `match` case?
- With a function that is called through a value?
- With a function that has a contract, one that has none, and one whose contract is too weak?
- When the program is in several files? When two names are the same?

**Programs that change themselves**

- A function is replaced while calls of it still wait, or while a closure or a value holds it.
- The replacement fails its check or its trial, or breaks the contract of a caller.

**Contracts**

- Can functions that call each other prove a false claim from each other, for example because no
  call ever ends?
- What does the checker say if a claim is true but it cannot prove it?

**When it goes wrong**

- An error in the middle: what has changed by then, and can the program go on?
- Too little room, too deep, too long, never ending.
- Does the message name the place and say what to write instead?

**Around it**

- Does text that is printed and read again give the same graph?
- Do the three routes agree? If one refuses, does the table of instructions say so?
- Does the time or the size double with each small addition?

## Results

| Case | Found | State |
| --- | --- | --- |
| Functions that call each other, in a circle or in a tree of calls | 2027-01, by the owner | Python machine: works, tests added with [#359](https://github.com/NadOby/shear/issues/359). Native code: refused, planned in the same ticket |
| A chain of helpers where each calls the next one twice: the time to translate doubled with each | 2027-01, by a review | corrected with #359 |
| Two functions whose contracts are proven from each other | 2027-01, with the first version of this page | works: a claim is about calls that end, which [is now documented](checked_types.md#1-meaning) and tested |
| Data of thousands of levels | 2027-01 | corrected on the Python machine ([#295](https://github.com/NadOby/shear/issues/295)) |
