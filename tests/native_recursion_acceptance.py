"""GH-359: native recursion with a proven depth gives the hosted results.

    python3 -B -m tests.native_recursion_acceptance [--seed N] [--programs N]

The room of each call is predicted here from the arguments, without the translator: the depth
times a frame of 24 bytes and 16 for each value that the waiting call still needs. Each call runs
in exactly that room, which ends at a protected page, and once with room to spare. Needs the LLVM
tools that tests/native_functions_harness.py names; tests/native_checks.py runs this.
"""
import argparse
import random
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments import native_recursion
from shear import EntityID
from shear.contracts import check_state
from shear.lang import load
from shear.syntax import parse
from tests import native_functions_harness as native
from tests import native_contracts_acceptance as contracts
from tests.native_contracts_acceptance import area, built, numbers
from tests.test_programs import PROGRAMS

LINKS = """
record Ints(items: int...)
fn sum_to(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        n + sum_to(n - 1)

# The call waits in the middle of an expression, with values on both sides.
fn mixed(n: int in 0.., a: int, b: int) -> int:
    if n == 0:
        a - b
    else:
        let twice = a + a
        (twice - b) + (mixed(n - 1, b, a - n) - (n + twice))

# Two calls wait in each other.
fn nested(n: int in 0.., a: int) -> int:
    if n == 0:
        a + 1
    elif a < 0:
        0 - a
    else:
        nested(n - 1, nested(n - 1, a) - 3)

# A tail call between waiting calls starts the same level again.
fn zigzag(n: int in 0.., turn: bool, a: int) -> int:
    if n == 0:
        a
    elif turn:
        zigzag(n, false, a + 1)
    else:
        2 * zigzag(n - 1, true, a) - a

# The list gets shorter. Each call needs room for its own part.
fn sum_list(t: Ints) -> int:
    if len(t) == 0:
        0
    else:
        t[0] + sum_list(t[1:])

fn inner_sum(t: Ints) -> int:
    if len(t) < 2:
        len(t)
    else:
        t[0] + inner_sum(t[1:len(t) - 1])

# Tail calls between waiting calls use the room of their level again.
fn stairs(n: int in 0.., k: int in 0.., a: int) -> int:
    if n == 0:
        a
    elif 0 < k:
        let pair = [a, k]
        let most = (pair if a < k else [k, a])
        stairs(n, k - 1, most[0] + len(most))
    else:
        1 + stairs(n - 1, 5, a)

# The condition waits, and both branches go on with the rest.
fn parity(n: int in 0..) -> bool:
    if n == 0:
        true
    else:
        (false if parity(n - 1) else true)

fn chooses(n: int in 0.., a: int) -> int | str:
    if n == 0:
        "end" if a == 3 else a
    else:
        let below = chooses(n - 1, a)
        let more = (chooses(n - 1, a + 1) if below == a else 7)
        n if more == "end" else below

# Errors come from any depth and name the place.
fn fails(n: int in 0.., t: Ints) -> int:
    if n == 0:
        t[0]
    else:
        1 + fails(n - 1, t) * t[n]

# One recursion waits above another.
fn outer(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        sum_to(n) + outer(n - 1)

fn wraps(n: int in 0..) -> int:
    sum_to(n + 1) + sum_to(n)
"""


def basic():
    return (PROGRAMS / "basic.sr").read_text(encoding="utf-8")


def frame(values):
    return 24 + 16 * values


ROOM = {
    "factorial": lambda n: n * frame(1),
    "fib": lambda n: n * frame(1),
    "sum_to": lambda n: n * frame(1),
    "mixed": lambda n, a, b: n * frame(3),
    "nested": lambda n, a: n * frame(1),
    "zigzag": lambda n, turn, a: n * frame(1),
    "sum_list": lambda t: len(t) * (frame(1) + area(len(t) - 1)) + area(len(t) - 1),
    "inner_sum": lambda t: len(t) * frame(1) + (len(t) + 1) * area(max(0, len(t) - 2)),
    "stairs": lambda n, _k, _a: n * (frame(0) + 2 * area(2)) + 2 * area(2),
    "parity": lambda n: n * frame(0),
    "chooses": lambda n, a: n * frame(2),
    "fails": lambda n, t: n * frame(2),
    "outer": lambda n: n * frame(1) + n * frame(1),
    "wraps": lambda n: (n + 1) * frame(1),
}


def few(rng, most):
    return rng.randrange(most)


