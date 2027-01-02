# Write a program in SHEAR

This guide goes from a first function to contracts, shapes, errors and cells. Every program and
every command in it is run by `tests/test_guide.py`, so what you read is what you get. You need
Python 3.14 and this repository. Run the commands from its root. If you already know how to program,
[learn.sr](learn.sr) shows the same in one commented file.

## 1. Run a program

A program is a text file that ends in `.sr`. Save this one as `first.sr`:

```shear first.sr
# The larger of two numbers.
fn larger(a, b):
    if a < b:
        b
    else:
        a

# The sum of the items from place i on, added to total.
fn sum_from(items, i, total):
    if i < len(items):
        sum_from(items, i + 1, total + items[i])
    else:
        total

fn sum(items):
    sum_from(items, 0, 0)

# Every item doubled.
fn doubled(items, i, done):
    if i < len(items):
        let twice = items[i] * 2
        doubled(items, i + 1, [...done, twice])
    else:
        done
```

Without a function name the command lists what the file has. With one it runs the function.

```console
$ python3 -m shear first.sr
fn doubled(items, i, done)
fn larger(a, b)
fn sum(items)
fn sum_from(items, i, total)
$ python3 -m shear first.sr larger 3 8
8
$ python3 -m shear first.sr sum '[4, 5, 6]'
15
$ python3 -m shear first.sr doubled '[4, 5]' 0 '[]'
[8, 10]
```

What this shows:

- A function gives the value of its last line. There is no `return`.
- `if` always has an `else`, since it must give a value. `elif` works as in Python.
- `let` names a value for the rest of the block. A value never changes, so a name cannot be given again in
  that block or in a block inside it, also not the name of a parameter. Two blocks beside each other, such as
  the two parts of an `if`, can use the same name.
- **There are no loops.** `sum_from` calls itself as its last step, and that is a loop: the calls
  do not pile up. What a loop would change goes into the parameters, here `i` and `total`.
- `[...done, twice]` is a new list: all of `done`, then `twice`. `items[i]` is one item, and
  `items[a:b]` is the part from `a` up to but not including `b`. Places count from 0. Unlike in
  Python, `items[-1]` and a part that goes past the end fail.

An argument on the command line is written as in a program: `5`, `-3`, `true`, `none`, `"text"`,
`[1, [2, 3]]`. Put lists and texts in single quotes, or the shell changes them.

## 2. Say what a function takes and gives

`sum` takes anything, and fails in the middle of its work if an item is not a number:

```console
$ python3 -m shear first.sr sum '["a"]'
sum failed: sum_from: add operands must be int
```

Types on the function line and conditions in a `with` block say what a function expects. Together
they are its *contract*. Save this as `typed.sr`:

```shear typed.sr
fn take(items: tuple, count: int in 0..) -> tuple:
    with {
        requires: count <= len(items),
        guarantees: len(result) == count,
    }
    items[0:count]

fn first_two(items: tuple) -> tuple:
    take(items, 2)
```

- The simple types are `int`, `bool`, `str` and `tuple`. `tuple` is the type of every list, whatever
  is in it. Section 3 says more about the items.
- `int in 0..` is a number that is 0 or more. `int in 1..5` is a number from 1 to 5, and 5 is
  included. A type can have a name: after the line `type UInt = int in 0..` you can write `count: UInt`.
- `requires` is what the caller must ensure. `guarantees` is what the function promises, and
  `result` is what it returns.

SHEAR proves contracts **before** anything runs. This program is refused:

```console
$ python3 -m shear typed.sr first_two '[7, 8, 9]'
typed.sr: line 9, column 5: take needs count <= len(items), but count is 2; len(items) is int in 0..
    hint: this is not proven, but it may still be true. Say what is missing with an 'if' before this place, a 'requires' of this function or a 'guarantees' of one that it calls
```

The list might be too short, and nothing in `first_two` rules that out. It does not matter that
this list has three items. An `if` settles it, because the checker knows what holds in each branch.
Save this as `fixed.sr`:

```shear fixed.sr
fn take(items: tuple, count: int in 0..) -> tuple:
    with {
        requires: count <= len(items),
        guarantees: len(result) == count,
    }
    items[0:count]

fn first_two(items: tuple) -> tuple:
    if 2 <= len(items):
        take(items, 2)
    else:
        items
```

```console
$ python3 -m shear fixed.sr first_two '[7, 8, 9]'
[7, 8]
$ python3 -m shear fixed.sr first_two '[7]'
[7]
```

Arguments from outside cannot be proven. They are checked when the function is called:

```console
$ python3 -m shear fixed.sr take '[7]' 5
take failed: take needs count <= len(items) (at take/0.0)
```

