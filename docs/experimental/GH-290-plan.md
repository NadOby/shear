# GH-290 Shapes as data

[GH-282](GH-282.md) left 75 claims about the node compiler Unknown. For 72 of them
no constraint could say that a tuple starting with `if` has three more parts. Can
types stored as data beside an unchanged program settle them? The
[executable acceptance](../../tests/shapes_acceptance.py) states the interface.

## Scope

The experiment gains two constraints and names. The language, kernel, syntax,
activation and the checked program stay unchanged.

| Constraint | Satisfied when |
| --- | --- |
| `Part(n, C)` | the subject is a tuple that has a part n, and that part satisfies C |
| `Rest(n, C)` | the subject is a tuple, and every part from n on satisfies C |
| `Named(name)` | the subject satisfies the definition of that name in the program's types |

A shape is a conjunction of a length, a first part and field constraints. A type is a
disjunction of shapes. A type may contain itself only below a part, so checking a
finite value ends. Unbound names are Unknown.

A name is bound to one version of its definition when a program is made. Two programs
can therefore use the same name for different types, and an update can compare them.

## Checking

A fact about a tuple holds cases. Each case has a length range and a fact for each
part. A value read from a constant position stays linked to its tuple, so a test on
it drops the cases that no longer fit. Names inside a fact are opened when they are
read. A value known by name satisfies that name. One name implies another if its
definition does while the parts below are assumed to, which is induction on depth.

Each constraint still becomes a SHEAR function. A named type becomes a function that
calls itself. Facts are finite, so it ends.

`raise("no such shape", x)` is what a `match` would do with a value that none of its
branches takes. It gets a claim with the role "covers". Satisfied means it cannot be
reached. Otherwise the claim is Violated and lists the first parts that can arrive.

## Acceptance

1. **Constraints.** The three constraints agree with a separate reading of the type
   tables. Generated checkers agree with them on one value and are never wrong about
   several.
2. **Soundness.** Generated programs with random types never contradict a claim.
3. **Usefulness.** Small programs get their stated verdicts.
4. **Compiler.** All 948 real descriptors fit the types. At least 64 of the 67
   undecided operations of `lower_op` and all 6 undecided clauses are settled. No run
   contradicts a claim.
5. **Planted mistakes.** Reading one part too many is found for every shape. In a
   copy of `lower_op` that ends in "no such shape", every removed branch is reported
   by its first part, and with all branches the claim is Satisfied.
6. **Updates.** Adding a shape is refused while old code that cannot take it is
   running, and accepted when that code has finished or only passes the value on.
   It is always refused if the new program itself misses the shape. Generated updates
   that are accepted never break a claim that the running function had.
7. **Earlier result.** The frozen GH-282 acceptance and its generated programs pass.

## Interpretation

A wrong Satisfied or Violated fails the trial. Settling fewer claims is a valid
result. `upper` tells its caller something about its argument that no contract here
can state, so up to three operations may stay Unknown. The owner decides the next step.

## Amendments

The acceptance changed after the first implementation existed. Every change is
visible against `cd60552`.

- Generated programs became smaller, because most of a large program never ran. The
  default fell from 300 programs to 100, and criterion 1 from 40 pairs of types to 12
  with lower minimum counts. More seeds replace them.
- `main` usually matches on the result of a call. Without that, only one generated
  update in 40 programs broke anything.
- Planted wrong rules survived, so fixed programs were added.
- `check` gained `search=False`, because looking for missing facts took most of the time.
- Values that cannot be encoded as text are skipped. Criterion 2 counts requirements
  and guarantees together when it asks for every verdict.
- After the review, fields can be a union of types, in generated and fixed programs.
