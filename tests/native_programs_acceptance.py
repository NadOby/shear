"""GH-316: every program in programs/ gives the same result natively as hosted.

    python3 -B -m tests.native_programs_acceptance [--seed N]

Each function of a program is either compared with the hosted machine, on drawn
arguments that keep its contract, or listed in REFUSED with the reason that the
translator gives. A function in neither table is a failure. Needs the LLVM tools
that tests/native_functions_harness.py names; tests/native_checks.py runs this.
"""
import argparse
import random
import signal
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from shear import EntityID
from shear.relations import relation_of
from tests import native_functions_harness as native
from tests import native_functions_fuzz as fuzz
from tests.native_functions_acceptance import compare
from tests.test_programs import PROGRAMS, formula, program

TRANSLATOR, PROVEN = "experiments.native_programs", "experiments.native_functions"
CASES = 40
NOT_TAIL = "recursion that is not a tail call"


def numbers(rng, low=-9, high=9, most=12):
    return tuple(rng.randint(low, high) for _ in range(rng.randrange(most)))


def fizzbuzz(rng):
    n, limit = rng.randint(1, 40), rng.randint(0, 300)
    n = min(n, limit + 1)
    return limit, n, (n - 1) % 3 + 1, (n - 1) % 5 + 1, numbers(rng, most=3)


def reverse(rng):
    items = numbers(rng)
    return items, rng.randint(0, len(items)), numbers(rng, most=3)


def root(parents, node):
    while node < len(parents) and parents[node] < node:
        node = parents[node]
    return node


# Results of unfixed size take one tuple: 8 bytes for its length and 16 for each item.
def one_tuple(name, args):
    if name in ("summarize", "scan", "describe", "example"):  # from summary.sr
        summary = 0 if name in ("summarize", "describe") and not args[0] else 8 + 16 * 4
        both = 8 + 16 * 2 if name in ("describe", "example") else 0
        return summary + both + (8 + 16 * 7 if name == "example" else 0)  # its own seven numbers
    if name in ("first_n", "safe_first_n"):  # a new list, also if it is empty
        return 8 + 16 * args[1] if args[1] <= len(args[0]) else 0  # else the list itself
    if name == "put" or name == "join" and root(args[0], args[1]) != root(args[0], args[2]):
        return 8 + 16 * len(args[0])
    zero, one, two, three = ("number", 0), ("number", 1), 8 + 16 * 2, 8 + 16 * 3
    if name == "joined":
        return 0 if "full" in args else 8 + 16 * 4
    if name == "power":
        return two if args[1] == 0 else 0 if args[1] == 1 else three
    if name == "plus":  # the formulas that it compares with are new lists too
        a, b = args
        return two if a == zero else 2 * two if b == zero else 2 * two + three
    if name == "times":
        a, b = args
        return (2 * two if a == zero else 3 * two if b == zero or a == one else 4 * two if b == one
                else 4 * two + three)
    grown = {"fizzbuzz": lambda limit, n, *_: limit + 1 - n,
             "reverse_from": lambda items, i, _done: len(items) - i,
             "digits": lambda n, _done: len(str(n))}.get(name)
    return 8 + 16 * (len(args[-1]) + grown(*args)) if grown and grown(*args) else 0


BASIC = {
    "hello": lambda rng: (),
    "max_of": lambda rng: (rng.randint(-3, 3), rng.randint(-3, 3)),
    "fib_loop": lambda rng: (rng.randint(0, 91), 0, 1),
    "gcd": lambda rng: (rng.randint(1, 400), rng.randint(1, 400)),
    "sum_from": lambda rng: (items := numbers(rng), rng.randint(0, len(items)), rng.randint(-9, 9)),
    "reverse_from": reverse,
    "find_from": lambda rng: (numbers(rng, 0, 9), rng.randint(0, 9), rng.randint(0, 3)),
    "fizz": lambda rng: (rng.randint(0, 99), rng.randint(1, 3), rng.randint(1, 5)),
    "fizzbuzz": fizzbuzz,
}
# The last addition gives fib(93), which needs over 64 bits: native code reports "unsupported",
# even where the hosted result itself still fits, as fib(92) does.
BASIC_LIMITS = [("fib_loop", (n, 0, 1), True) for n in (92, 93, 100)]


