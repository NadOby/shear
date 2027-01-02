# Bytecode and the Virtual Machine

**Status: implemented** (roadmap.md task 7, decision D2; extended by tasks 17
and 20). `shear/bytecode.py` lowers, caches and disassembles chunks;
`shear/machine.py` executes them. `tests/test_bytecode.py` is the main
acceptance suite, with closure behaviour additionally covered by
`tests/test_closures.py` and catchable failures by
`tests/test_error_handling.py`.

Graph form (graph_form.md) is the only semantic form that runs. Each
expression node lowers to a **chunk** of bytecode, and a virtual machine with
its own explicit stacks runs chunks. Bytecode is a derived artifact, never
part of semantic state: it does not change any `EntityID`, `VersionID` or
`StateID`.

## 1. What changed for the language

**Decided:**

Task 7 changed no observable language semantics except the recursion limit.
A call no longer uses the host's stack, so the number of calls that may wait
on each other moved from about 200 (the host's recursion limit, five Python
frames a call) to a configurable maximum, defaulting to 100,000 (section 4).

The corpus programs `map_long_tuple` (a `map` over two thousand elements)
and `deep_recursion` (a sum ten thousand calls deep) run, where the first
failed from about 200 elements (corpus.md section 4). A runaway recursion
stops with `CallDepthExceeded`, a `LanguageError`, after about 1.5 s and
90 MB, where the old interpreter raised the host's `RecursionError`.

Results, exception types and messages, cell content, holds and the order of
effects are otherwise those of the interpreter it replaced, checked against
it before removal (section 6).

Roadmap task 17 extends the language itself with closures; the bytecode layer
represents their construction with `CLOSURE` and uses the existing
`APPLY`/`APPLYV` call machinery for invocation.

Roadmap task 20 adds catchable failures. `catch` installs a machine handler
around one child expression, while `raise` evaluates its kind and detail and
then fails. Existing invalid graph-form nodes continue to use `RAISE`.

## 2. Chunks

**Decided:**

One chunk per node, children by reference.

**Provisional:**

The instruction set.

A chunk is a tuple of instructions ending with `END`. An instruction is a
plain tuple whose first item is its opcode, followed by operands that are
strings, ints, `EntityID`s or tuples of them:

    ("ARG", "x")
    ("MUL",)
    ("CALL", f, 2)
    ("CLOSURE", body, ("x",), ("n",))
    ("CATCH", body, ("out_of_range",))

`disassemble(chunk)` prints one instruction per line.

A chunk holds the instructions of **one node**. The nodes below it are named
by `EntityID` (`("EVAL", child)`), not inlined, so a chunk is a function of
its node's value alone: no owner, no state, no position, no other node.

The function that owns a node appears only when the machine executes the
chunk; it supplies lexical/runtime context and is used in errors.

    add(arg n, lit 1)       EVAL f/0.1
                            INT 'add'
                            EVAL f/0.2
                            INT 'add'
                            ADD
                            END

Why a chunk per node and not one flat body per function: the function's own
value does not hold its code, so an edit of one node (graph_form.md section
9) leaves the function's `VersionID` alone and a body-level artifact would
have nothing to be keyed by.

A chunk that inlines its children would be invalid whenever any node below it
changes, and every edit would lower all of the node's ancestors. By reference,
an edit gives one node a new value and only that node's chunk is stale
(section 5).

`lower(node)` builds the chunk of a node and never fails merely because code
is semantically invalid. An `invalid` node lowers to `RAISE`, so code remains
checked when it runs.

Two things differ from the removed interpreter for nodes that only a
hand-built state can hold, since `load` and `define` build neither. An
`unquote` node outside a quote, which is only ever a quote's hole, evaluates
its operand instead of raising "unknown operation". A node that lacks a role
raises `KeyError` when lowered, before operands that otherwise would have run.

## 3. Instructions

**Provisional:**

