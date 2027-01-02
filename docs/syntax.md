# Text Syntax, Version 0

**Status: implemented** (roadmap.md task 11; extended by tasks 17 and 20) in
the `shear/syntax` package. The acceptance tests are `tests/test_syntax.py`;
`tests/test_syntax_units.py` pins each construct,
`tests/test_error_handling.py` covers the error-handling forms, and
`tests/test_types_in_text.py` covers types, fields and `match`, and
`tests/test_lists_in_text.py` covers lists, shapes in capitals and conditions. Section 8
lists what the implementation had to decide.

Programs have been written as nested tuples. This step adds a human source
view (syntax_notes.md, Direction A): `parse` reads text into the input
format, which `load` turns into graph form, and `render` prints graph form
back as text. The graph stays authoritative; text is a projection.

`parse` itself is import-only: parsing text produces input-format state and
does not infer continuity with an existing graph. Editing an existing program
uses `reconcile(state, text)`, specified in `name_resolution.md`: it resolves
the edited text and expresses the change through `lang.define`, so task 13's
continuity inference applies. Cell declaration edits remain outside the
current reconciler.

## 1. Programs

**Decided:**

A program text is a sequence of declarations:

    type NAME = TYPE
    type NAME =
        SHAPE(FIELD, ...)
        SHAPE
    record NAME(FIELD, ...)
    cell NAME: TYPE = LITERAL
    fn NAME(PARAM[: TYPE], ...) [-> TYPE]:
        [with { CLAUSE: VALUE, ... }]
        BLOCK

`LITERAL` is a data literal (section 3).
Each declared name is an entity with that `EntityID`. A declaration may be
used before it appears. A function's links
relation is created from the global names its body uses; programs never
write links.

Either bound of `int in LO..HI` may be left out for a `None` bound
(`int in 0..`), and `entity` is `IsKind("entity_id")`. The code that
`activate(f = ...)` or `trial(..., f = ...)` installs into a global function
`f` is resolved through the links of `f`, so the global names in the quote or
`fn` body it is built from are also links of `f`. Names that only compute the
code (a call such as `emit(n)`, or the inside of `unquote(...)` and
`literal(...)`) are links of the enclosing function only. A target that only
`base` declares keeps its links.

**Types.** `TYPE` is one or more of these with `|` between them:

    int  bool  str  tuple  entity      a kind (`IsKind`)
    int in LO..HI                      an integer range (`IntRange`)
    none  true  false  5  "text"       exactly this value (`OneOf`)
    NAME                               a declared type (`Named`)

A field, parameter or result without a type may be anything. One part stands
for itself; several make an `AnyOf`. Declaring a type called `int`, `bool`,
`str`, `tuple` or `entity` needs backquotes. A type cannot contain itself
outside a field.

A **shape** is a plain tuple. In a variant (`type NAME =` with an indented
block) its first part is the shape's name with a small first letter, or the
name itself if it is in capitals and has at least two of them: `Eval` stands for
`"eval"` and `EVAL` for `"EVAL"`. A shape without fields has no parentheses. A
`record` has one shape without such a part, so its first field is part 0.

    name          a field of any value
    name: TYPE    a typed field
    name?: TYPE   an optional field: the part may be missing
    name: TYPE... a rest field: any number of parts

Optional fields come after the others. A rest field is the last one and
excludes optional fields. Shape names and field names are unique.

The entity `NAME` holds the constraint. It checks the kind, the length, the
first part and every typed field. The entity `NAME.names` holds a `type`
relation with the names of its shapes and fields. A function with types has
the entity `f.signature`, a `signature` relation with the types of its
parameters and result. Both are ordinary data that `load` keeps. The parser
and the printer ignore names that do not fit the constraint or the parameters.

Types of parameters and results are proven before the program is activated
([checked_types.md](checked_types.md)). The runtime checks the types of cells.

**The `with` block** is the first statement of a declared function and adds to its
contract ([checked_types.md](checked_types.md) section 7).

    requires: CONDITION       about the parameters
    guarantees: CONDITION     about the parameters and `result`
    on_unknown: refuse        or `check`