def wide(rng):
    """A 64-bit integer, often small or at the end of the range."""
    return rng.choice((rng.randint(-9, 9), rng.randint(-99, 99), rng.randint(-10**6, 10**6),
                       rng.randint(-2**63, 2**63 - 1), rng.choice((2**63 - 1, -2**63))))


def positive(rng):
    return max(1, wide(rng))


def not_below_zero(rng):
    return max(0, wide(rng))


NUMBERS = {
    "quotient": lambda rng: (wide(rng), positive(rng)),
    "quotient_from": lambda rng: (max(b := positive(rng), positive(rng)), b, b, 1, rng.randint(0, 5)),
    "remainder": lambda rng: (wide(rng), positive(rng)),
    "gcd_by_division": lambda rng: (not_below_zero(rng), not_below_zero(rng)),
    "is_even": lambda rng: (rng.randint(-10**6, 10**6),),
    "to_the_power": lambda rng: (rng.randint(-3, 3), rng.randint(0, 9), rng.randint(-3, 3)),
    "digits": lambda rng: (rng.randint(0, 10**6), numbers(rng, most=3)),
    "fizz_line": lambda rng: (rng.randint(-999, 999),),
}
# Near the ends of the range, where a product on the way could leave it.
EDGES = [(name, (a, b)) for name in ("quotient", "remainder") for a in (-2**63, -2**63 + 1, 2**63 - 1)
         for b in (1, 2, 94, 2**31, 2**62 + 1, 2**63 - 2, 2**63 - 1)]
EDGES += [(name, (a, *more)) for name, more in (("is_even", ()), ("digits", ((),)))
          for a in (2**63 - 1, 2**62)]
READS_ITSELF = "the accumulator may only be extended, passed on or returned"
GRAPH = {"contains": lambda rng: (numbers(rng, 0, 9), rng.randint(0, 9), rng.randint(0, 3))}
BUILT = "a step passes on a value it built"


def table(rng, least=0):
    return tuple(rng.randint(0, i) for i in range(rng.randrange(least, 12)))


COMPONENTS = {
    "root": lambda rng: (table(rng), rng.randrange(12)),
    "put": lambda rng: (held := table(rng, 1), rng.randrange(len(held)), rng.randrange(20)),
    "join": lambda rng: (held := table(rng, 1), rng.randrange(len(held)), rng.randrange(len(held))),
    "count_roots": lambda rng: (held := table(rng), rng.randint(0, len(held)), rng.randrange(5)),
}
EMPTY = ("empty",)
SMALL_TREES = EMPTY, ("branch", EMPTY, 2, EMPTY), ("branch", ("branch", EMPTY, -1, EMPTY), 3, EMPTY)
SORTED_TREE = {
    "contains": lambda rng: (rng.choice(SMALL_TREES), rng.randint(-2, 4)),
    "joined": lambda rng: (rng.choice(("full", *SMALL_TREES)), 1, rng.choice(("full", *SMALL_TREES))),
}
DERIVATIVE = {
    "plus": lambda rng: (formula(rng, 1), formula(rng, 1)),
    "times": lambda rng: (formula(rng, 1), formula(rng, 1)),
    "power": lambda rng: (formula(rng, 1), rng.randrange(4)),
    "raised": lambda rng: (rng.randint(-3, 3), rng.randrange(9), 1),
}
EVENTS = "deposit", "withdrawal", "transfer"


def events(rng):
    return tuple((rng.choice(EVENTS), rng.randint(-9, 99)) for _ in range(rng.randrange(9)))


