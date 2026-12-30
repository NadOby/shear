"""Unseen functions for GH-277 criterion 11, written from the plan alone.

Prefix recursions with varied rows, bases, steps and callees, appended loop
results, structural descent and their combinations. A refusal names the self
call, or the instruction, whose form or progress cannot be proven. The
counterexamples at the end were written after reading the translator.
"""
import runpy
from pathlib import Path

base = runpy.run_path(str(Path(__file__).with_name("native_functions_unseen.py")))
arg, lit, program, loop = (base[n] for n in ("arg", "lit", "program", "loop"))
e, i, k, x, n, out = map(arg, ("e", "i", "k", "x", "n", "out"))
ITEM, ONE = ("item", e, i), lit(1)
NEXT, MORE = ("add", i, ONE), ("lt", i, ("len", e))
POOL = None, True, 0, 1, 2, -7, (), (1,), (None, (2, 3)), ((), ())


def items(rng, limit=12):
    return tuple(rng.choice(POOL) for _ in range(rng.randrange(limit)))


def number(tree, wanted):
    """Input expressions are numbered in preorder; the place of ``wanted``."""
    places = []

    def walk(node):
        places.append(node)
        if node[0] not in ("arg", "lit"):
            for child in node[1:]:
                if type(child) is tuple:
                    walk(child)
    walk(tree)
    return next(at for at, node in enumerate(places) if node == wanted)


def entry(cases, limits=True, **functions):
    return {"entities": program(**functions), "functions": tuple(functions),
            "cases": cases, "limits": limits}


def refused(name, params, body, node, **others):
    return {"entities": program(**{name: (params, body)}, **others), "functions": (name, *others),
            "refused": f"{name}/0.{number(body, node)}"}


def drawn(name, *makers, rounds=60, extra=()):
    """Cases with each argument drawn by its own maker, then fixed ones."""
    return lambda rng: [(name, tuple(make(rng) for make in makers)) for _ in range(rounds)] + [
        (name, args) for args in extra]


def start(rng):
    return rng.choice((0, 0, 0, 1, 2, 5, -1, 2**63 - 1))


def one(rng):
    return rng.choice(POOL)


ODD = [(None, 0), (3, 0), ((1, 2), None), ((1, 2), True), ((), 0), ((None,), 1)]

# -- prefix recursion ----------------------------------------------------------
# Two rows, a computed base, step 2 with swapped operands and other parameter order.
rows = ("k", "i", "e"), (
    "if", MORE, ("concat", ("tuple", ("tuple", lit("P"), ITEM, i), k),
                 ("call", "rows", k, ("add", lit(2), i), e)),
    ("tuple", k, ("tuple", ("sub", i, ("len", e)))))
# The number of rows depends on the item, and one path adds nothing.
varied = ("e", "i"), (
    "if", MORE, ("concat", ("if", ("eq", ITEM, lit(None)), lit(()), (
        "if", ("eq", ITEM, ONE), ("tuple", i), ("tuple", ITEM, ("tuple", i, i), lit("z")))),
        ("call", "varied", e, NEXT)), lit((9, (8,))))
# No guard: the item that ends the recursion must be found, or indexing fails.
until = ("e", "i"), (
    "if", ("eq", ITEM, lit(None)), ("tuple", i),
    ("concat", ("tuple", i), ("call", "until", e, NEXT)))
# Two self calls with different steps; the other parameters change as well.
strides = ("e", "i", "n", "k"), (
    "if", MORE, ("if", ("eq", ITEM, ONE),
                 ("concat", ("tuple", k, n), ("call", "strides", e, NEXT, ("add", n, lit(3)), ITEM)),
                 ("concat", ("tuple", ("tuple", ITEM, k)),
                  ("call", "strides", e, ("add", i, lit(3)), n, n))),
    ("tuple", k, n))
# A binding around the concat, and a prefix built from callees.
double = ("x",), ("tuple", x, ("tuple", x))
choose = ("x", "k"), ("if", ("eq", x, k), ("call", "double", x), ("tuple", k))
called = ("e", "i", "k"), (
    "if", MORE, ("let", "v", ITEM, ("concat", ("tuple", ("call", "choose", arg("v"), k), arg("v")),
                                    ("call", "called", e, NEXT, k))),
    ("concat", lit(()), ("call", "double", k)))
# The start is computed by a caller, which wraps the result.
front = ("e", "k"), ("tuple", k, ("call", "until", e, ("sub", ("len", e), lit(2))))

