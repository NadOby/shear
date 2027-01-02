# Questions to ask

**Status: in use.** People and agents check what they think of. This page is for the rest: questions
to ask on purpose about the design, the process and corner cases, and what was found so far.

**Decided:**

Every part of the design and of the process needs a written answer to at least one
question: **why?** Without an answer it is an open point, and not a decision.

## When

**Decided:**

- **After each step** of the [order of work](roadmap_active.md#order-of-work), before the next one
  starts. Why not once a month: a step is when something new can go wrong, and the cost stays in
  proportion to the work. An agent with a fresh context does it, one that did not write the change.
- **In each plan** for a change of the language, the compiler or the process. The plan answers
  the questions that fit and says which cases it leaves out.
- **After a surprise.** If someone finds a case that this page would have missed, add the question.

Each scan also takes one older area, such as identity, cells, activation, the prover, native code,
the tests or the workflow, and asks the questions about it. So in time every part gets its turn.
Note the area and the month under Results.

## Questions about a part of the design or the process

- **Why** is it there? Which problem would come back without it?
- Why this way? What else was considered, and what speaks against this one?
- Does it follow from the [principles](language_principles.md), or does it only happen to be so?
- Who uses it now? If nobody does, why keep it?
- What does it cost: time, room, text to read, rules to remember?
- How would we notice that it is wrong? Is there a test or a measurement?
- What would make us change it?

The answer belongs to the page that describes the part, in a sentence or two. If nobody knows the
answer, write it down there as an open point, and open a ticket if it matters now. Do not invent
a reason afterwards: "it was the first thing that worked" is a good answer if it is true.

## How to scan for corner cases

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

## Questions about corner cases

**One, two, many**

- Does it work for two things that need each other, not only for one that needs itself? For three in
  a circle? For a tree, where each one needs both?
- What about none, exactly one, and as many as the limit allows? One more than that?
- Are two uses of it in one expression, or one inside another, still right?

**Values**

- Is a value that is used in several places handled once, or once for each use?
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
- Can an error of the host come out instead of one of SHEAR? Can `catch` handle it?
- Does the message name the place and say what to write instead? Can the reader do what the hint says
  there, and is the program accepted afterwards?
- Does one error hide others of another kind?

**Around it**

- Does text that is printed and read again give the same graph?
- Do the three routes agree? If one refuses, does the table of instructions say so?
- Does the time or the size double with each small addition?
- Do running a program, `--check` and `shear.explain` give the same verdict?
- What stays in memory after a thousand repetitions?
- Are the sentences with "always", "every" and "at most" still true?
- Does a change in a shared file break a program that did not change?

## Results

Areas asked about so far: steps 1 to 5 of the order of work, and cells and activation (2027-01). Left out:
random programs in native code, `reconcile` for several files, and conversions of cells.

| Case | Found | State |
| --- | --- | --- |
| Functions that call each other, in a circle or in a tree of calls | 2027-01, by the owner | Python machine: works, tests added with [#359](https://github.com/NadOby/shear/issues/359). Native code: works if an argument [limits the depth](experimental/GH-359.md) |
| A chain of helpers where each calls the next one twice: the time to translate doubled with each | 2027-01, by a review | corrected with #359 |
| Names that each stand for the one before in two ways, and circles of ten and more functions: the first doubled the time, the second were refused with a false reason | 2027-01, by a review | corrected with #359 |
| A tree that one function builds and another one walks | 2027-01, with [#359](https://github.com/NadOby/shear/issues/359) | Python machine: works. Native code: refused unless a number limits the walk. [Open](roadmap_active.md#order-of-work) |
| A helper without a limit in its contract, called by a recursion that builds a list: the translator crashed | 2027-01, by a review | corrected with #359 |
| Two functions whose contracts are proven from each other | 2027-01, with the first version of this page | works: a claim is about calls that end, which [is now documented](checked_types.md#1-meaning) and tested |
| A list that is used twice in the next one, and so on: `==`, writing a cell, checking a type and making a closure took twice the time for each level | 2027-01, after step 5 | corrected on the Python machine with [#382](https://github.com/NadOby/shear/issues/382). Native code: `==` of two values that were built separately [still doubles](experimental/GH-359.md) |
| An integer of more than 4300 digits inside a list: `==` gave an error of Python that `catch` could not handle | 2027-01, after step 5 | corrected with [#383](https://github.com/NadOby/shear/issues/383) |
| An update with a literal of 600 levels: worked on the Python machine and failed in Python on the hosted route | 2027-01, after step 5 | corrected with #383 |
| Half of a character in a string (`"\ud800"`), and a byte order mark | 2027-01, after step 5 | corrected with #383: an error with its place, and the mark is left out |
| A cell whose first value does not have its type: `shear.explain` accepted the program, and `--check` said only the first such cell, without its place, and hid the contracts | 2027-01, after step 5 | corrected with [#384](https://github.com/NadOby/shear/issues/384) |
| Fields and `match` on the value of a typed cell: refused, with a hint that nobody could follow | 2027-01, after step 5 | corrected with #384: `place.x` works, and `match` after `let s = shape` |
| The name of a shape that does not exist, and mistakes deeper than three levels: the message did not help | 2027-01, after step 5 | corrected with [#386](https://github.com/NadOby/shear/issues/386) |
| A parameter with the name of a function in another file: refused, and the message did not name the file | 2027-01, after step 5 | still refused, and now it names both files (#386) |
| Several updates in one loop of tail calls | 2027-01, after step 5 | works. A document said that it is refused, corrected with [#385](https://github.com/NadOby/shear/issues/385) |
| Old program states after many updates | 2027-01, after step 5 | they stay in memory, [for a reason that is now written down](activation_model.md#2-activation-as-a-transition) |
| `a <= b` in native code for the largest integer of 64 bits | 2027-01, after step 5 | refused, [now documented](bytecode.md#9-where-each-instruction-runs) |
| Types and functions in four files that need each other | 2027-01, after step 5 | works, test added with #385 |
| Cells and updates inside recursion and `catch` | 2027-01, after step 5 | works, and the Python machine and the hosted route agree. Tests added with #385 |
| Code that a program builds with a name that is no text: the Python machine gave an error that `catch` handles, and the hosted route ended the run | 2027-01, by a review | corrected with [#389](https://github.com/NadOby/shear/issues/389) |
| Data of thousands of levels | 2027-01 | corrected on the Python machine ([#295](https://github.com/NadOby/shear/issues/295)) |