`requires` and `guarantees` may each appear several times. Their conditions are joined as
`and` joins them: `requires: a` and then `requires: b` is `requires: a and b`, and `b` may rely
on `a`. `on_unknown` appears at most once. An unknown clause is an error. A condition is an
expression that uses only names, literals, comparisons, `and`, `or`, `not`, an inline `if`,
arithmetic, `len`, parts, fields, slices, `++` and `inspect`. The clauses are stored in the
`signature` relation after the types, conditions as code in the input format. `with` is an
ordinary name wherever no `{` follows it. A block that text cannot say prints as a
comment. That happens if `result` is also the name of a function or cell, if a parameter in a
condition has the name of a shape or record, or if a stored condition holds a value that text cannot write, such as bytes. An edit of
such a text with `reconcile` is refused, because it would remove the block unseen.

Indentation is by spaces, consistent within a block; tabs are rejected.
`#` starts a comment to the end of the line.

Between `(` and its `)`, `[` and its `]`, or `{` and its `}`, a line may end anywhere. The
indentation of the next lines, blank lines and comments mean nothing there. The last part of
such a list may have a comma after it. A bracket that is never closed is an error at that
place, reported before any other error in the text.

### Decimal conversion

The Python reference tools honor the interpreter's decimal conversion
limit in both directions. A sign does not count toward the digit limit.
With a limit of 640, a 640-digit cell initializer round trips exactly.
A 641-digit initializer fails during tokenization. Printing that value
from a graph admitted under a higher limit also fails. Both operations
raise host `ValueError` identifying the configured limit. A subsequent
small program still round trips. These are tooling diagnostics outside
SHEAR execution.

Admission depends on the host setting. A fixed ceiling would exclude
values accepted on more permissive hosts, and a guarantee above the
host limit would require bypassing its safeguard. The tools leave the
setting unchanged. Exact arithmetic has no corresponding decimal width.

The limit is only about text. Comparing, storing and checking integers of any size works in a
running program, and so does code with such a literal that a program makes for itself. Why: the
identity of a value is made from its decimal digits, so the reference model writes the digits of
such a number in parts. What a program means must not depend on a setting of the host.

## 2. Names

**Decided:**

Inside a function, a name is a parameter, a `let` name (section 4), a
declared global, or a name of the `base` state (section 7). A name that is
both local and global is a `SourceError`. Uses:

    counter                 read of a global cell
    counter = e             write of a global cell (a statement)
    counter += e            the same with counter + e, and -= with counter - e
    f(a, b)                 call of a global function
    g(a, b)                 apply, when g is a parameter or let name
    ref(f)                  a reference to global function f
    code(f), linksof(f)     code and links of global function f

Assigning to a parameter or let name, reading a function as a value
without `ref`, and calling a cell are `SourceError`s. These names are
reserved and cannot be declared bare: `fn cell let if elif else true false none
quote unquote literal function activate trial label raw ref code linksof
apply len item slice concat closure captures catch raise and or not`. `record`
cannot name a declaration, but may name a parameter or `let`; `record(a, b)`
is always the operation. `type`, `record` and `match` are not reserved: `type
NAME` and `record NAME` start a declaration only at the top level, and `match
NAME:` only at the start of a statement. In backquotes
(`` `catch` ``) they are ordinary names, which a declaration, parameter,
`let`, closure parameter or closure capture may use where it does not clash
with a global.

## 3. Expressions

**Decided:**

    1  -1  true  false  none  "text"   literals (strings as JSON strings)
    [a, b]  [a]  []                    list of values, a tuple
    [a, ...b, c]                       a list with all parts of b in it (below)
    (a, b)  (a,)  ()                   older spelling of a list
    a + b  a - b  a * b                add, sub, mul
    a < b  a == b                      lt, eq
    a <= b  a > b  a >= b  a != b      spellings of the two above (below)
    a and b  a or b  not a             spellings of an if (below)
    x if c else y                      inline if
    t[i]  a ++ b                       item, concat
    t[a:b]  t[:b]  t[a:]               slice
    len(t)
    item(t, i) concat(a, b) slice(t, a, b)    older spellings
    apply(f, args)                     applyv: call f with a tuple of args
    function(params, body)             a function value from computed parts
    fn(x, y): EXPR                     a function value with a literal body
    closure(x, y) captures(a, b): EXPR executable lexical closure
    quote(EXPR)                        code as data, with holes (below)
    label(NAME, EXPR)                  a labelled node (graph_form.md §9)
    activate(TARGET = VALUE, ...)      TARGET is f, or f.label for a node
    trial(f(args), TARGET = VALUE, ...)
    catch(EXPR)                        catch every SHEAR failure
    catch(EXPR, "kind", ...)           catch only the named failure kinds
    raise(KIND, DETAIL)                fail with a program error
    raw(DATA)                          an input-form expression, verbatim
    e.FIELD                            a field of a typed value
    Shape(a, b)  Shape  Record(a, b)   a list of that shape