The stack is the operand stack of one run.

    LIT v               push the literal (decoded when it runs)
    ARG name            push a parameter, capture or let-bound name;
                        unknown is an error
    EVAL n              run node n, then continue here; its value is pushed
    GOTO n              continue as node n, in place of this chunk
    BRANCH a b          pop a bool; continue as node a if true, else b
    POP                 discard the top value
    INT op              the top value must be an int (op names the operation)
    TUPLE op            the top value must be a tuple; replace it by its items
    ADD SUB MUL LT      pop two ints, push the result
    EQ                  pop two values, push semantic equality
    LEN ITEM SLICE CONCAT
                        tuple operations on checked operands; bounds are
                        checked here
    MKTUPLE k           pop k values, push the tuple

    CALL f k            pop k arguments, call statically resolved function f
    REFCHECK            top value must be a function reference or closure
    APPLY k             pop k arguments and a callable, then call it
    APPLYV              pop an argument tuple and a callable, then call it

    REF f name          push f, which must name an installed function
    CLOSURE body params captures
                        capture the named lexical values and push a closure
                        whose code root is body

    CODE f name         push the code of function f as (params, body)
                        (self_hosting.md)
    LINKS f name        push the link table of function f as (name, entity)
                        pairs (vm_in_shear.md)

    LETCHECK name       the name must not already be in lexical scope
    LETBIND name n      pop a value, bind name to it, continue as node n

    READ cell           push the cell's content
    WRITE cell          write the top value; it stays on the stack

    QUOTE tmpl k        pop k hole values, push the filled template
    FUNCTION            pop a body and parameters, push a Function value

    ACTIVATE ..         pop the values, check the pairs, activate
    TRIAL ..            pop values and arguments, check, run in a trial

    CATCH body kinds    run body under a handler; kinds is None for an
                        unfiltered catch, otherwise the accepted kind tuple
    FAIL                pop detail and kind and raise the program error

    RAISE message       raise LanguageError for invalid code at this node
    END                 this chunk is done
    RETURN              (machine only) this call is done

`CLOSURE` does not execute its body. It records the current values of the
explicit capture names and stores the semantic owner/body identities in a
`Closure` value. Missing captures fail at construction.

`CATCH` records enough machine state to resume after its body. A successful
body result is wrapped as `("ok", value)`. A failure accepted by the handler
unwinds to it and becomes `("failed", error)`. The body is therefore not in
tail position.

`FAIL` is reached only after the `raise` node's kind and detail operands have
been evaluated in that order. The kind must be a non-empty string; otherwise
the machine reports the corresponding language error instead of a program
error.

`EVAL` and `CATCH` suspend the current cursor. `GOTO`, `BRANCH` and `LETBIND`
hand over without suspending the chunk, and they are the last instruction of
theirs: they are how tail position is preserved (section 4).

## 4. The machine

**Decided:**

A run keeps an operand stack, a control stack of suspended cursors, the live
calls and the active catch handlers. A cursor is:

    (chunk, pc, tail, env, activation, function, node)

It records the chunk being run and where it is, whether its node is in tail
position, the lexical environment, the live activation whose held program
version supplies its nodes, and the semantic function and node identities
used for error locations.

Nothing recurses in the host for ordinary calls: `EVAL`, `CATCH` and non-tail
calls push control state; `END` and `RETURN` restore it.

- **Direct calls.** `CALL` enters the statically resolved function with
  `Runtime.enter`, reads its definition from the held state, checks arity and
  starts its body with parameters as `env`.

- **Indirect calls.** `APPLY` and `APPLYV` accept either an `EntityID`
  function reference or a `Closure`. `REFCHECK` has already rejected all
  other values before later arguments are evaluated.

- **Function-reference application.** The target must still exist in the
  active state. The machine enters it like a direct call and performs the
  ordinary function and arity checks.

- **Closure application.** The machine resolves the closure's owner and body
  in the active program state, enters the owner, then verifies in the held
  version that the owner is still a function, the body exists and still
  belongs to that owner, and the argument count matches the closure's
  parameters. The initial environment is the captured values overlaid with
  the supplied parameter bindings.

