# GH-298 Types, fields and match in program text

Program text gains names for the shape of data. The code in the graph stays the
same. The [executable acceptance](../../tests/test_types_in_text.py) states the
interface. It covers only what `parse`, `render`, `render_program`, `reconcile` and
the runtime show, so the implementation is free to choose its own structure.

## Text

    type Expr =                                 a variant: one shape for each line
        Lit(value)
        If(test: Node, yes: Node, no: Node)
        Call(target: Node, args: Node...)       a rest field: any number of parts
        Catch(body: Node, kinds?: tuple)        an optional field: the part may be missing
    type Node = entity | Expr                   a union, on one line
    record Edge(to: str, tier: int in 0.., score: int)
    cell best: Edge = ("a", 0, 1)
    fn lower(e: Expr, mode: 0 | 1) -> tuple:
        match e:
            Lit:
                (("LIT", e.value),)
            else:
                ()

A type is one or more of these with `|` between them: `int`, `int in LO..HI`, `bool`,
`str`, `tuple`, `entity`, `none`, `true`, `false`, a number, a string, or the name of a
type. Without a type, a field, parameter or result may be anything.

`type`, `record` and `match` are not reserved. `type NAME` and `record NAME` start a
declaration only at the top level, and `match NAME:` only at the start of a statement.

## Meaning

- Shapes are plain tuples. The first part of `If` is `"if"`: the name with a small
  first letter. A record has no such part, so its first field is part 0.
- Optional fields come after the others. A rest field is the last one and excludes
  optional fields. The error for a wrong order names the field that comes too late.
- The entity `Expr` holds the constraint, with `Named` for types it uses. It checks
  the kind, the length, the first part and every typed field.
- `e.test` is `e[1]`, and a rest field `e.args` is `e[2:]`.
- `If(a, b, c)` is `("if", a, b, c)`, with the number of parts checked. It prints as a
  tuple.
- `match e:` is `if e[0] == "lit":` and so on, in the order of the text. Without
  `else:` the last case is `raise("no_shape", e)`.

## What is known about a name

Parser and printer use the same rules.

- A parameter has its declared type. A `let` has the type of its value if that is a
  typed name, a typed field or a call of a function with a declared result. A copy of a
  name also has its shape, if that is known.
- A record has its fields everywhere. A variant has the fields of one shape inside
  its `match` case, and inside the block of `if e[0] == "lit":`. The same holds for
  `op == "lit"` after `let op = e[0]`.
- A new `let` with the same name replaces everything known about the old one.
- A closure knows the types of what it captures. Quotes and `fn` values know nothing.

## Storage

A second entity beside each type holds a relation with the names of its shapes and
fields. A second entity beside each function with types holds a relation with the types
of its parameters and its result. Both are ordinary data that `load` keeps. Names that
do not fit the constraint or the parameters are ignored, and the code prints as today.

## Printing

`render_program` prints types, then cells, then functions. Fields and `match` appear
only where parsing them gives the same code again. The comment
`# not checked yet: types of parameters and results` stands above the first function
that has such types. Types of cells are checked by the runtime, as before.

## Errors

Each is a `SourceError` at the token in question.

| Text | Message contains |
| --- | --- |
| a type that is not declared | `unknown type 'X'` |
| a field where the type is not known | `the type of 'e' is not known here` |
| a field of a variant outside a case | `'e' may have any shape of 'Expr' here` |
| a field that the shape does not have | `'If' has no field 'x'` |
| `match` on something that is not a variant | `match needs a variant` |
| a shape that the type does not have | `'Expr' has no shape 'X'` |
| a shape twice in a match or a type | `'Lit' is already` |
| a match without all shapes and without `else:` | `match does not cover` and the missing names |
| a wrong number of parts for a shape | `'If' takes 3 parts` |
| a field twice | `duplicate field` |
| an optional or rest field in the wrong place | `must come last` |
| a type that contains itself outside a field | `contains itself outside a field` |

`reconcile` refuses to add, remove or change types and signatures, as it does for
cells. An update that changes them needs the checks of the next ticket.

## Acceptance

1. Programs without types parse and print as before. All golden records pass.
2. Generated programs with types have exactly the code of the same program written
   with numbers. Printing and parsing gives the same code, types and text again.
3. Every error in the table is raised with its position.
4. Renaming a field in the stored names changes the text and not the code.
5. `lower_op` written with types and `match` gives the same result as today's for all
   recorded compiler inputs, in both modes.
6. A cell with a type refuses content that does not fit.

Then the work stops for the owner to judge real code.