Precedence, lowest first: inline if; `fn` and `closure`; `or`; `and`; `not`;
comparisons (not chained); `+`, `-` and `++`; `*`; `t[i]` and `e.FIELD`; calls and
atoms. Parentheses group.

**Lists.** SHEAR has one kind of list, the tuple. `...b` puts all parts of `b` at that place.
It adds no operation. The parts are joined with `++` from left to right:

    [a, ...b]             [a] ++ b
    [...a, b]             a ++ [b]
    [a, b, ...c, d]       [a, b] ++ c ++ [d]
    [a, ...(b ++ c)]      [a] ++ (b ++ c)

`[...a]` alone is an error, because it is `a` itself. The three dots stand together. They
belong to lists only, not to calls or data literals. `[` directly after a value is an index.

`t[i]` may follow any atom, so `f(x)[0][1]` reads an item of an item. It
cannot be assigned: values are immutable.

**Fields and shapes.** `e.FIELD` is `e[i]`, where `i` is the position of the
field. A rest field is `e[i:]` and needs a parameter or `let` name before the
dot. `If(a, b, c)` is `("if", a, b, c)` and checks the number of parts; a
record adds no first part. A shape without fields is written without parentheses, as `POP`
for `["POP"]`. A name that means a shape or a record and also a local name, a cell or a
function is an error where it is used, because the text could mean either.

The parser and the printer use the same rules for what is known about a name:

- A parameter has its declared type. A `let` has the type of its value if that
  is a typed name, a typed field or a call of a function with a declared
  result. A copy of a name also has its shape, if that is known.
- An item of a rest field has the type that the field declares. With
  `record Edges(all: Edge...)` and `l: Edges`, `l[i].to` and `l.all[i].to` work for any
  `i`, because every item is an `Edge`. If other parts come before the rest field, `l[i]`
  could be one of them, and the first part of a variant counts too. There `i` must be a
  number from the rest field on, or the field must be named, as in `p.steps[i].to`. An item
  can be matched after `let e = l[i]`. A slice itself has no known type, because no declared
  type names a part of a list. So after `let m = l.all` or `let m = l[1:]`, `m[i].to` is an error.
- A record has its fields everywhere. A variant has the fields of one shape
  inside its `match` case, inside the block of `if e[0] == "lit":` and to the
  right of `e[0] == "lit" and`. The same holds for `op == "lit"` after
  `let op = e[0]`.
- A `let` in another block may use the same name again. Nothing is then known from the other one. In one
  block, and in the blocks inside it, a name cannot be given again (section 4).
- A field may have a reserved word as its name, as in `e.function`.
- A closure knows the types of what it captures. Quotes and `fn` values know
  nothing, and there `If(a)` calls a parameter `If`: types never change the
  meaning of code as data.
- A read of a cell has the type of the cell, so `place.x` works after `cell place: Point = [1, 2]`. Why:
  every write is checked, so the cell never holds anything else. For `match` read the cell once, as in
  `let s = shape`, because the cell may change between two reads.
- `type N = T` is another name for `T` in declarations. Fields and `match` need
  `T` itself.

**Shorter spellings.** These add no operations. Each stands for the form on
the right, and `render` prints the shorter one.

    a and b      b if a else false
    a or b       true if a else b
    not a        false if a else true
    a != b       false if a == b else true
    a <= b       a < b + 1
    a >= b       false if a < b else true
    a > b        false if a < b + 1 else true
    t[:b]        slice(t, 0, b)
    t[a:]        slice(t, a, len(t))
    c += e       c = c + e
    c -= e       c = c - e

- `a` always runs before `b`. `and` and `or` skip `b` when `a` decides.
  They group to the right.