- **Code in flight** (metaprogramming.md section 5). Once a call has entered
  a version, its nodes come from that held state even if another version is
  activated while it runs. A later call enters the then-active version.
  Existing closures likewise resolve their semantic owner/body identities
  when called; their captured values are not recomputed.

- **Tail position** (language_data.md section 4) is a property of the cursor.
  The body root is in tail position; `GOTO`, `BRANCH` and `LETBIND` preserve
  it, while `EVAL` clears it. A `CALL`, `APPLY` or `APPLYV` reached in tail
  position reuses the live call: the machine enters the callee's frame and
  releases the caller's. This applies equally to closure calls. A chain of
  tail calls therefore keeps one live call, one frame and one hold. `CATCH`
  enters its body with tail position cleared because it must still wrap the
  outcome.

- **Names.** `env` is copied at a `let`, as the interpreter copied its
  bindings. `LETCHECK` looks in `env` when the `let` runs, because a chunk
  cannot know the lexical scope around it. A closure snapshots only its
  declared names from that same environment.

- **Depth limit** (**Decided**). The execution configuration sets a positive
  maximum number of live calls including entry. Both `lang.run` and
  `machine.run` accept the keyword `call_depth_limit`. Omission or `None`
  selects the compatibility default (`CALL_DEPTH_LIMIT`, 100,000).
  Invalid limits, including booleans, raise host `ValueError` before entry.
  Why a limit: an endless recursion then ends with an error that the program
  can catch, instead of filling the memory. 100,000 waiting
  calls took about 90 MB and 1.5 s when the limit was added. The exact number is a choice.
  A trial inherits the maximum with a fresh count. At the maximum a
  non-tail call raises `CallDepthExceeded` with the configured limit. A tail call replaces its caller and
  adds no depth. The rule is independent of whether the target is a direct
  function, function reference or closure. Task 20 exposes this as the
  catchable `("limit", "depth_limit", ...)` error value.

- **Trial.** `TRIAL` runs the linked function on a fresh machine over the
  isolated runtime, without the activation capability
  (language_trials.md). That is the only nested run, one per trial level.
  If the nested run fails with a SHEAR error, its existing error value is
  preserved when the failure propagates into the enclosing run.

- **Catch handlers.** A handler records the control-stack depth, operand-stack
  height, number of live calls and accepted kinds when `CATCH` starts. A
  failure searches outward for the nearest accepting handler. Calls above it
  release their holds, the operand and control stacks are restored to the
  recorded depths, and `("failed", error)` becomes the catch result.
  A successful body produces `("ok", value)`. A filtered handler that does
  not accept the error is skipped in favour of an enclosing handler.

- **Errors and cleanup.** Every failure the SHEAR language reports carries
  the plain error value specified by error_handling.md. The machine tracks
  the semantic function and node separately from the activation so a
  callee-entry or depth-limit failure can still name the caller's call node.
  An uncaught failure escapes with the same exception class used by the host
  interface and its error value in `.error`. Python/model exceptions that are
  not SHEAR errors are not caught. With no accepting handler, outstanding
  holds are released in reverse activation order.

## 5. The cache

**Decided:**

A node's chunk is kept with the node's `Value`, like its `VersionID` and its
decoded relation (state_model.md section 4), and is lowered the first time
the node runs.

A value carried unchanged into a new state keeps its chunk. A `define` that
replaces one node gives that node a new value and lowers it again; its
siblings, its parents (which name it by `EntityID`) and every other function
keep theirs.

A rename rewrites the call nodes that name the function by endpoint
continuity, so those nodes, and only those, are new versions.

Nothing invalidates anything: a chunk is valid for as long as its value
exists, and a garbage-collected value takes its chunk with it. A function's
definition is kept with its value in the same way.

