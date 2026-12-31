"""GH-316: the programs in programs/ load from disk and give the right results."""
import math
import unittest
from pathlib import Path

from shear import EntityID, Runtime
from shear.canonical import canonicalize
from shear.contracts import check_state
from shear.lang import load, run
from shear.syntax import parse

PROGRAMS = Path(__file__).resolve().parents[1] / "programs"


def program(name):
    return load(parse((PROGRAMS / f"{name}.shear").read_text(encoding="utf-8")))


def fizzbuzz(limit):
    words = {(True, True): "FizzBuzz", (True, False): "Fizz", (False, True): "Buzz"}
    return tuple(words.get((n % 3 == 0, n % 5 == 0), n) for n in range(1, limit + 1))


class Programs:
    @classmethod
    def setUpClass(cls):
        cls.runtime = Runtime(program(cls.name))

    def run_(self, name, *args):
        return run(self.runtime, EntityID(name), *args)

    def gives(self, expected, name, *args):
        self.assertEqual(canonicalize(expected), canonicalize(self.run_(name, *args)))

    def test_every_condition_is_proven(self):
        self.assertEqual([], list(check_state(program(self.name))))


class BasicTests(Programs, unittest.TestCase):
    name = "basic"

    def test_hello(self):
        self.assertEqual("Hello, world!", self.run_("hello"))

    def test_max_of(self):
        for a, b in ((1, 2), (2, 1), (3, 3), (-5, 0)):
            self.assertEqual(max(a, b), self.run_("max_of", a, b))

    def test_factorial(self):
        for n in range(12):
            self.assertEqual(math.factorial(n), self.run_("factorial", n))

    def test_both_forms_of_fibonacci(self):
        expected = [0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55]
        self.assertEqual(expected, [self.run_("fib", n) for n in range(11)])
        self.assertEqual(expected, [self.run_("fib_loop", n, 0, 1) for n in range(11)])

    def test_gcd(self):
        for a in range(1, 13):
            for b in range(1, 13):
                self.assertEqual(math.gcd(a, b), self.run_("gcd", a, b))

    def test_lists(self):
        for items in ((), (4,), (1, 2, 3), (5, 5, -2, 0)):
            self.assertEqual(sum(items), self.run_("sum_from", items, 0, 0))
            self.gives(items[::-1], "reverse_from", items, 0, ())
            for value in (0, 1, 3, 5):
                place = items.index(value) if value in items else None
                self.assertEqual(place, self.run_("find_from", items, value, 0))

    def test_fizzbuzz(self):
        for limit in (0, 1, 3, 5, 15, 47):
            self.gives(fizzbuzz(limit), "fizzbuzz", limit, 1, 1, 1, ())


class NumberTests(Programs, unittest.TestCase):
    name = "numbers"

    def test_division_is_that_of_python(self):
        numbers = (*range(-20, 21), 10**30, -10**30)
        for a in numbers:
            for b in (1, 2, 3, 7, 19, 20, 21, 10**9):
                self.assertEqual((a // b, a % b), (self.run_("quotient", a, b), self.run_("remainder", a, b)))

    def test_division_by_zero_is_refused(self):
        source = (PROGRAMS / "numbers.shear").read_text(encoding="utf-8")
        for divisor in ("0", "-2", "n"):
            state = load(parse(f"{source}\nfn wrong(n: int):\n    quotient(n, {divisor})\n"))
            (found,) = check_state(state)
            self.assertIn("b of quotient needs int in 1..", str(found))

    def test_functions_that_divide(self):
        for a in range(13):
            self.assertEqual(a % 2 == 0, self.run_("is_even", a))
            self.gives(tuple(map(int, reversed(str(a * 97)))), "digits", a * 97, ())
            self.assertEqual((-3) ** a, self.run_("to_the_power", -3, a, 1))
            for b in range(13):
                self.assertEqual(math.gcd(a, b), self.run_("gcd_by_division", a, b))
        self.assertEqual(fizzbuzz(31), tuple(self.run_("fizz_line", n) for n in range(1, 32)))


if __name__ == "__main__":
    unittest.main()