To see everything that the checker did, ask for an explanation. `...` stands for lines that are
left out here.

```console
$ python3 -m shear.explain fixed.sr first_two
1 function(s) shown. Their claims: 5 proven, 0 checked when it happens, 0 refused.
The program is accepted.
...
        count <= len(items)  proven
...
```

Types and conditions are optional. A function without them accepts anything and promises nothing.
The checker does not claim that each step in a body succeeds: an index that is too large still
fails when it happens, unless a contract rules it out.

### A contract for a loop

A loop is a function that calls itself, so its contract must hold for every round. It usually has to say
where the loop stands. This is `count.sr`:

```shear count.sr
# How many items from place i on are larger than limit.
fn larger_from(items: tuple, limit: int, i: int in 0..) -> int in 0..:
    with {
        requires: i <= len(items),
        guarantees: result <= len(items) - i,
    }
    if i < len(items):
        let rest = larger_from(items, limit, i + 1)
        rest + 1 if limit < items[i] else rest
    else:
        0

fn count_larger(items: tuple, limit: int) -> int in 0..:
    with { guarantees: result <= len(items) }
    larger_from(items, limit, 0)
```

```console
$ python3 -m shear count.sr count_larger '[3, 9, 5, 7]' 4
3
```

- `requires: i <= len(items)` says where the loop stands. Without it the checker must assume that `i`
  may be past the end, and refuses the program.
- `guarantees: result <= len(items) - i` is about the items that are left. It is true at the end, where
  none are left, and each round adds at most one.
- `larger_from` adds 1 after the call, so its calls pile up, one for each item. That is fine for lists
  of up to some ten thousands of items.

## 3. Describe your data

A `record` gives names to the parts of a list. A `type` can have several shapes, and `match` looks at
which one it is. This is `shapes.sr`:

```shear shapes.sr
record Point(x: int, y: int)

type Shape =
    Dot
    Circle(center: Point, radius: int in 1..)
    Box(corner: Point, width: int in 1.., height: int in 1..)

# The area in whole units, with 3 for pi.
fn area(s: Shape) -> int in 0..:
    match s:
        Dot:
            0
        Circle:
            3 * s.radius * s.radius
        Box:
            s.width * s.height

fn example() -> int in 0..:
    area(Box(Point(0, 0), 4, 5))
```

```console
$ python3 -m shear shapes.sr example
20
```

`match` must have a case for every shape, or an `else:`. Inside a case the fields of that shape are
known, such as `s.radius`. What you match must be a name with such a type: a parameter like `s: Shape`,
or a `let` name for the result of a function that returns a `Shape` or for an item of a typed list.

Shapes and records are ordinary lists. A record is the list of its fields. A shape has its name
as the first item, with a small first letter: `Circle` is `"circle"` and `BigBox` is `"bigBox"`. A name
in capitals, such as `EVAL`, stays as it is. So this is how to write them outside a program:

```console
$ python3 -m shear shapes.sr area '["circle", [0, 0], 2]'
12
$ python3 -m shear shapes.sr area '["dot"]'
0
$ python3 -m shear shapes.sr area '["circle", [0, 0], 0]'
area failed: s of area needs Shape and gets tuple; item [2] is 0, not int in 1.. (at area/0.0)
$ python3 -m shear shapes.sr area '["Dot"]'
area failed: s of area needs Shape and gets tuple; item [0] is "Dot", not "box" | "dot" | "circle" (at area/0.0)
```

A field with `...` after its type stands for any number of items. So this is a list that holds only
numbers, in `typed_items.sr`:

```shear typed_items.sr
record Numbers(items: int...)

fn sum_from(items: Numbers, i: int in 0.., total: int) -> int:
    if i < len(items):
        sum_from(items, i + 1, total + items[i])
    else:
        total

fn sum(items: Numbers) -> int:
    sum_from(items, 0, 0)
```

```console
$ python3 -m shear typed_items.sr sum '[4, 5, 6]'
15
$ python3 -m shear typed_items.sr sum '["a"]'
sum failed: items of sum needs Numbers and gets tuple; item [0] is "a", not int (at sum/0.0)
```

Now the wrong list is refused at the entrance, before any work is done. The items can also be
records. Then each item has its fields, as in `runs.sr`:

```shear runs.sr
record Run(value: int, count: int in 1..)
record Runs(runs: Run...)

fn length_from(runs: Runs, i: int in 0.., total: int) -> int:
    if i < len(runs):
        length_from(runs, i + 1, total + runs[i].count)
    else:
        total

fn length(runs: Runs) -> int:
    length_from(runs, 0, 0)
```

```console
$ python3 -m shear runs.sr length '[[7, 2], [5, 3]]'
5
```