LEDGER = {f"{one}_amount": lambda rng: (rng.choice(events(rng) or (("transfer", 1),)),) for one in EVENTS}
LEDGER |= {f"{one}_total": lambda rng: (held := events(rng), rng.randint(0, len(held) + 1), rng.randint(-9, 9))
           for one in EVENTS}
SUMMARY = {
    "summarize": lambda rng: (numbers(rng),),
    "scan": lambda rng: (numbers(rng), rng.randrange(5), *(rng.randint(-9, 9) for _ in range(4))),
    "count_above": lambda rng: (numbers(rng), rng.randint(-9, 9)),
    "count_above_from": lambda rng: (numbers(rng), rng.randint(-9, 9), rng.randrange(5), rng.randrange(5)),
    "describe": lambda rng: (numbers(rng), rng.randint(-9, 9)),
    "example": lambda rng: (),
}


def runs(rng):
    return tuple((rng.randint(-2, 2), rng.randint(1, 4)) for _ in range(rng.randrange(6)))


def equal_or_not(rng):
    a = numbers(rng, 0, 1, 4)
    return a, rng.choice((a, numbers(rng, 0, 1, 4))), rng.randrange(3)


RLE = {
    "max_from": lambda rng: (held := runs(rng), rng.randint(0, len(held)), rng.randrange(5)),
    "longest_run": lambda rng: (runs(rng),),
    "count_from": lambda rng: (held := (1, *numbers(rng, 0, 2)), rng.randint(1, len(held)), rng.randint(1, 5)),
    "count_runs": lambda rng: (numbers(rng, 0, 2),),
    "same": equal_or_not,
    "first_n": lambda rng: (held := numbers(rng), rng.randint(0, len(held))),
    "safe_first_n": lambda rng: (numbers(rng), rng.randrange(14)),
}
RAISES = dict.fromkeys(("run_at", "run_at_or"), "unsupported instruction FAIL")
# program -> (functions with a generator of arguments, cases beyond the native limits,
# functions refused with the reason, also if it is in a function that they call, functions that never end)
# Numbers at the ends of 64 bits, and empty lists, which are drawn only by chance. True: no 64-bit result.
MOST, LEAST = 2**63 - 1, -2**63
SUMMARY_LIMITS = [("summarize", ((),)), ("describe", ((), 0)), ("summarize", ((MOST, LEAST),)),
                  ("summarize", ((MOST, 1),), True)]
LEDGER_LIMITS = [("deposit_total", ((), 0, MOST)), ("deposit_total", ((("deposit", 1),), 0, MOST), True)]
RLE_LIMITS = [("safe_first_n", ((1, 2, 3), MOST)), ("safe_first_n", ((), 0)),
              ("longest_run", (((LEAST, MOST),),)), ("count_runs", ((),))]
EXPECTED = {"basic": (BASIC, BASIC_LIMITS, {"factorial": NOT_TAIL, "fib": NOT_TAIL}, {"endless": (1,)}),
            "components": (COMPONENTS, [], {
                **dict.fromkeys(("join_edges", "components", "count_components"), BUILT),
                **dict.fromkeys(("count_up", "roots"), READS_ITSELF)}, {}),
            # They run with native_recursion, see tests/native_recursion_acceptance.py.
            "expressions": ({}, [], dict.fromkeys(
                ("value_of", "sum_of", "product_of", "names_in", "names_from"), "mutual recursion"), {}),
            # And these with tests/native_built_acceptance.py.
            "sorted_tree": (SORTED_TREE, [], dict.fromkeys(
                ("insert", "insert_all", "tree_of", "sum_between"), NOT_TAIL), {}),
            "derivative": (DERIVATIVE, [], dict.fromkeys(("derivative", "value_at"), NOT_TAIL), {}),
            "ledger": (LEDGER, LEDGER_LIMITS, {}, {}),
            # Two more run with native_recursion, see tests/native_built_acceptance.py.
            "rle": (RLE, RLE_LIMITS, RAISES | dict.fromkeys(("decode_from", "decode_run", "decode", "roundtrip"), "mutual recursion")
                    | dict.fromkeys(("encode_from", "encode"), "every step must extend one accumulator parameter"), {}),
            "summary": (SUMMARY, SUMMARY_LIMITS, {}, {}),
            "graph": (GRAPH, [], dict.fromkeys(("add_new", "reach_from", "reachable"), READS_ITSELF), {}),
            "numbers": (NUMBERS, EDGES + [("quotient_from", (2**63 - 1, 1, 1, 1, 1), True)], {}, {})}


