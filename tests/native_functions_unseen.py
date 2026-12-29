"""Unseen functions for GH-274 criterion 11, written from the plan alone.

Each program covers one shape the plan lists, a call chain, or another loop.
``extent`` computes the expected bytes from the arguments, without the translator.
Refusals name the node that cannot be translated or whose growth cannot be sized.
"""
from shear import EntityID as ID
from shear.lang import Function, links


def arg(name):
    return ("arg", name)


def lit(value):
    return ("lit", value)


def program(**functions):
    """Input-format entities; each value is ``(params, body)`` and may call the others."""
    entities = {}
    for name, (params, body) in functions.items():
        entities[ID(name)] = Function(params, body)
        entities[ID(f"{name}.links")] = links(ID(name), **{n: ID(n) for n in functions})
    return entities


def loop(name, order, step, element, bound="row", swapped=False, end=None):
    """``if at < len(bound) then name(.., at + step, out + (element,), ..) else out``."""
    advance = ("add", lit(step), arg("at")) if swapped else ("add", arg("at"), lit(step))
    new = {"at": advance, "out": ("concat", arg("out"), ("tuple", *element))}
    return order, ("if", ("lt", arg("at"), ("len", arg(bound))),
                   ("call", name, *(new.get(p, arg(p)) for p in order)), end or arg("out"))