A closure does not cache a private copy of the body's chunk. It keeps the
body's semantic `EntityID`; when called, the active/held state supplies the
corresponding value and therefore that value's cached chunk.

`lowered_count()` counts the nodes lowered so far; the tests compare it before
and after an edit.

## 6. Order of effects

**Decided:**

Every check that could fail keeps its place relative to side effects before
or after it, because a write that already happened remains observable after
the error.

Thus:

- `INT` and `TUPLE` follow the operand they check and precede later operands;
- an `if` checks its condition before either branch runs;
- a `let` checks its name before its value runs;
- `apply`/`applyv` check that their target is a callable reference or closure
  before later arguments run;
- the active-state existence of the referenced function or closure
  owner/body is checked after those arguments have run;
- closure arity is checked when the closure call is opened;
- `trial` evaluates its call arguments before checking its edit pairs;
- `catch` installs its handler before evaluating its body and evaluates
  nothing else first;
- `raise` evaluates its kind before its detail, and a failure of either
  operand propagates instead of constructing the requested program error.

`tests/test_bytecode.py`, `tests/test_closures.py` and
`tests/test_error_handling.py` pin these orderings, including failures next
to observable effects.

Differential checking before the tree interpreter was removed used 4000
seeded random programs (about 20,000 steps, a third succeeding, with
activations, node edits and trials). They ran on the interpreter of `main`
and on the bytecode machine with the same results, exception types and
messages, cell contents, collapsed functions, versions and holds.

One program differed only because the old interpreter reached Python's
recursion limit; with that limit raised it agreed. The harness was not kept
because there is no longer a second host interpreter to compare against.

Roadmap task 18 added broader differential, metamorphic and stateful testing,
including the independent self-hosted compiler and SHEAR VM paths.

## 7. Is per-node identity paying for itself?

**Provisional:**

On these measurements. The roadmap asked for a record if caching per node
version were not simpler and more precise than re-pointing dependents per
function.

It is simpler. The cache is the chunk kept on the value: no key, no
dependents index and no invalidation rule, and nothing to keep in step with
activation, trial or retirement. Re-pointing dependents per function would
need an index of which functions call which, updated at every activation.

It is more precise where the language now has the granularity, on node edits
(`tests/test_bytecode.py`, `CacheTests`):

| change | nodes lowered again |
| --- | --- |
| a leaf of a function of 41 nodes replaced | 1 |
| a leaf of a function of 401 nodes replaced | 1 |
| a leaf replaced by an expression of 5 nodes | 5 |
| one function replaced whole (3 new nodes) | 3, and none of any other function |
| a callee renamed, two calls to it | 2, the call nodes |

Lowering per function would lower the whole function each time: 41, 401, 13
(the function of the third row, after the replacement) and the three nodes of
the caller in the last row. For a whole-body replacement it is the same, all
its nodes being new.

Lowering itself is cheap, about 0.8 µs a node (a function of 401 nodes runs
in 428 µs with its chunks and 752 µs without them), so the time saved is
small next to activation, which builds every node of a swapped body: an edit
of one leaf followed by a run took 1.1 ms against 2.0 ms for a whole-body
swap at 41 nodes, and 8.5 ms against 18.9 ms at 401.

The count is what per-node identity buys: in every row it is at most what
per-function lowering would give, and it costs no explicit dependency index.
Its value grows with the work attached to each node, for example compiler
passes such as roadmap task 9. Per-node identity is paying for itself,
modestly.

## 8. Derived bytecode and open limits

**Decided:**

Bytecode remains derived from semantic graph nodes. A program cannot install
a chunk as the executable definition of a host function.