## 4. Functions as values, errors and cells

This is `more.sr`:

```shear more.sr
cell count: int in 0..3 = 0

fn twice(f, x):
    f(f(x))

fn add_six(n):
    twice(closure(x) captures(): x + 3, n)

fn half(n: int in 0..):
    if n == 0:
        0
    elif n == 1:
        raise("odd", ["left", 1])
    else:
        1 + half(n - 2)

fn half_or_none(n: int in 0..):
    let r = catch(half(n), "odd")
    r[1] if r[0] == "ok" else none

fn count_to(n: int in 0..):
    if count < n:
        count += 1
        count_to(n)
    else:
        count
```

```console
$ python3 -m shear more.sr add_six 1
7
$ python3 -m shear more.sr half 7
half failed: half: odd ["left", 1]
$ python3 -m shear more.sr half_or_none 7
none
$ python3 -m shear more.sr half_or_none 8
4
$ python3 -m shear more.sr count_to 3
3
$ python3 -m shear more.sr count_to 4
count_to failed: write of cell count rejected: constraint is violated
```

- **Functions as values.** `closure(x) captures(): x + 3` is a function without a name. In
  `captures(...)` it lists the names from around it that it uses. Here it uses none.
- **Errors.** `raise` fails with a kind and a detail. `catch` gives `["ok", value]` or
  `["failed", error]`. With kinds after the expression it catches only those.
- **Cells.** A `cell` is the only data that changes. Each write is checked against the type of
  the cell, so `count` never gets above 3. Each run of the command starts with the first value.

## 5. Common mistakes

To see everything that is wrong without running a function, save this as `wrong.sr` and check it:

```shear wrong.sr
fn larger(a, b):
    return a if b < a else b

fn sum_to(n, total):
    if 0 < n:
        sum_to(n - 1)
    else:
        total

fn count(items: list) -> int:
    len(items)
```

```console
$ python3 -m shear --check wrong.sr
wrong.sr: line 2, column 5: unknown name 'return'
    hint: SHEAR has no return. The last line of a block is its result
wrong.sr: line 10, column 17: unknown type 'list'
    hint: the type of a list is 'tuple'. Items with one type need a record: 'record NAME(items: TYPE...)'
```

One problem is shown for each function, and the next kind of problem only after these are corrected. Here that is
the call in `sum_to`, which has too few arguments. When nothing is left, the contracts are proven too.
`--check --json` prints the same as data.

| You write | What happens | Write instead |
| --- | --- | --- |
| `for` or `while` | SHEAR has no loops | a function whose last step calls itself |
| `1 + f(n - 1)` for a long loop | the calls pile up, and after 100,000 the run fails | carry the sum in a parameter |
| `if` without `else` | the program is not accepted | give both values |
| `a / b` | there is no division | `quotient` from [numbers.sr](../programs/numbers.sr). Name that file too when you run the program, as in `python3 -m shear mine.sr programs/numbers.sr` |
| `f(x)` for a function without a result type, where a type is needed | the claim is refused, as nothing is known about the result | add `-> TYPE` to `f` |
| `return x` | there is no `return` | `x` as the last line |
| `let a = 3`, then `closure(x) captures(): x + a` | a closure sees only the names it captures | `captures(a)` |
| `let a = 1`, then `let a = 2` in the same block | the run fails, as a name keeps its value | another name |
| a `print` | a program cannot print yet | return the text |

If a claim is refused, look at the values that the message names. Either the caller needs an `if`,
or a contract has to say more: a `guarantees` on the function that made the value, or a `requires` on
the one that uses it.

## 6. Where to go next

- Larger programs: [basic.sr](../programs/basic.sr) for small ones, [expressions.sr](../programs/expressions.sr) for
  a walk over a tree, [sorted_tree.sr](../programs/sorted_tree.sr) and [derivative.sr](../programs/derivative.sr)
  for building one, [graph.sr](../programs/graph.sr) and
  [components.sr](../programs/components.sr) for work on graphs. The last two need the types in
  [shared/graphs.sr](../programs/shared/graphs.sr), so name [both files](syntax.md#9-running-a-program).
- The language in one page: `python3 -m shear --language`. With more detail: [learn.sr](learn.sr).
- All of the syntax: [syntax.md](syntax.md). All rules of contracts:
  [checked_types.md](checked_types.md).
- A program can change itself while it runs, which is what SHEAR is made for:
  [metaprogramming.md](metaprogramming.md) and [language_trials.md](language_trials.md). The command does
  not allow it yet.
- Native code: [which instructions it runs](bytecode.md#9-where-each-instruction-runs). It is an
  experiment, and there is no command for it.
- Why SHEAR is as it is: [language_principles.md](language_principles.md).