def steps(start, length, step):
    return max(0, -((start - length) // step))


def grown(old, count, cells, inner):
    """Bytes of the accumulator ``old`` grown by ``count`` rounds of ``cells`` cells and ``inner`` bytes."""
    return 8 + 16 * (len(old) + count * cells) + count * inner if count else 0


def items(rng, limit=40):
    pool = None, True, False, 0, -7, 2**63 - 1, "", "é", "row", ID("row"), (), (1, ("x",))
    return tuple(rng.choice(pool) for _ in range(rng.randrange(limit)))


ITEM = ("item", arg("row"), arg("at"))
WRONG = None, True, 3, "text", ID("text"), (), (4, 5)

# Another step, a three-cell element and another parameter order.
triples = loop("triples", ("out", "row", "at"), 3, [("tuple", lit("T"), ITEM, arg("at"))])


def triple_cases(rng):
    cases = [("triples", (items(rng, 9), items(rng), rng.choice((0, 1, 2, 5, 38, 39, 40, 2**63 - 1))))
             for _ in range(80)]
    cases += [("triples", (out, row, at)) for out in WRONG for row in WRONG if type(row) is not str
              for at in (0, 1, 2, -1, True, None)]
    return cases + [("triples", ((), "text", 0), "unsupported"), ("triples", ((), (1,), 2**63))]


def triple_extent(_, args):
    out, row, at = args
    if type(out) is not tuple or type(row) is not tuple:
        return 0
    return grown(out, steps(at, len(row), 3), 1, 8 + 3 * 16)


# Swapped operands in the addition and in the pair; a literal tuple costs no storage.
swapped = loop("swapped", ("at", "row", "out"), 2,
               [("tuple", ITEM, lit(("kept", 1)))], swapped=True)

# The bound is one parameter and the items come from another, so a later item can be missing.
bounded = loop("bounded", ("row", "limit", "at", "out"), 1,
               [("tuple", lit("B"), ITEM)], bound="limit")


def bounded_cases(rng):
    cases = []
    for _ in range(120):
        row, limit = items(rng), items(rng)
        cases.append(("bounded", (row, limit, rng.choice((0, 0, 1, len(limit), len(row))), items(rng, 5))))
    return cases + [("bounded", (row, limit, at, out)) for row in ((), (1,), (1, 2, 3), None, 3)
                    for limit in ((), (1, 2), None, True) for at in (0, 1, -1, "0") for out in ((), (9,), 0)]


# Renamed entities, two cells appended each round, one from a chain of two callees.
chain = {
    "zeta": (("p",), ("tuple", arg("p"), ("tuple", arg("p")))),
    "eta": (("q", "r"), ("if", ("eq", arg("r"), lit("wrap")), ("call", "zeta", arg("q")),
                         ("call", "zeta", arg("r")))),
    "walk": loop("walk", ("at", "row", "how", "out"), 1, [("call", "eta", ITEM, arg("how")), arg("at")]),
}

# No recursion: fixed sizes that differ by path, and tuples kept in another tuple.
flat = {"flat": (("a", "b"), (
    "if", ("lt", arg("a"), lit(10)),
    ("tuple", arg("a"), ("tuple", arg("b"), lit("low"), arg("b"))),
    ("if", ("eq", arg("b"), lit(None)), arg("a"), ("tuple", ("add", arg("a"), lit(1)))))),
}


def flat_extent(_, args):
    a, b = args
    return 40 + 56 if a < 10 else 0 if b is None else 24


# A caller that starts a loop with literals and wraps its result.
caller = {
    "gather": loop("gather", ("row", "at", "out"), 2, [("tuple", ITEM)]),
    "front": (("row", "tag"), ("tuple", arg("tag"), ("call", "gather", arg("row"), lit(1), lit(())))),
}


def caller_extent(name, args):
    row, at, out = args if name == "gather" else (args[0], 1, ())
    if type(row) is not tuple or type(out) is not tuple:
        return 0
    return grown(out, steps(at, len(row), 2), 1, 24) + 40 * (name == "front")


# The refused shapes. Nodes are numbered in the order of the input expression.
def refused(name, order, body, node, **others):
    return {"entities": program(**{name: (order, body)}, **others), "functions": (name, *others),
            "refused": node}


plain = loop("plain", ("row", "at", "out"), 1, [ITEM])
ORDER, BODY = plain


def replaced(tree, old, new):
    if tree == old:
        return new
    return tuple(replaced(x, old, new) for x in tree) if type(tree) is tuple else tree


GROWTH = BODY[2][4]
PROGRAMS = [
    {"entities": program(triples=triples), "functions": ("triples",),
     "cases": triple_cases, "extent": triple_extent},
    {"entities": program(swapped=swapped), "functions": ("swapped",),
     "cases": lambda rng: [("swapped", (rng.randrange(45), items(rng), items(rng, 6))) for _ in range(120)],
     "extent": lambda _, a: grown(a[2], steps(a[0], len(a[1]), 2), 1, 40)},
    {"entities": program(bounded=bounded), "functions": ("bounded",), "cases": bounded_cases,
     "extent": lambda _, a: grown(a[3], steps(a[2], len(a[1]), 1), 1, 40)},
    {"entities": program(**chain), "functions": tuple(chain),
     "cases": lambda rng: [("walk", (rng.randrange(12), items(rng), rng.choice(("wrap", "no", 0, ())),
                                     items(rng, 6))) for _ in range(120)]
     + [("eta", (1, "wrap")), ("eta", (1, 2)), ("zeta", ((),))],
     "extent": lambda name, a: grown(a[3], steps(a[0], len(a[1]), 1), 2, 64) if name == "walk" else 64},
    {"entities": program(**flat), "functions": ("flat",),
     "cases": [("flat", (a, b)) for a in (9, 10, -2**63, 2**63 - 2, True, None, "9")
               for b in (None, 0, "é", (1, ()))], "extent": flat_extent},
    {"entities": program(**caller), "functions": tuple(caller),
     "cases": lambda rng: [("front", (items(rng), items(rng, 4))) for _ in range(60)]
     + [("gather", (items(rng), rng.randrange(9), items(rng, 6))) for _ in range(60)]
     + [("front", (row, 1)) for row in ((), (1,), None, True)], "extent": caller_extent},
    # The accumulator doubles.
    refused("double", ORDER, replaced(replaced(BODY, GROWTH, ("concat", arg("out"), arg("out"))),
                                      "plain", "double"), "double/0.10"),
    # The new cells come first, so nothing is appended.
    refused("front", ORDER, replaced(replaced(BODY, GROWTH, ("concat", GROWTH[2], arg("out"))),
                                     "plain", "front"), "front/0.10"),
    # A function value is called.
    refused("dynamic", ("f", "x"), ("tuple", ("apply", arg("f"), arg("x"))), "dynamic/0.1"),
    # The self call is not a tail call.
    refused("nested", ("row", "at"), ("if", ("lt", arg("at"), ("len", arg("row"))),
            ("tuple", ("call", "nested", arg("row"), ("add", arg("at"), lit(1)))), lit(())), "nested/0.6"),
]