# -- appended loop results -----------------------------------------------------
gather = loop("gather", ("e", "at", "out"), 2, [("tuple", ("item", e, arg("at")))], bound="e")


def gathered(at, acc):
    return "call", "gather", e, at, acc


left = ("e", "i", "k"), ("concat", gathered(i, k), ("tuple", i, ("tuple", k)))
right = ("e", "i", "k"), ("concat", ("tuple", i, ("tuple", k)), gathered(i, k))
several = ("e", "i", "k"), (
    "concat", ("concat", gathered(i, k), ("tuple", k)), ("concat", gathered(ONE, lit(())), gathered(i, e)))
branches = ("e", "i", "k"), (
    "concat", ("if", ("eq", k, lit(())), gathered(i, lit((4,))), ("tuple", k)),
    ("if", ("lt", i, ONE), ("tuple", i), gathered(ONE, k)))
bound = ("e", "i", "k"), (
    "let", "a", gathered(i, k), ("let", "b", ("tuple", i), ("concat", arg("b"), arg("a"))))
nested = ("e", "i", "k"), ("tuple", ("concat", gathered(i, k), k), gathered(i, k), k)
# The result of a prefix recursion is appended, and is the base of another function.
suffix = ("e", "i", "k"), ("concat", ("call", "varied", e, i), ("concat", k, ("call", "varied", e, ONE)))
based = ("e", "i", "k"), (
    "if", MORE, ("concat", ("tuple", ITEM), ("call", "based", e, NEXT, k)),
    ("concat", ("tuple", k), gathered(lit(0), k)))

# -- structural descent --------------------------------------------------------
strip = ("x", "n"), ("if", ("eq", ("len", x), lit(2)),
                     ("call", "strip", ("item", x, ONE), ("add", n, ONE)), ("tuple", x, n))
last = ("n", "x"), (
    "if", ("eq", x, lit(())), ("tuple", n), ("if", ("eq", ("item", x, lit(0)), ONE),
        ("call", "last", x, ("item", x, ("sub", ("len", x), ONE))),
        ("call", "last", n, ("item", x, lit(0)))))
tagged = ("e", "k"), (
    "if", ("eq", ("item", e, lit(0)), lit("label")), ("call", "tagged", ("item", e, lit(2)), k),
    ("if", ("eq", ("item", e, lit(0)), lit("seq")),
     ("concat", ("tuple", k), ("concat", ("call", "varied", e, ONE), gathered(ONE, k))),
     ("concat", gathered(lit(0), k), ("tuple", ("len", e)))))


def chain(rng):
    value = rng.choice(((), (1, 2, 3), 5, None, ((), (), 1)))
    for _ in range(rng.randrange(9)):
        value = rng.choice(((1, value), (value, value), (value,)))
    return value


def stripped(rng):
    """``strip`` counts its steps in ``n``. Past 64 bits native code stops there, although
    the hosted machine may go on to a language error."""
    drawn_cases = [(chain(rng), start(rng)) for _ in range(60)] + [((1, None), 2**63 - 1), ((1, 5), 2**63 - 2)]
    cases = []
    for value, n in drawn_cases:
        steps, inner = 0, value
        while type(inner) is tuple and len(inner) == 2:
            steps, inner = steps + 1, inner[1]
        cases.append(("strip", (value, n), *(("unsupported",) if n + steps >= 2**63 else ())))
    return cases


def expression(rng):
    value = rng.choice(("seq", "tuple", None)), *items(rng)
    for _ in range(rng.randrange(6)):
        value = "label", "name", value
    return value


# -- counterexamples at 0fef60e ------------------------------------------------
# ``carry`` returns the item that its last step passed on. Its constant-time size
# routine reports the kind and length of the first one, and callers trust them.
carry = ("e", "at", "k", "out"), (
    "if", ("lt", arg("at"), ("len", e)),
    ("call", "carry", e, ("add", arg("at"), ONE), ("item", e, arg("at")),
     ("concat", out, lit((7,)))), k)
joined = ("e",), ("concat", ("call", "carry", e, lit(0), lit(()), lit(())), ("tuple", ("tuple", lit(8))))
spread = ("e", "i"), ("if", MORE, (
    "concat", ("concat", ("call", "carry", ITEM, lit(0), lit(()), lit(())), ("tuple", ("tuple", i))),
    ("call", "spread", e, NEXT)), lit(()))

# Sibling branches bind ``a`` and ``b`` through each other, which once recursed forever.
def crossing(name):
    return "call", "crossed", arg(name), arg("row"), ("add", arg("at"), ONE), ("concat", out, ("tuple", arg(name)))