- `<=` and `>` rely on comparisons being of integers. A `b` of another kind is
  reported by `add`, not `lt`. `b + 1` is computed.
- `t[a:]` reads `t` twice, so `t` must be a parameter or `let` name. `t[:]`
  is `t[0:]`.
- `c = c + a + b` is not `c += a + b`, which adds `a + b` first.
- An `if` prints as `and` or `or` only when its last operand may be a truth
  value. For a block that must show: a comparison or another connective. A
  block that calls a function there stays a block.

**Catch and raise.** `catch(EXPR)` is the source form of

    ("catch", EXPR)

and a filtered catch

    catch(EXPR, "wrong_kind", "out_of_range")

is the source form of

    ("catch", EXPR, ("wrong_kind", "out_of_range"))

The filter names are syntax metadata rather than expressions. They must
therefore be string literals; for example `catch(EXPR, kind)` is a
`SourceError`, even if `kind` is a local whose value happens to be a string.

The graph-form rule remains authoritative for validity: a filtered catch
requires a non-empty tuple of distinct non-empty strings. A malformed form
represented through `raw(...)` builds invalid code and fails as specified in
error_handling.md rather than acquiring a separate syntax meaning.

`raise(KIND, DETAIL)` takes ordinary expressions. They are evaluated in that
order. The runtime requirement that `KIND` evaluate to a non-empty string is
a language rule, not a parsing rule; see error_handling.md.

**Closures.** `closure(PARAM, ...) captures(NAME, ...): EXPR` is the source
form of the canonical input form

    ("closure", (PARAM, ...), (NAME, ...), EXPR)

Captures are explicit: the syntax does not infer free variables. Every
capture must name a parameter or `let` binding in scope where the closure is
created. Parameters and captures are each unique, and the two sets may not
overlap.

Only the declared captures and the closure's parameters are in lexical scope
inside its body. Other locals of the creating function are not visible.
Captures are by value when the closure is created; the caller's scope does
not participate when it is later invoked. See closures.md.

An empty parameter list and an empty capture list are both valid:

    closure() captures(): 1

A closure may itself capture another closure or function reference because
captures are ordinary runtime values.

A closure inside `quote(...)` is not supported by version 0 syntax and must
be represented with `raw(...)`, as for `fn` inside a quote.

**Apply.** A call whose head is a simple local name renders naturally as

    f(a, b)

and parses to variadic `apply`. The general source form

    apply(value, args)

takes the arguments as one tuple and parses to `applyv`.

When rendering a variadic `apply` whose callable is not a simple local name,
the renderer normalizes it to the general form by packing its operands into
a tuple. For example:

    ("apply", ("add", ("arg", "x"), ("arg", "x")), ("lit", 1))

renders as:

    apply(x + x, [1])

Parsing that text yields `applyv`; rendering it again gives the same text.
The text projection therefore preserves behaviour and reaches a textual
fixpoint without preserving the exact input-form operation.

**Quote.** Inside `quote(...)` and the body of `fn(...):`, code is data.
`unquote(e)` is a hole filled with the code `e` evaluates to, and
`literal(e)` is a literal node whose value is what `e` evaluates to
(`("lit", ("unquote", e))`). Outside a quote, both are `SourceError`s.
Inside a quote, a declared global cell or function resolves as outside
(read, write, call), and any other name is a parameter of the code being
built (`arg`); local names of the enclosing function are not visible.
The expression inside `unquote(...)` or `literal(...)` is back in the
enclosing function, so its parameters and let names are visible there.

**Data literals** (cell initial values, and the argument of `raw`) are
ints, `true`, `false`, `none`, strings and lists of data literals. Shapes and `...` are not
data.

## 4. Blocks

**Decided:**

A block is one or more statements, one per line; its value is the value of
the last. Statements are expressions, cell writes, `let`, block `if` and
`match`:

    let y = e               binds y for the rest of the block
    let y = counter = e     the value may be a cell write, a statement too
    if c:                   block if; the else part is required
        BLOCK
    else:
        BLOCK

`elif d:` replaces an `else:` whose block is only an `if d:`. The chain ends
with one `else:`. It is another way to write nested `if`, not a new operation.

`match` takes a parameter or `let` name with a variant type:

    match e:
        Lit:
            BLOCK
        Neg:
            BLOCK
        else:
            BLOCK