**D3 – Decided** (roadmap task 29, PR #91): The host may execute a
SHEAR-compiler-produced chunk only through host-internal, fail-closed
admission bound to its semantic node and version, with observed compiler
provenance and structural verification. This does not authorize arbitrary
program-supplied bytecode or introduce a program-visible installation
operation. Tasks 30 and 31 implemented it ([hosted_bootstrap.md](hosted_bootstrap.md)).

Roadmap task 8 resolved the original self-hosting question by having the
compiler written in SHEAR emit bytecode as ordinary tuple data. Roadmap
task 10 then added an interpreter written in SHEAR that executes those
tuples. Task 17 extends both paths with closure bytecode.

The compiler written in SHEAR also emits `CATCH`, `FAIL` and `RAISE`. The machine written
in SHEAR does not run them and keeps its `vm_trap` (section 9).

Thus a program can produce and execute bytecode without making bytecode part
of semantic state or granting arbitrary emitted chunks directly to the host
machine.

**Open:**

- **Nested code still uses the host stack.** A function body nested a few
  hundred levels deep exceeds the host recursion limit while it is loaded. Data
  has no such limit since GH-295.

- **Leaf inlining.** A chunk per leaf costs a push and a pop to run. Folding
  leaves into their parent would give up per-node precision for them; not
  done, since nothing needs it.

- **The depth limit** counts live calls (§4). Two runs at the same depth
  can use different amounts of memory depending on the values they hold.

- **Chunk lifetime is the value's.** Nothing bounds the number of chunks
  alive at once except the values themselves.

## 9. Where each instruction runs

The Python compiler and the compiler written in SHEAR produce the same instructions for every
node. What differs is the machine that runs them.

| Instructions | Python machine | Machine in SHEAR | Native code | What they are for |
|---|---|---|---|---|
| `LIT` `ARG` `EVAL` `GOTO` `BRANCH` `LETCHECK` `LETBIND` `END` | yes | yes | yes | values, names and order |
| `INT` `TUPLE` `ADD` `SUB` `MUL` `LT` `EQ` | yes | yes | yes | numbers and comparison |
| `LEN` `ITEM` `SLICE` `CONCAT` `MKTUPLE` | yes | yes | yes | lists |
| `CALL` | yes | yes | yes | calls of a known function |
| `POP` | yes | yes | no | a value that is not used. Native code therefore refuses a `seq` of two or more values |
| `INSPECT` `RECORD` | yes | yes | no | looking into values and building them |
| `REF` `REFCHECK` `CLOSURE` `APPLY` `APPLYV` | yes | yes | no | functions as values |
| `READ` `WRITE` | yes | no | no | cells |
| `CATCH` `FAIL` `RAISE` | yes | no | no | errors that a program makes or handles |
| `CODE` `LINKS` `QUOTE` `FUNCTION` | yes | no | no | code as data |
| `ACTIVATE` `TRIAL` | yes | no | no | programs that change themselves |

`tests/test_instruction_routes.py` compares this table with both machines and with the native
translator.

A yes for native code has limits. What does not fit is refused, when it is translated or when it
is called. For example:

- Integers have 64 bits. `a <= b` stands for `a < b + 1`, so it is refused when `b` is the largest of
  them, 9223372036854775807. The same holds for `a > b`.
- A function with `on_unknown: check` is refused, because its calls may have to be checked when they happen, and
  native code does not do that. The instructions say nothing about contracts. So
  whoever passes them to a translator calls `native_contracts.refuse_checked_calls` first.
- Strings can be held and compared. Their length, items and parts are refused.
- A function may call itself as the last thing it does, which is a loop. It may also wait for its
  own result when an argument shows how often that can happen, such as `n - 1` down to 0 or a part of a
  tree. The same holds for functions that call each other. If such a function builds a list or a tree, its
  calls in one step must work on different parts of an argument.
- A function cannot walk a list of lists that another function built, unless a number limits the walk.
- `raise` is refused, except at the end of a `match` that names every shape.
- The size of a result must be known before the call, or a proven contract must limit it.

The pages of [GH-274](experimental/GH-274.md), [GH-316](experimental/GH-316.md),
[GH-329](experimental/GH-329.md) and [GH-359](experimental/GH-359.md) give the details. The
[order of work](roadmap_active.md#order-of-work) says what comes next.