crossed = ("x", "row", "at", "out"), ("if", ("lt", arg("at"), ("len", arg("row"))), (
    "if", ("eq", ("item", arg("row"), arg("at")), ONE),
    ("let", "b", ONE, ("let", "a", arg("b"), crossing("a"))),
    ("let", "a", lit(2), ("let", "b", arg("a"), crossing("b")))), ("concat", out, ("tuple", x)))

# ``each`` appends a callee result whose size depends on the item of the step. The
# generated programs miss a translator that ignores this.
sized = ("x",), ("if", ("eq", x, ONE), lit(()), ("tuple", x, ("tuple", x)))
each = ("e", "i", "out"), ("if", MORE, (
    "call", "each", e, NEXT, ("concat", out, ("tuple", ("call", "sized", ITEM)))), out)


# -- refusals ------------------------------------------------------------------
def prefix(name, call, row=("tuple", ITEM), end=lit(())):
    return ("if", MORE, ("concat", row, call), end)


def again(name, *args):
    return "call", name, *args


zero, stuck = again("f", e, ("add", i, lit(0))), again("f", e, ("add", i, i))
built = "tuple", i
moved, plain = again("f", built, NEXT), again("f", e, NEXT)
guarded = ("if", ("eq", i, lit(3)), ("tuple", ITEM), ("tuple", i))
swap = again("f", ("item", k, lit(0)), e)
tail = again("f", e, ("add", i, lit(2)))
mixed = ("if", MORE, ("if", ("eq", ITEM, ONE), ("concat", ("tuple", i), plain), tail), lit(()))

TRIPLE = items, start, one
PROGRAMS = [
    entry(drawn("rows", one, start, items, extra=[(1, 0, None), (1, None, (1,)), (1, -2, (1,))]), rows=rows),
    entry(drawn("varied", items, start, extra=ODD), varied=varied),
    entry(drawn("until", items, start, extra=ODD), until=until),
    entry(drawn("strides", items, start, start, one, extra=[((1, 1), 0, None, 0), ((0,), 0, None, 0)]),
          strides=strides),
    entry(drawn("called", *TRIPLE), called=called, choose=choose, double=double),
    entry(drawn("front", items, one), front=front, until=until),
    *(entry(drawn(name, *TRIPLE, rounds=80), **{name: function}, gather=gather) for name, function in (
        ("left", left), ("right", right), ("several", several), ("branches", branches),
        ("bound", bound), ("nested", nested), ("based", based))),
    entry(drawn("suffix", *TRIPLE), suffix=suffix, varied=varied),
    entry(stripped, strip=strip),
    entry(drawn("last", one, chain), last=last),
    entry(drawn("tagged", expression, one), tagged=tagged, varied=varied, gather=gather),
    entry(drawn("varied", lambda rng: items(rng, 3000), start, rounds=6), limits=False, varied=varied),
    entry([("joined", (row,)) for row in (
        ((), (2, 3)), ((1, 2), ()), (1, (4,)), ((4,), 1), ((5,), (6,)))], joined=joined, carry=carry),
    entry(drawn("crossed", one, items, start, lambda rng: ()), crossed=crossed),
    entry([("each", (row, 0, ())) for row in ((), (1,), (1, 2, 2), (2, 1, 1), (2, 2))],
          each=each, sized=sized),
    entry([("spread", ((((), (1, 2, 3)), ((), (4, 5, 6))), 0))], spread=spread, carry=carry),
    refused("f", ("e", "i"), prefix("f", zero), zero),
    refused("f", ("e", "i"), prefix("f", stuck), stuck),
    # The bound is replaced by a new tuple, is indexed on one path only, or is indexed by another number.
    refused("f", ("e", "i"), prefix("f", moved), built),
    refused("f", ("e", "i"), prefix("f", plain, guarded), plain),
    refused("f", ("e", "i"), prefix("f", plain, ("tuple", ("item", e, NEXT))), plain),
    # The recursive result comes first, or is read, or one self call is a tail call.
    refused("f", ("e", "i"), ("if", MORE, ("concat", plain, ("tuple", ITEM)), lit(())), plain),
    refused("f", ("e", "i"), ("if", MORE, ("tuple", ITEM, ("len", plain)), lit(())), plain),
    refused("f", ("e", "i"), mixed, tail),
    # Descents that follow another parameter.
    refused("f", ("e", "k"), ("if", ("eq", e, lit(())), k, swap), swap),
]