DRAWS = {
    "factorial": lambda rng: (few(rng, 21),),
    "fib": lambda rng: (few(rng, 12),),
    "sum_to": lambda rng: (rng.choice((few(rng, 9), few(rng, 2000))),),
    "mixed": lambda rng: (few(rng, 40), rng.randint(-9, 9), rng.randint(-9, 9)),
    "nested": lambda rng: (few(rng, 8), rng.randint(-2, 9)),
    "zigzag": lambda rng: (few(rng, 30), rng.random() < .5, rng.randint(-3, 3)),
    "sum_list": lambda rng: (numbers(rng, 20),),
    "inner_sum": lambda rng: (numbers(rng, 20),),
    "stairs": lambda rng: (few(rng, 9), few(rng, 30), rng.randint(-3, 3)),
    "parity": lambda rng: (few(rng, 50),),
    "chooses": lambda rng: (few(rng, 8), rng.randint(0, 4)),
    "fails": lambda rng: (few(rng, 7), numbers(rng, 9)),
    "outer": lambda rng: (few(rng, 30),),
    "wraps": lambda rng: (few(rng, 30),),
}


def compare(rng, count, directory):
    text = basic() + LINKS
    state = load(parse(text))
    assert not check_state(state), check_state(state)[0]
    names = [line[3:].partition("(")[0] for line in text.splitlines() if line.startswith("fn ")]
    made, image = built(state, [name for name in names if name != "endless"], directory, native_recursion)
    assert not image.problems, image.problems
    for name, draw in DRAWS.items():
        tally = contracts.compare(made, image, [(name, draw(rng)) for _ in range(count)], ROOM)
        print(f"{name}: {tally}", flush=True)
    numbered = [name for name in DRAWS if name not in ("sum_list", "inner_sum")]
    cases = [(name, (-rng.randint(1, 5), *DRAWS[name](rng)[1:])) for name in numbered for _ in range(4)]
    for name, args in cases:
        refusal = native_recursion.refused(state, EntityID(name), args)
        assert native.exact(refusal) == made.hosted(name, args)[0][1], f"{name}{args}"
    print(f"broken contracts: {contracts.compare(made, image, cases, outside=True)}")


RECORDS = "record Ints(items: int...)\n"
RECURSION = "fn f(n: int in 0..) -> int:\n    if n == 0:\n        0\n    else:\n{}\n"
# (why, text, part of the reason). The function is f.
REFUSED = [
    ("the same number again", "fn f(n: int in 0..) -> int:\n    if n == 0:\n        0\n    else:\n        1 + f(n)\n",
     "no proven limit"),
    ("a number that can be below 0", "fn f(n: int) -> int:\n    if n == 0:\n        0\n    else:\n        1 + f(n - 1)\n",
     "no proven limit"),
    ("a step of 0", "fn f(n: int in 0..) -> int:\n    if n == 0:\n        0\n    else:\n        1 + f(n - 0)\n",
     "no proven limit"),
    ("one call gets smaller and the other does not", """
fn f(n: int in 0.., m: int in 0..) -> int:
    if n == 0 or m == 0:
        0
    elif n < m:
        1 + f(n - 1, m)
    else:
        1 + f(n, m - 1)
""", "no proven limit"),
    ("a tail call makes it larger", """
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    elif n == 7:
        f(n + 9)
    else:
        1 + f(n - 1)
""", "no proven limit"),
    ("a part that is as long", RECORDS + """
fn f(t: Ints) -> int:
    if len(t) == 0:
        0
    else:
        1 + f(t[0:len(t)])
""", "no proven limit"),
    ("a result that can be a list", RECORDS + """
fn f(n: int in 0..) -> Ints:
    if n == 0:
        []
    else:
        [n, ...f(n - 1)]
""", "its result can be a list"),
    ("no result type", "fn f(n: int in 0..):\n    if n == 0:\n        0\n    else:\n        1 + f(n - 1)\n",
     "its result can be a list"),
    ("a depth above it that changes", """
fn g(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n - 1)
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + f(n - 1) + g(f(n - 1) * f(n - 1))
""", None),
    ("a recursion far below it", """
fn g(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n - 1)
fn h(n: int in 0..) -> int:
    g(n) + 1
fn k(n: int in 0..) -> int:
    h(n) + 1
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        k(n) + f(n - 1)
""", "the depth below this call is not known"),
    ("too many places", RECURSION.format("".join(f"        let x{i} = f(n - 1)\n" for i in range(210)) + "        n"),
     "too many places"),
    ("a long expression", RECURSION.format("        [f(n - 1)" + ", n" * 900 + "][0]"), "too much is left to do"),
    ("a long sum", RECURSION.format("        f(n - 1)" + " + n" * 300), "too much is left to do"),
    ("two functions that call each other", """
fn g(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + f(n - 1)
fn f(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + g(n - 1)
""", "mutual recursion"),
]


