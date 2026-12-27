"""Input cases and language observations for the LLVM verification campaign."""

from functools import partial
from random import Random

from shear import Runtime
from shear.lang import LanguageError, run
from tests.live_support import admitted_run

from .native import ENTRY, ID
from .verify import ERROR

_LOW, _HIGH = -(2**31), 2**31 - 1
_WRONG_KIND = (
    "language", "wrong_kind",
    (("expected", "int"), ("got", "bool"), ("operation", "lt")),
    (ENTRY, ID("entry/0.1")),
)


def _integer(value, offset):
    result = value + offset if value < 0 else value
    return (str(value),), (0, f"{result}\n", ""), value


def cases(seed, n):
    """Yield CLI arguments, expected process results and corresponding values."""
    random = Random(seed)
    for value in (-1, _LOW, _LOW + 1, 0, 1, _HIGH - 1, _HIGH,
                  random.randint(_LOW, -1), random.randint(1, _HIGH)):
        yield _integer(value, n)
    for token, value in (("true", True), ("false", False)):
        yield (token,), (1, "", ERROR), value

    digits = str(random.randint(1, _HIGH))
    whitespace = random.choice((" ", "\t", "\n"))
    suffix = random.choice(("x", ".0", "e0"))
    malformed = (
        (), (digits, str(-int(digits))), ("+" + digits,),
        (random.choice((whitespace + digits, digits + whitespace)),),
        ("0" + digits,), (digits + suffix,),
        (random.choice(("True", "FALSE", "truE", "fAlse")),),
        (str(_LOW - random.randint(1, _HIGH)),),
        (str(_HIGH + random.randint(1, _HIGH)),),
    )
    for args in malformed:
        yield args, (2, "", ""), None

    yield _integer(-1, n)


def check_language(session, value, expected):
    """Check the ordinary and admitted observations for a parsed input."""
    if value is None:
        return
    state = session.target_runtime.active.state
    for route, execute in (
        ("ordinary", partial(run, Runtime(state), ENTRY)),
        ("admitted", partial(admitted_run, session, ENTRY)),
    ):
        if type(value) is bool:
            try:
                result = execute(value)
            except LanguageError as exc:
                actual = exc.error, str(exc)
                wanted = _WRONG_KIND, "entry: lt operands must be int"
                if actual != wanted:
                    raise AssertionError(f"{route}({value!r}): {actual!r} != {wanted!r}")
            else:
                raise AssertionError(f"{route}({value!r}) returned {result!r}")
        else:
            result = execute(value)
            wanted = int(expected[1])
            if type(result) is not int or result != wanted:
                raise AssertionError(f"{route}({value!r}): {result!r} != {wanted!r}")