It is `if e[0] == "lit":`, `elif e[0] == "neg":` and so on, in the order of the
text. A shape appears once. Without `else:` the cases must name every shape,
and the chain ends with `raise("no_shape", e)`.

A name keeps its value. So a `let` with a name that is already in scope, which also includes the parameters,
fails when it runs (`let name 'a' is already in scope`), and `--check` says so before (section 9). It is no
error in the text, because the graph can hold such a `let` and the text shows every graph. Blocks that do not
contain each other, such as the two parts of an `if`, can use the same name.

A `let` must be followed by at least one statement. Several statements
make a `seq`; a `let` wraps the rest of its block.

A closure may capture a parameter or any `let` name already in scope at its
creation point. A later `let` is not visible to an earlier closure.

`catch` and `raise` are expressions and therefore need no statement-specific
form. A caught expression may contain ordinary side effects; catching a
failure does not roll them back (error_handling.md).

## 5. Rendering

**Decided:**

Rendering semantics.

**Provisional:**

Layout.

`render(state, function)` prints one function of a graph-form state as an
`fn` declaration ending with a newline, and `render_program(state)` prints
every type as a `type` or `record` declaration, then every cell as a `cell`
declaration, one per line, then every function, each in `EntityID` order,
separated by one blank line. A cell or type that the syntax cannot write is a
comment; so is a type whose stored names do not fit its constraint. The parts
of a union print in a fixed order, with type names last. Bodies are indented by
four spaces. Names are printed as the current target entity names, so
renaming a function shows in the text of its callers. A name that is not an
identifier, or is reserved, is printed in backquotes, `` `name.x` ``, which
the parser accepts anywhere a name is expected.

A line of more than 100 characters breaks inside parentheses and lists. The longest
group opens first, then the next longest, until each line fits or no group is
left. The parts stand four spaces deeper. The parts of a list have one line each, with a
comma after the last one. Other parts stand together on one line if they fit, or else on
one line each:

    [
        EVAL(child(e.of, mode)),
        TUPLE("slice"),
        END,
    ]

An index does not open. A part that is still too long
opens in the same way. Some lines stay long: a line without a group that has
at least 8 characters inside, a line that starts right of column 77, a comment
and a line with a leaf that the syntax cannot write.

Rendering never fails: anything the syntax cannot express, such as an
`invalid` node, a record in a literal, or a quote template that is not code,
is printed as `raw(...)`. Rendering chooses one form where several parse to
the same behaviour: a block `if` for a statement and the last statement of a
block, the inline form elsewhere; `elif` for an `if` alone in an `else`;
the shorter spellings of section 3; `quote(...)` for a literal whose value is
well-formed code; and the general `apply(value, tuple)` form where a
variadic `apply` cannot be printed as a local call.

Lists print in `[ ]`. Lists joined by `++` print with `...` if at least one of them is
written out. All of them keep `++` if the shorter text would give other code: if a list that
is written out is empty, or if two of them stand side by side.

A list prints as a shape if its first part is the literal text of the shape's first part and
the number of the other parts fits. This follows from the list and the declared types alone,
so a list that has this form by chance prints so too. A name that also has another meaning
is not used for it. A local name, cell or function with the name of a shape prints as
`raw(...)` where it is read or called. Data and code in a quote print as plain lists.

A condition prints one line for each part that `and` joins at the top.

`e.FIELD` and `match` appear only where parsing them gives the same code
again. `match` stands for an `if` chain in statement position on
`e[0] == "tag"`, where `e` has a variant type and the tags are different shapes
of it. A repeated or foreign tag ends the `match`, and the rest goes to
`else:`. If the cases cover all shapes and the last part is exactly
`raise("no_shape", e)`, there is no `else:`. An `if` that prints as `and` or
`or` stays so. Fields do not print inside quotes and `fn` values.

A well-formed catch renders as either

    catch(EXPR)

or

    catch(EXPR, "kind", ...)

A filtered catch whose filter payload is not a non-empty tuple of distinct
non-empty strings is not widened into source syntax; it falls back to
`raw(...)`. `raise` renders as `raise(KIND, DETAIL)`.

A well-formed closure renders as

    closure(PARAM, ...) captures(NAME, ...): EXPR