def needed(state, name):
    """A function and all that it calls."""
    found = [EntityID(name)]
    for one in found:
        relations = [relation_of(state.values[node]) for node in state.owned_subtree(one)]
        found += sorted({relation.roles["target"] for relation in relations
                         if relation is not None and relation.kind == "call"} - {*found})
    return [one.value for one in found]


def refusal(translator, state, name, directory):
    try:
        native.translate(translator, native.Program(state, needed(state, name)), directory)
    except native.Refused as error:
        return str(error)
    return None


def enter(image, symbol, args, size):
    """Call one entry directly, without storage: the size of a result, or the result."""
    cells, out = native.place(args), image.out.start
    root = out + native.ERROR_BYTES
    given = (root + 16, out) if size else (root, 0, root, out)
    raise AssertionError(f"{symbol} ended with {image.call(symbol, cells[-1].start, *given)[0]}")


def check(stem, translator, proven, rng, root):
    state = program(stem)
    same, limits, refused, unending = EXPECTED[stem]
    source = (PROGRAMS / f"{stem}.sr").read_text(encoding="utf-8")
    named = {line[3:].partition("(")[0] for line in source.splitlines() if line.startswith("fn ")}
    assert named == {*same, *refused, *unending}, (
        f"{stem}: functions without an expectation {named ^ {*same, *refused, *unending}}")
    listed = [*same, *unending]
    if listed:
        made = native.Program(state, listed)
        built = native.translate(translator, made, root / stem)
        assert not built.problems, built.problems
        cases = [(name, draw(rng)) for name, draw in same.items() for _ in range(CASES)] + limits
        _, tally = compare(made, built, cases, one_tuple)
        print(f"{stem}: {len(cases)} cases, {tally}")
    for name, reason in refused.items():
        got = refusal(translator, state, name, root / f"{stem}-{name}")
        assert got is not None and reason in got, f"{name} must be refused: {reason}; got {got}"
    for name, args in unending.items():
        # It must still run when the time is up: no result, no error, no lack of stack.
        entries = *built.symbols[EntityID(name)], built.limited[EntityID(name)]
        messages = native.run(built, made, [
            lambda image, symbol=symbol, at=at: enter(image, symbol, args, at == 0)
            for at, symbol in enumerate(entries)], seconds=2)
        wanted = f"crash: child ended with -{int(signal.SIGALRM)}"
        assert messages == [wanted] * 3, f"{name} must not end: {messages}"
        assert refusal(proven, state, name, root / f"{stem}-{name}"), (
            f"{name}: {PROVEN} must refuse a loop that it cannot prove to end")


