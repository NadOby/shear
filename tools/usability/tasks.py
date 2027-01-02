"""Tasks for the usability trial: what to write, and the cases that decide whether it is right.

The first case is shown in the task, and the others are not. What the others need is said in the text. No function of
this name is in docs/, in shear/language.sr or in programs/. But programs/ has similar ones, such as find_from, so an
agent of a trial must not have the repository. A case is the text of the arguments and of the result,
as the command reads and prints them. Two results of a call that fails: REFUSED and FAILS.
"""

from dataclasses import dataclass

REFUSED, FAILS = "(refused)", "(fails)"


@dataclass(frozen=True)
class Task:
    name: str
    size: str  # "small" for one or two functions, "moderate" for a program
    function: str  # what the cases call
    text: str
    cases: tuple[tuple[tuple[str, ...], str], ...]


SMALL = (
    Task("clamp", "small", "clamp", "Write a function clamp(n, low, high). It gives low if n is smaller than low, high if n is "
         "larger than high, and n otherwise. low is never larger than high.",
         ((("5", "1", "3"), "3"), (("0", "1", "3"), "1"), (("2", "1", "3"), "2"), (("-9", "-4", "4"), "-4"), (("3", "3", "3"), "3"))),
    Task("triangle", "small", "triangle", "Write a function triangle(n). It gives 1 + 2 + ... + n, and 0 if n is 0. n is never negative.",
         ((("4",), "10"), (("0",), "0"), (("1",), "1"), (("100",), "5050"), (("1000",), "500500"))),
    Task("count_even", "small", "count_even", "Write a function count_even(items). items is a list of numbers that are 0 or larger. "
         "It gives how many of them are even. There is no operator for the remainder: a number is even if taking away 2 "
         "again and again ends at 0.",
         ((("[1, 2, 4]",), "2"), (("[]",), "0"), (("[7]",), "0"), (("[0, 0, 3, 10]",), "3"))),
    Task("only_positive", "small", "only_positive", "Write a function only_positive(items). items is a list of numbers. It gives the "
         "list of those that are larger than 0, in the same order.",
         ((("[3, -1, 0, 2]",), "[3, 2]"), (("[]",), "[]"), (("[-5]",), "[]"), (("[1, 1]",), "[1, 1]"))),
    Task("position_of", "small", "position_of", "Write a function position_of(items, wanted). It gives the place of the first item that "
         "equals wanted, counted from 0, and none if there is no such item. The items are numbers or texts.",
         ((("[7, 8, 9]", "9"), "2"), (("[]", "1"), "none"), (("[4, 4]", "4"), "0"), (('["a", "b"]', '"b"'), "1"), (("[1]", "2"), "none"))),
    Task("interleave", "small", "interleave", "Write a function interleave(a, b). a and b are lists of the same length. It gives the list "
         "that takes one item of a, then one of b, and so on. The items are numbers or texts.",
         ((("[1, 2]", "[8, 9]"), "[1, 8, 2, 9]"), (("[]", "[]"), "[]"), (('["x"]', "[0]"), '["x", 0]'),
          (("[1, 3, 5]", "[2, 4, 6]"), "[1, 2, 3, 4, 5, 6]"))),
)

MODERATE = (
    Task("stock", "moderate", "stock_after", "Write a program for a store with one kind of product. An event is a list: [\"in\", n] when n "
         "pieces arrive, [\"out\", n] when a customer wants n pieces, [\"lost\", n] when n pieces break. n is 0 or larger. Write a "
         "function stock_after(events, start). It gives a list of two numbers: the pieces in the store after all events, and how "
         "many customers went away. A customer who wants more than there is gets nothing and goes away. If more pieces break "
         "than there are, 0 are left. start is 0 or larger. Use types for the events. Any other event must "
         "fail with an error.",
         ((('[["in", 5], ["out", 3], ["out", 9]]', "1"), "[3, 1]"), (("[]", "4"), "[4, 0]"),
          (('[["lost", 9], ["out", 0], ["out", 1]]', "3"), "[0, 1]"), (('[["sold", 1]]', "3"), FAILS))),
    Task("groups", "moderate", "totals", "An order is a list of a customer number and an amount, such as [7, 20]. Both are 0 or larger. "
         "Write a function totals(orders). It gives one item for each customer, in the order in which the customers appear "
         "first: the customer number, how many orders there are, and the sum of their amounts.",
         ((("[[7, 20], [3, 5], [7, 1]]",), "[[7, 2, 21], [3, 1, 5]]"), (("[]",), "[]"), (("[[1, 0]]",), "[[1, 1, 0]]"),
          (("[[1, 1], [2, 2], [3, 3], [2, 4], [1, 6]]",), "[[1, 2, 7], [2, 2, 6], [3, 1, 3]]"))),
    Task("turtle", "moderate", "journey", "A turtle stands at [0, 0] and looks up. It gets a list of commands: \"left\" and \"right\" turn it "
         "by a quarter, and a number n, which is 0 or larger, moves it n steps to where it looks. Up adds to the second "
         "number of the place, and right adds to the first. Write a function journey(commands). It gives the last place and "
         "the largest distance from the start at the end of a command, where the distance is the two numbers of the place "
         "without their signs, added.",
         ((('[2, "right", 3, "right", 4]',), "[[3, -2], 5]"), (("[]",), "[[0, 0], 0]"), (('["left", 5]',), "[[-5, 0], 5]"),
          (('[5, "left", "left", 5]',), "[[0, 0], 5]"))),
    Task("bosses", "moderate", "chain", "In a company each person has a number: 0, 1, 2 and so on. bosses is a list with the number of "
         "the boss of each person, and none for who has no boss. Write a function chain(bosses, person). It gives the list of "
         "person, the boss of person, the boss of that boss and so on. If the chain comes back to somebody who is already in "
         "it, or a number is not a person, the call must fail with an error.",
         ((("[none, 0, 1, 0]", "2"), "[2, 1, 0]"), (("[none]", "0"), "[0]"), (("[1, 0]", "0"), FAILS), (("[5]", "0"), FAILS),
          (("[none, 0]", "2"), FAILS), (("[none]", "-1"), FAILS), (("[none, 0, 1, 2, 3, 4]", "5"), "[5, 4, 3, 2, 1, 0]"))),
)

TASKS = {task.name: task for task in (*SMALL, *MODERATE)}