def refusals(directory):
    for why, text, reason in REFUSED:
        if reason is None:  # the contract does not hold, so it does not get this far
            assert check_state(load(parse(text))), why
            continue
        state = load(parse(text))
        assert not check_state(state), (why, check_state(state)[0])
        names = [line[3:].partition("(")[0] for line in text.splitlines() if line.startswith("fn ")]
        try:
            built(state, names, directory, native_recursion)
        except native.Refused as error:
            assert reason in str(error), f"{why}: {error}"
        else:
            raise AssertionError(f"{why}: accepted")
    print(f"refused: {len(REFUSED)}")


DEEP = """
fn down(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + down(n - 1)

fn twice(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        1 + down(n) + twice(n - 1)

fn above(n: int in 0..) -> int:
    down(n) + 1
"""


def depths(directory):
    """The hosted limit of 100,000 waiting calls: below it results agree, and above it native
    code does not start."""
    made, image = built(load(parse(DEEP)), ["down", "twice", "above"], directory, native_recursion)
    most = native_recursion.DEEPEST
    contracts.compare(made, image, [("down", (most,)), ("down", (5000,)), ("twice", (60,)), ("above", (most - 1,))], {
        "above": lambda n: n * frame(0),
        "down": lambda n: n * frame(0), "twice": lambda n: n * frame(1) + n * frame(0)})
    for name, n in (("down", most + 1), ("down", 2**62), ("down", 2**63 - 1), ("twice", most // 2 + 1),
                    ("above", 2**62)):
        status = native.run(image, made, [lambda at, a=(name, (n,)): unsupported(at, *a)])
        assert not status[0], f"{name}({n}): {status[0]}"
    # An ordinary function knows its room, and the recursion that it calls refuses to start.
    status = native.run(image, made, [lambda at: unsupported(at, "above", (most + 1,), run=True)])
    assert not status[0], f"above({most + 1}): {status[0]}"
    print("depths passed")


LAYERS = 24
MISSING = """
fn g(n: int) -> int:
    n

fn lengths(n: int in 0.., t: Ints) -> int:
    if n == 0:
        len([...t, ...t])
    elif n == 7:
        len([...t, n, ...t])
    else:
        let rest = t[1:]
        rest[0] + g(n) + lengths(n - 1, t)
"""


def unusual(directory):
    """Programs that once were too slow to translate or gave code that LLVM refused."""
    text = "fn g0(a: int) -> int:\n    a + 1\n" + "".join(
        f"fn g{i}(a: int) -> int:\n    g{i - 1}(a) - g{i - 1}(a + 1)\n" for i in range(1, LAYERS + 1))
    text += RECURSION.format(f"        g{LAYERS}(n) + f(n - 1)")
    start = time.monotonic()
    made, image = built(load(parse(text)), ["f", *(f"g{i}" for i in range(LAYERS + 1))], directory / "layers",
                        native_recursion)
    contracts.compare(made, image, [("f", (0,)), ("g5", (3,))], None)
    assert time.monotonic() - start < 60, "the time to translate grows with the number of ways to a function"
    made, image = built(load(parse(RECORDS + MISSING)), ["lengths"], directory / "missing", native_recursion)
    contracts.compare(made, image, [("lengths", (0, (1, 2))), ("lengths", (7, (1, 2)))], None)
    print("unusual programs passed")


def unsupported(image, name, args, run=False):
    """The size of a call is refused, or the call itself, which then must not write to its storage."""
    inputs = native.place(args)
    out, symbols = image.out.start, image.symbols[EntityID(name)]
    more = (0, 2**62, out + native.ERROR_BYTES, out) if run else (out + native.ERROR_BYTES + 16, out)
    status, _ = image.call(symbols[run], inputs[-1].start, *more)
    assert status == native.UNSUPPORTED, f"status {status}"


# -- random functions ----------------------------------------------------------

HELP = """
fn place(t: Ints, one: int, i: int in 0..) -> int:
    if i < len(t):
        i if t[i] == one else place(t, one, i + 1)
    else:
        0 - 1

fn tens(n: int in 0..) -> int:
    if n == 0:
        0
    else:
        10 + tens(n - 1)
"""


def random_function(rng, own):
    """A function that calls itself in random places of random expressions."""
    left = [rng.randint(1, 3)]  # self calls that may still be written
    names = ["a", "b", "n"]

    def call():
        left[0] -= 1
        return f"{own}(n - {rng.choice((1, 1, 1, 2) if two else (1,))}, {whole(1)}, {whole(1)}, t)"

    def whole(depth):
        kind = rng.randrange(12 if depth else 3)
        if kind in (3, 4, 5) and left[0]:
            return call()
        if kind == 6:
            return f"({whole(depth - 1)} + {whole(depth - 1)})"
        if kind == 7:
            return f"({whole(depth - 1)} - {whole(depth - 1)})"
        if kind == 8:
            return f"({whole(depth - 1)} if {condition(depth - 1)} else {whole(depth - 1)})"
        if kind == 9:
            return rng.choice((f"t[{whole(depth - 1)}]", "t[n - 1]", "len(t)"))
        if kind == 10:
            return rng.choice((f"place(t, {whole(depth - 1)}, 0)", "tens(n)", f"[{whole(depth - 1)}, {whole(depth - 1)}][0]",
                               f"len([n, {whole(depth - 1)}])"))
        return str(rng.randint(-2, 3)) if kind == 0 else rng.choice(names)

    def condition(depth):
        return rng.choice((f"{whole(depth)} < {whole(depth)}", f"{whole(depth)} == {whole(depth)}"))

    def block(pad, depth):
        kind = rng.randrange(4) if depth else 0
        if kind == 1:
            name = f"x{rng.randrange(10**9)}"
            text = f"{pad}let {name} = {whole(2)}\n"
            names.append(name)
            text += block(pad, depth - 1)
            names.remove(name)
            return text
        if kind == 2:
            return (f"{pad}if {condition(1)}:\n{block(pad + '    ', depth - 1)}"
                    f"{pad}else:\n{block(pad + '    ', depth - 1)}")
        if kind == 3 and left[0]:  # often a call in tail position
            return f"{pad}{call()}\n"
        return f"{pad}{whole(3)}\n"

    two = rng.random() < .3
    guard = "    if n < 2:\n" if two else "    if n == 0:\n"
    end = rng.choice(("a", "b - a", "t[a]", "a + len(t)"))
    while True:
        left[0] = rng.randint(1, 3)
        body = block("        ", 3)
        if f"{own}(n" in body:
            return f"fn {own}(n: int in 0.., a: int, b: int, t: Ints) -> int:\n{guard}        {end}\n    else:\n{body}"


def waits(image, name):
    """Whether the code of a function keeps frames. Otherwise it is an ordinary loop."""
    number = image.symbols[EntityID(name)][1].rpartition("_")[2]
    return "label %place0" in image.ir.partition(f"@run{number}(")[2].partition("\n}")[0]


def generated(seed, programs, directory):
    """Starting the hosted compiler takes most of the time, so a program has many functions."""
    tally, loops, waiting = {}, 0, 0
    for first in range(0, 10 * programs, 20):
        if waiting >= programs:
            break
        texts = {f"f{at}": random_function(random.Random(seed * 100_003 + at), f"f{at}")
                 for at in range(first, first + 20)}
        state = load(parse(RECORDS + HELP + "".join(texts.values())))
        made, image = built(state, [*texts, "place", "tens"], directory / str(first), native_recursion)
        assert not image.problems, image.problems
        for name, text in texts.items():
            if not waits(image, name):
                loops += 1
                continue
            waiting += 1
            rng = random.Random(f"{seed} {name}")
            cases = [(name, (n, rng.randint(-3, 5), rng.randint(-3, 5), numbers(rng, 7)))
                     for n in (0, 1, 2, 3, 3, 4, 4, 5) for _ in range(3)]
            try:
                for outcome, count in contracts.compare(made, image, cases, None).items():
                    tally[outcome] = tally.get(outcome, 0) + count
            except BaseException:
                print(f"problem in {name} of seed {seed}:\n{text}", flush=True)
                raise
    print(f"random functions: {waiting}, {loops} loops left out, {tally}")
    assert waiting >= programs and min(tally.get("ok", 0), tally.get("error", 0)) > programs, "too little was tested"


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--programs", type=int, default=60)
    options = parser.parse_args()
    native.require_tools()
    print(f"seed {options.seed}", flush=True)
    rng, start = random.Random(options.seed), time.monotonic()
    with TemporaryDirectory() as directory:
        refusals(Path(directory))
        depths(Path(directory) / "depths")
        unusual(Path(directory))
        compare(rng, 30, Path(directory) / "functions")
        generated(options.seed, options.programs, Path(directory))
    print(f"native recursion passed in {time.monotonic() - start:.0f} s")


if __name__ == "__main__":
    sys.exit(main())