when all captures are in the enclosing lexical scope and the body can be
represented by version 0 syntax. Otherwise the smallest enclosing
unrepresentable expression falls back to `raw(...)`.

## 6. Round trip

**Decided:**

Text round-trips by behaviour and by text, not by exact input form (a
tuple of literals and a literal tuple, for example, parse to different
tuples that behave the same):

- every corpus example, with its functions rendered and parsed back, passes
  its scenarios;
- rendering a parsed program gives back the same text;
- a typed program has the same code as the same program written with numbers;
- corpus examples not tagged `self-modification` render without `raw`;
- the closure corpus examples `make_adder` and `compose` render and parse
  without losing their explicit captures;
- the task-20 error examples render and parse with their `catch` filters and
  `raise` expressions intact;
- a general variadic `apply` may normalize to `applyv`, but its rendered text
  is then a fixpoint.

## 7. API

    parse(text, base=None) -> State
        the input-format state for the declarations in text; with base (an
        input-format state), also every entity of base that text does not
        declare, except the links relations of functions text declares, and
        names resolve against base too (so functions can be replaced)
    render(state, function) -> str
    render_program(state) -> str
    SourceError(ValueError)
        with .line and .column (1-based), .file, .hint (what to write instead, or
        None) and .others (the errors of later declarations)

Package `shear/syntax` (`lexer`, `parser`, `printer`, `layout` for line breaks,
`types` for type descriptions and what is known about names, and `forms` for
input-form helpers; parser and printer both use the last two), built on
`shear.lang`.

## 8. Implementation notes

**Decided:**

Found while making the corpus round-trip, adding closures and adding
program-visible errors.

- One statement per line. A line continues only inside brackets: there is no
  continuation after an operator or with a backslash. A tab
  anywhere outside a string or comment is a `SourceError`.
- `raw(DATA)` is verbatim: in code it is the expression, in a quote it is a
  piece of the template. The link names inside it are registered as links of
  the function, and `render` prints them as the current target names. A leaf
  the syntax cannot write, such as an entity or a function value, is printed
  in angle brackets, which the parser rejects, so it is visible, never
  silently changed.
- Rendering replaces the smallest piece that cannot be written by `raw`: a
  `let` or `seq` in expression position, a cell write anywhere but a
  statement or a `let` value, a `let` that is not last in its block, an
  unknown link, and a name that is both local and global. Inside a quote the
  whole `quote(...)` becomes `raw`, since a template is one piece of data.
- In a quote template, link names are printed as they are (the code built
  from the template resolves them through its own function) and must be
  names of the program. A quote inside a quote, `fn` inside a quote and
  `closure` inside a quote are not in version 0: the parser rejects them and
  the renderer prints `raw`.
- A literal that holds code prints as `quote(...)`, one that holds a tuple of
  data as a tuple, so `("lit", ("lit", 1))` and `quote(1)` are one text.
- `fn(params): body` is printed for a function value whose parameters are a
  literal tuple of names and whose body is a quote (or a literal of code);
  every other function value prints as `function(params, body)`.
- Closure syntax keeps capture declaration explicit rather than inferring
  free variables. This mirrors the canonical semantic form and prevents the
  source projection from introducing an independent capture-inference rule.
- A variadic `apply` with a simple local head prints as ordinary call syntax.
  Any other callable head is normalized to `apply(value, tuple)`, which
  parses as `applyv`; this intentionally preserves semantic/textual
  round-trip rather than exact input-form identity.
- `catch` filter names are string literals, not expressions. This keeps the
  source form aligned with the graph form, where the filter is node metadata
  rather than an evaluated child.
- A malformed catch that exists through `raw` is rendered as `raw` rather
  than normalized into valid catch syntax.
- Corpus: every example renders without `raw` except `instrument`, whose
  template writes a cell (`("write", "hits", ...)`), which the syntax has no
  form for inside a quote.

## 9. Running a program

```sh
python3 -m shear programs/basic.sr                  # lists its functions
python3 -m shear programs/basic.sr factorial 5      # prints 120
python3 -m shear programs/basic.sr sum_from '[1, 2, 3]' 0 0
```

A program can be in several files. Name all of them, before the function:

```sh
python3 -m shear programs/graph.sr programs/shared/graphs.sr reachable '[[1], [2], []]' 0 1 5
```