def fixed_sizes():
    """Which loops have a result of fixed size, so that a caller may compute with it."""
    i, v, lit = ("arg", "i"), ("arg", "v"), lambda value: ("lit", value)
    # Its steps build tuples, so it is not one of them and its storage has to be counted.
    pairs = "if", ("lt", lit(0), i), ("let", "v", ("tuple", i, i), ("call", "p", ("sub", i, ("len", v)))), lit(7)
    plain = "if", ("lt", lit(0), i), ("call", "p", ("sub", i, lit(1))), lit(7)
    main = "tuple", ("call", "p", i), i
    added = "add", ("call", "p", i), i
    # Every loop ends with a call of the next one. Each needs its own stack once, not twice.
    chain = {f"c{at}": (("i",), ("if", ("lt", lit(0), i), ("call", f"c{at}", ("sub", i, lit(1))),
                                 ("call", f"c{at + 1}", lit(2)))) for at in range(30)}
    chain |= {"c30": (("i",), i), "main": (("i",), ("call", "c0", i))}
    rows = [(n,) for n in (0, 1, 3, 9)]
    for functions, taken in (({"p": (("i",), pairs), "main": (("i",), main)}, True),
                             ({"p": (("i",), plain), "main": (("i",), main)}, True),
                             ({"p": (("i",), plain), "main": (("i",), added)}, True), (chain, True),
                             ({"p": (("i",), pairs), "main": (("i",), added)}, False)):
        (answer,) = fuzz.compare(TRANSLATOR, [(functions, rows)], 0)
        assert (type(answer) is list) == taken, f"{[*functions]}: {answer}"
        bad = [row for row in answer if row[3]] if taken else []
        assert not bad, f"{functions}: {bad}"
    print("loops with a result of fixed size passed")


def slices():
    """Parts of lists whose ends change from step to step, or that a helper of unfixed size takes."""
    i, xs, ys, out, lit = *(("arg", name) for name in ("i", "xs", "ys", "out")), lambda value: ("lit", value)
    length = "len", ys

    def loop(start, stop):
        again = "call", "main", xs, ("add", i, lit(1)), ("concat", out, ("slice", ys, start, stop)), ys
        return {"main": (("xs", "i", "out", "ys"), ("if", ("lt", i, ("len", xs)), again, out))}

    cut = ("t", "p", "q"), ("slice", ("arg", "t"), ("arg", "p"), ("arg", "q"))
    called = {"cut": cut, "main": (("t", "p", "q"), ("call", "cut", lit(()), ("arg", "p"), ("arg", "q")))}
    passed = {"cut": cut, "main": (("t", "p", "q"), ("call", "cut", *(("arg", name) for name in "tpq")))}
    joined = {"join": (("t", "u"), ("concat", ("arg", "t"), ("arg", "u"))),
              "main": (("t", "u"), ("call", "join", ("arg", "t"), ("arg", "u")))}
    rows = [((1,) * n, 0, (), (4, 5, 6)) for n in range(6)]
    ends = [(items, p, q) for items in ((), (1, 2, 3)) for p in range(-1, 5) for q in range(-1, 5)]
    for translator in (TRANSLATOR, PROVEN):
        for functions, cases in ((loop(lit(0), i), rows), (loop(i, length), rows), (loop(i, i), rows),
                                 (loop(lit(1), length), rows), (called, ends), (passed, ends),
                                 (joined, [((), ()), ((1, 2), ()), ((1,), (2, 3))])):
            (answer,) = fuzz.compare(translator, [(functions, cases)], 1)
            assert type(answer) is list and len(answer) == len(cases), f"{[*functions]}: {answer}"
            bad = [row for row in answer if row[3]]
            assert not bad, f"{translator} {functions}: {bad}"
    print("parts of lists passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    options = parser.parse_args()
    native.require_tools()
    print(f"seed {options.seed}", flush=True)
    stems = {path.stem for path in PROGRAMS.glob("*.sr")}
    assert stems == set(EXPECTED), f"programs without an expectation: {stems ^ set(EXPECTED)}"
    translator, proven = native.Translator(TRANSLATOR), native.Translator(PROVEN)
    rng = random.Random(options.seed)
    fixed_sizes()
    slices()
    with TemporaryDirectory() as directory:
        for stem in sorted(stems):
            check(stem, translator, proven, rng, Path(directory))
    print("native programs passed")


if __name__ == "__main__":
    sys.exit(main())