**Decided:**

- The files together are one program with one global scope, as if their text were in one file. Their order
  means nothing. There is no new syntax, and a file does not say which others it needs.
- A file holds whole declarations. A name is declared once in all files together, and the error names
  both places.
- An error in the text names its file. The program itself does not know the files.
- So a parameter cannot have the name of a function in another file, as in one file. Why: a name then means
  the same in every line, whoever reads it. The cost is that a new function can take a name that a
  parameter elsewhere has. The error names the parameter and its file, but not yet the other file (#386).

Every argument that ends in `.sr` and follows the first file directly is a file too. In Python,
`parse_files` takes pairs of a name and a text.

An argument of a function is a data literal (section 3). The shell removes quotes, so write `'"text"'` and
`'[1, 2]'`. The result is printed as a literal too. What has none, such as a function, is shown in
angle brackets. A list that is nested too deeply cannot be used. The limit is a few hundred levels for
an argument and about a thousand for a result.

A file is text in UTF-8. A byte order mark at its start is left out, because some editors write one. In
a string or a quoted name, an escape from `\ud800` to `\udfff` is half of a character. Both halves together
are one character, and one half alone is an error at its place, because it is no text.

Before a function runs, the contracts are proven, and the arguments are checked when it is called.
The list of functions does not prove contracts.

```sh
python3 -m shear --check FILE.sr ...                 # says all that is wrong, without a run
python3 -m shear --check --json FILE.sr ...          # the same as data
```

`python3 -m shear --language` prints [the language in one page](../shear/language.sr), for whoever has only the
command. A test runs its examples.

Every problem has its file, line and column, and a hint if it is known what to write instead. With `--json`
the output is a list of objects with `file`, `line`, `column`, `message` and `hint`, which is empty if there
is no problem. What is not known is `null`. A wrong command line after `--check --json` is said in the same
way, so a program that reads the output always gets JSON.

**Decided:**

- All errors in the text come first. One is shown for each declaration, because what follows it in the same
  declaration is often only its consequence. A character that SHEAR does not have, such as `%`, is said once
  for each line, with what is wrong before it and in other declarations. It hid everything else before, and
  small models then corrected nothing ([#375](https://github.com/NadOby/shear/issues/375)). Other errors in
  characters, such as a text without its end, and errors in `type` and `record` lines stop the reading,
  because what the other declarations mean depends on them. A name that may be declared in the part of a line
  that was left out is not called unknown, and nothing is said about a name that the character touches or
  about a bracket at the left edge that may close one from that part. A wrong result type or type of a cell
  is said with the others, but can cause an error where the result or the cell is used. Contracts are proven once the text has no error.
- A wrong number of arguments, a list that is written beside `+`, and a `let` with a name that is taken are problems
  even if no function has a type. Every command says them, but only `--check` has a status for them. The program is
  not refused, because such a place may never be reached, and a program can change before it gets there.
- Every cell whose first value does not have its type is a problem at that value, and the contracts of
  functions are said too. The program is refused for one such cell, and the other problems were hidden before.
- A hint shows code where the program needs another shape, as for loops and the remainder. Small models did not get
  from a description to a program. A hint never changes what is accepted.
- The places are kept beside the program, and the graph does not know them.

`python3 -m shear.explain` shows [how each claim is established](checked_types.md#8-explaining-a-program).

| Exit status | Meaning |
| --- | --- |
| 0 | there is a result |
| 1 | the program is refused, so nothing ran, or `--check` found a problem that is no error in the text |
| 2 | the file, the function or an argument cannot be used |
| 3 | the run failed, or the output cannot be written |
| 130 | stopped with Ctrl-C |
| 141 | nobody reads the output any more, as after `\| head` |

**Provisional:**

- The wording, the hints, the layout and the exit statuses. 0 to 3 say how far the command came:
  there is a result; the program was read but has a problem; something the command was given cannot be used, which
  includes a text with an error; the run or its output failed. 130 and 141 are what a shell expects.
- A run may not change the program: `activate` fails. Why: a program changes itself only if its host allows it,
  and the command has no way yet to say that.

**Open:**

- How a program prints something itself. Today only the result is printed.
- A real `import`, where a file says what it needs and what others may use. It needs its own design
  ([name resolution](name_resolution.md#8-open)).
