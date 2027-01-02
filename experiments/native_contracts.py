"""GH-329: native code that gets its room from proven contracts.

native_functions must know the exact size of a result before it runs, so it refuses a
loop that reads the list it is building. Here the contract gives a limit instead:

    requires: len(found) <= limit              the list that a loop passes on
    guarantees: ... len(result) <= limit       the list that a function returns

``limits`` takes these from a program that the checker has proven. ``translate`` uses
them only for functions that native_programs refuses. docs/experimental/GH-329.md has
the design.

Storage of such a function: first the one list that its loop passes on, called the kept
list, then the values of one step. Every step uses the second part again. A list that is
returned is moved to the start, so that the caller can use the rest again.

The room is a formula over the arguments. Each write is still checked against the end of
the storage, and status 6 reports a limit that does not hold.
"""
from dataclasses import dataclass, field, replace

from experiments import native_functions as strict
from experiments.native_functions import INT, TUPLE, Body, Refused, V
from shear import contracts, facts
from shear.constraints import EvaluationContext
from shear.lang import _decode, _definition_of
from shear.runtime import _evaluate_admission_constraint

__all__ = ["Limits", "Refused", "limits", "refused", "translate"]


# -- formulas ------------------------------------------------------------------
# A formula is a sum, (constant, ((atom, factor), ...)), so equal parts always meet. An atom is
# ("param", i), an integer argument, ("len", i), the length of a list argument, ("height", i),
# ("path", i), ("nodes", i) or ("cells", i), measures of nested data that native_recursion explains, or
# ("mul", a, b) or ("max", a, b) of two formulas.

LARGEST = 4000  # parts of one formula
MEASURES = ("height", "path", "nodes", "cells")  # of nested data, as the entrance counts them


def number(value):
    return value, ()


def atom(*parts):
    return 0, ((parts, 1),)


def scaled(one, factor):
    return one[0] * factor, tuple((part, held * factor) for part, held in one[1] if factor)


def add(a, b):
    terms = dict(a[1])
    for part, factor in b[1]:
        terms[part] = terms.get(part, 0) + factor
    return a[0] + b[0], tuple(sorted(((part, factor) for part, factor in terms.items() if factor), key=repr))


def sub(a, b):
    return add(a, scaled(b, -1))


def mul(a, b):
    if not b[1]:
        return scaled(a, b[0])
    return atom("mul", a, b) if a[1] else scaled(b, a[0])


def positive(one):
    """Whether a formula is certainly 0 or more."""
    def sure(part):
        return part[0] in ("len", *MEASURES) or part[0] in ("mul", "max") and (
            all if part[0] == "mul" else any)(map(positive, part[1:]))

    return one[0] >= 0 and all(factor > 0 and sure(part) for part, factor in one[1])


def greater(a, b):
    """The larger of two."""
    if positive(sub(a, b)):
        return a
    return b if positive(sub(b, a)) else atom("max", *sorted((a, b), key=repr))


def area(length):
    """The bytes of a tuple with at most ``length`` items."""
    return add(scaled(greater(length, number(0)), 16), number(8))


def parts(one):
    """How many parts a formula has, and its largest number."""
    count, most = 1, abs(one[0])
    for part, factor in one[1]:
        count, most = count + 1, max(most, abs(factor))
        for inner in part[1:] if part[0] in ("mul", "max") else ():
            more, large = parts(inner)
            count, most = count + more, max(most, large)
    return count, most


def swap(one, leaf, most, floor=lambda part: False):
    """``one`` with ``leaf(atom, most)`` for each argument, or None. With ``most`` the result may be
    too large, but never too small. What is subtracted must then be exact, or it is left out if
    ``floor`` says that it is never below 0."""
    found = number(one[0])
    for part, factor in one[1]:
        above = most and factor > 0
        if part[0] not in ("mul", "max"):
            new = leaf(part, above)
            if new is None and most and factor < 0 and floor(part):
                new = number(0)
        else:
            a, b = (swap(inner, leaf, above and part[0] == "max", floor) for inner in part[1:])
            if above and part[0] == "mul" and None in (a, b) and all(map(positive, part[1:])):
                a, b = (swap(inner, leaf, True, floor) for inner in part[1:])  # neither can be below 0
            new = None if a is None or b is None else (mul if part[0] == "mul" else greater)(a, b)
        if new is None:
            return None
        found = add(found, scaled(new, factor))
    return found


# -- limits from contracts -----------------------------------------------------

@dataclass(frozen=True)
class Limits:
    """What is proven about one function."""

    atom: bool  # a result is never a tuple
    result: tuple  # lengths that a result that is a tuple cannot exceed
    lists: dict  # index of a parameter -> lengths that this list cannot exceed
    numbers: dict  # index of a parameter -> values that this integer cannot exceed
    counts: frozenset = frozenset()  # indices of the parameters that are integers of 0 or more
    always: frozenset = frozenset()  # indices of the parameters that are always tuples
    nested: dict = field(default_factory=dict)  # like ``lists``, for lists that can hold tuples
    longest: tuple = ()  # like ``result``, for such a list


def formula(code, params, lists):
    """Input-form code as a formula, or None. Only parameters in ``lists`` have a known length."""
    kind, *operands = code
    if kind == "lit":
        return number(operands[0]) if type(operands[0]) is int else None
    if kind == "arg":
        return atom("param", params.index(operands[0])) if operands[0] in params else None
    if kind == "len" and operands[0][0] == "arg" and operands[0][1] in lists:
        return atom("len", params.index(operands[0][1]))
    if kind in ("add", "sub", "mul"):
        a, b = (formula(one, params, lists) for one in operands)
        return None if a is None or b is None else {"add": add, "sub": sub, "mul": mul}[kind](a, b)
    return None


def greatest(condition, name, params, lists, integer=False):
    """What the length of the list ``name``, or the integer itself, cannot exceed if
    ``condition`` holds: each formula that is found."""
    sought = ("arg", name) if integer else ("len", ("arg", name))

    def under(code, holds):
        kind, *operands = code
        found = None
        if kind == "lit":
            return IMPOSSIBLE if (operands[0] is True) != holds else ()
        if kind == "if":
            cond, then, other = operands
            yes, no = both(under(cond, True), under(then, holds)), both(under(cond, False), under(other, holds))
            if yes is IMPOSSIBLE or no is IMPOSSIBLE:
                return no if yes is IMPOSSIBLE else yes
            return tuple(dict.fromkeys(greater(a, b) for a in yes for b in no))[:CHOICES]
        if kind == "lt" and holds and operands[0] == sought:
            found = formula(operands[1], params, lists)
            found = found and sub(found, number(1))
        elif kind == "lt" and not holds and operands[1] == sought:
            found = formula(operands[0], params, lists)
        elif kind == "eq":
            for one, other in (operands, operands[::-1]):
                if not integer and other[0] == "lit":
                    if one == ("item", ("inspect", ("arg", name)), ("lit", 0)) and (other[1] == "tuple") != holds:
                        return IMPOSSIBLE
                    if holds and one == ("arg", name) and type(other[1]) is not tuple:
                        return IMPOSSIBLE  # it is not a list at all
                if holds and one == sought:
                    found = formula(other, params, lists)
        return () if found is None else (found,)

    def both(a, b):
        return IMPOSSIBLE if IMPOSSIBLE in (a, b) else tuple(dict.fromkeys(a + b))[:CHOICES]

    found = under(condition, True)
    return () if found is IMPOSSIBLE else found


CHOICES = 4  # limits that are kept for one list or number
IMPOSSIBLE = ("impossible",)


def plain(fact):
    """Whether no item of a list with this type is itself a tuple."""
    return "tuple" not in facts.kinds(facts.every_part(
        tuple(one for one in facts.opened(fact) if one.kind == "tuple")))


def refuse_checked_calls(state, names):
    """Refuse a function with ``on_unknown: check``. Its calls may have to be checked when they happen, and the
    instructions do not say so. Whoever passes instructions to a translator asks this before."""
    lenient = contracts.program_of(state).lenient
    for name in names:
        if name in lenient:
            raise ValueError(f"{name.value} allows calls that are not proven")


def limits(state, names):
    """The proven limits of ``names``, which are entities of the loaded program ``state``."""
    failures = contracts.check_state(state)
    if failures:
        raise ValueError(f"not proven: {failures[0]}")
    program, found = contracts.program_of(state), {}
    refuse_checked_calls(state, names)
    for name in names:
        callee = program.callee(name)
        if not callee.typed:
            continue
        params, clauses, needs = callee.params, callee.clauses, callee.needs
        kinds = [set(facts.ALL_KINDS) if need is None else set(facts.kinds(program.types.fact(need)))
                 for need in needs]
        # A contract may also speak about the length of a string, which native code does not read.
        sized = {name for name, held in zip(params, kinds) if not held & (facts.INDEXABLE - {"tuple"})}
        never, result, longest = "tuple" not in facts.kinds(callee.result), (), ()
        if not never and clauses.guarantees is not None:
            longest = greatest(clauses.guarantees, contracts.RESULT, params, sized)
            result = longest if plain(callee.result) else ()
        lists, numbers, nested = {}, {}, {}
        for index, need in enumerate(needs if clauses.requires is not None else ()):
            integer = kinds[index] == {"int"}
            if integer or need is not None and "tuple" in kinds[index]:
                most = greatest(clauses.requires, params[index], params, sized, integer)
                if most:
                    (numbers if integer else lists if plain(program.types.fact(need)) else nested)[index] = most
        counts = frozenset(
            index for index, need in enumerate(needs) if kinds[index] == {"int"}
            and (low := facts.bounds(program.types.fact(need)).low) is not None and low >= 0)
        found[name] = Limits(never, result, lists, numbers, counts, frozenset(
            index for index, one in enumerate(kinds) if one == {"tuple"}), nested, longest)
    return found


def refused(state, name, args):
    """What the hosted machine answers if ``args`` break the contract of ``name``, or None.

    Whoever calls native code from outside asks this once, before the call. Calls between
    functions are proven.
    """
    where = name, _definition_of(state.values[name]).body
    failure = contracts.refused_argument(
        state, name, args, where,
        lambda constraint, value: _evaluate_admission_constraint(constraint, value, EvaluationContext(), state),
        True)
    if failure is None:
        return None
    return "runtime", "contract_rejected", tuple(sorted({**dict(failure.facts()), "failures": 1}.items())), *where


# -- the room that a function needs --------------------------------------------

def bare(node):
    """``node`` without the checks around it, which do not change a value."""
    while node.op in ("tuple", "int"):
        node = node.kids[0]
    return node


class Room:
    """Follows the code of one function and adds up the storage of one step."""

    shrinks = frozenset()  # arguments, as atoms, that no self call makes larger: see native_recursion

    def __init__(self, unit, known):
        self.unit, self.known, self.steps, self.seen_before = unit, known, [], {}
        self.find(unit.tree, {})
        last = range(len(unit.params))
        self.fixed = {i for i in last if all(self.same(kids[i], env, i) for kids, env, _ in self.steps)}
        built = {i: node for kids, env, node in self.steps for i in last
                 if self.seen(kids[i], env)[0].op in ("mk", "concat", "slice", "call", "if", "let")}
        kept = sorted(i for i in built if i in known.lists)
        if len(kept) > 1:
            raise Refused(unit.name, built[kept[1]].at, "a step passes on more than one list that it builds")
        self.kept = kept[0] if kept else None
        self.most = None
        if kept:
            self.most = self.first_of(known.lists[self.kept], self.entry)
            if self.most is None:
                raise Refused(unit.name, built[self.kept].at,
                              "the limit of the list that a step builds is not known before the function starts")
        self.first = number(0) if self.most is None else area(self.most)
        self.total = add(self.first, self.walk(unit.tree, {}, False)[1])
        self.small(self.total, unit.tree)

    def small(self, one, node):
        count, most = parts(one)
        if count > LARGEST or most >= 2**63:
            raise Refused(self.unit.name, node.at, "the formula for the room gets too large")
        return one

    @staticmethod
    def first_of(limits, known):
        """The first limit that ``known`` can express."""
        return next((found for one in limits if (found := known(one)) is not None), None)

    def entry(self, one, most=True, through=()):
        """A formula about the parameters of any step as one about the arguments of the first, or
        None. With ``most`` it may be too large: a number that changes may have a limit itself."""

        def leaf(part, most):
            kind, index = part
            if index in self.fixed or most and part in self.shrinks:
                return atom(*part)
            limits = {"param": self.known.numbers, "len": self.known.lists}.get(kind, {}).get(index, ())
            if not most or part in through:
                return None
            return self.first_of(limits, lambda limit: self.entry(limit, True, (*through, part)))

        return swap(one, leaf, most, self.floor(self.known))

    floors = False  # whether to take larger limits, where nothing else is known

    def floor(self, known):
        """Says whether an argument of the function with these limits is never below 0."""
        return lambda part: self.floors and (part[0] != "param" or part[1] in known.counts)

    def find(self, node, env):
        """Collect the self calls with the names that they can use."""
        if node.op == "let":
            self.find(node.kids[1], {**env, node.data: (node.kids[0], env)})
        elif node.op == "if":
            for kid in node.kids[1:]:
                self.find(kid, env)
        elif node.op == "call" and node.data == self.unit.name and len(node.kids) == len(self.unit.params):
            self.steps.append((node.kids, env, node))

    def seen(self, node, env):
        """What a name stands for."""
        node = bare(node)
        while node.op == "arg" and node.data in env:
            node, env = env[node.data]
            node = bare(node)
        return node, env

    def same(self, node, env, index):
        node, _ = self.seen(node, env)
        return node.op == "arg" and node.data == self.unit.params[index]

    def param(self, node):
        if node.op == "arg" and node.data in self.unit.params:
            return self.unit.params.index(node.data)
        return None

    # Values and lengths as formulas: exact ones, or with ``most`` also ones that may be too large.

    def measure(self, work, node, env, most):
        """``work`` once for each place, since a name can be used many times."""
        key = work, id(node), id(env), most
        if key not in self.seen_before:
            found = work(node, env, most)
            if found is not None:
                self.small(found, node)  # here, before formulas of formulas take too long
            self.seen_before[key] = found, env  # held, so that its id stays its own
        return self.seen_before[key][0]

    def value(self, node, env, most=False):
        return self.measure(self.value_of, *self.seen(node, env), most)

    def length(self, node, env, most=False):
        return self.measure(self.length_of, *self.seen(node, env), most)

    def value_of(self, node, env, most):
        if node.op == "lit":
            held = _decode(node.data)
            return number(held) if type(held) is int else None
        if node.op == "arg":
            index = self.param(node)
            return None if index is None else self.entry(atom("param", index), most)
        if node.op == "len":
            return self.length(node.kids[0], env, most)
        if node.op in ("add", "sub", "mul"):
            a = self.value(node.kids[0], env, most and node.op != "mul")
            b = self.value(node.kids[1], env, most and node.op == "add")
            return None if a is None or b is None else {"add": add, "sub": sub, "mul": mul}[node.op](a, b)
        return self.either(node, env, self.value) if most else None

    def length_of(self, node, env, most):
        if node.op == "lit":
            held = _decode(node.data)
            return number(len(held)) if type(held) is tuple else None
        if node.op == "mk":
            return number(len(node.kids))
        if node.op == "concat":
            a, b = (self.length(kid, env, most) for kid in node.kids)
            return None if a is None or b is None else add(a, b)
        if node.op == "slice":
            start, stop = self.value(node.kids[1], env), self.value(node.kids[2], env, most)
            if start is not None and stop is not None:
                return sub(stop, start)
            return (stop or self.length(node.kids[0], env, True)) if most else None
        if node.op == "arg":
            index = self.param(node)
            return None if index is None else self.entry(atom("len", index), most)
        if not most:
            return None
        if node.op == "call":
            callee = self.unit.units.get(node.data)
            return self.keeps(callee, node, env) if callee and callee.limited else None
        return self.either(node, env, self.length)

    def either(self, node, env, measure):
        if node.op == "let":
            return measure(node.kids[1], {**env, node.data: (node.kids[0], env)}, True)
        if node.op == "if":
            a, b = (measure(kid, env, True) for kid in node.kids[1:])
            return None if a is None or b is None else greater(a, b)
        return None

    def meet(self, one, call, env):
        """A formula about the parameters of ``call`` as one about ours that is not smaller, or None."""
        return swap(one, lambda part, most: self.measured(part[0], call.kids[part[1]], env, most), True,
                    self.floor(self.unit.units[call.data].proven))

    def measured(self, kind, node, env, most):
        return {"param": self.value, "len": self.length}[kind](node, env, most)

    def keeps(self, callee, call, env):
        """The greatest length of the list that ``call`` returns, or None."""
        return self.first_of(callee.proven.result or callee.proven.longest, lambda one: self.meet(one, call, env))

    def walk(self, node, env, joined):
        """The bytes that stay after ``node`` and the most that are in use until then.

        ``joined`` says that a new tuple is copied into a longer one and never stored.
        """
        stay = high = number(0)

        def then(more):
            nonlocal stay, high
            high, stay = greater(high, add(stay, more[1])), add(stay, more[0])

        if node.op == "let":
            then(self.walk(node.kids[0], env, False))
            then(self.walk(node.kids[1], {**env, node.data: (node.kids[0], env)}, False))
            return stay, high
        if node.op == "if":
            then(self.walk(node.kids[0], env, False))
            a, b = (self.walk(kid, env, False) for kid in node.kids[1:])
            then((greater(a[0], b[0]), greater(a[1], b[1])))
            return stay, high
        step = node.op == "call" and node.data in (self.unit.circle or (self.unit.name,))
        for index, kid in enumerate(node.kids):
            into = step and index == self.kept and self.extends(kid, env)
            then(self.walk(kid, env, into or node.op == "concat" or joined and node.op == "tuple"))
        if node.op == "call" and not step:
            callee = self.unit.units.get(node.data)
            if callee is None:
                return stay, high
            if not callee.limited:
                then((number(callee.peak), number(callee.peak)))
                return stay, high
            need, keeps = self.meet(callee.need, node, env), number(0)
            if callee.whole:
                keeps = need
            elif not callee.proven.atom:
                keeps = self.keeps(callee, node, env)
                keeps = keeps and area(keeps)
            if keeps is None or need is None:
                raise Refused(self.unit.name, node.at,
                              "the room for this call is not known before the function starts")
            then((self.small(keeps, node), self.small(need, node)))
        elif node.op in ("mk", "concat", "slice") and not joined:
            length = self.length(node, env, True)
            if length is None:
                raise Refused(self.unit.name, node.at, "no contract limits the length of this list")
            then((area(length), area(length)))
        return stay, high

    def extends(self, node, env):
        """Whether ``node`` only adds items at the end of the kept list."""
        node = bare(node)
        if node.op != "concat":
            return False
        while node.op == "concat":
            node = bare(node.kids[0])
        return self.same(node, env, self.kept)


# -- code ----------------------------------------------------------------------

def loose(v):
    """Whether ``v`` may be a tuple in storage that is used again."""
    return v.fresh and v.tag in (None, TUPLE)


class Limited(Body):
    """The storing run of a function whose room comes from its contract."""

    relies = True

    def __init__(self, module, unit, room, known):
        super().__init__(module, unit, False)
        self.plan, self.known, self.made = room, known, {}

    def scratch(self, node, size):
        """Temporary tuples are in the storage and not on a frame, so they have no fixed limit."""

    def amount(self, one):
        """The value of a formula at the entry. What does not fit 64 bits is unsupported."""
        if one in self.made:
            return self.made[one]
        total = str(one[0])
        for part, factor in one[1]:
            kind, *operands = part
            if kind == "param":  # what is no integer breaks the contract or is not used
                v = self.parameters[operands[0]]
                found = self.op(f"select i1 {self.op(f'icmp eq i64 {v.t}, {INT}')}, i64 {v.p}, i64 0")
            elif kind == "len":
                found = self.length(self.parameters[operands[0]])
            elif kind in MEASURES:  # the entrance puts them behind the arguments
                place = len(self.parameters) + len(MEASURES) * operands[0] + MEASURES.index(kind)
                found = self.load(self.at("%args", 16 * place + 8))
            else:
                a, b = map(self.amount, operands)
                found = self.checked("mul", a, b, "s") if kind == "mul" else self.op(
                    f"select i1 {self.op(f'icmp sgt i64 {a}, {b}')}, i64 {a}, i64 {b}")
            found = found if factor == 1 else self.checked("mul", found, str(factor), "s")
            total = found if total == "0" else self.checked("add", total, found, "s")
        self.made[one] = total
        return total

    def size(self):
        """The size routine: the formula."""
        self.parameters = [V(*self.load_cell(self.at("%args", 16 * i))) for i in range(len(self.unit.params))]
        self.allowed()
        self.store(self.amount(self.plan.total), "%bytes")
        self.store(0, "%count")
        self.ret(0)
        return "\n".join([f"define internal i32 @size{self.unit.number}"
                          "(ptr %args, ptr %bytes, ptr %count, ptr %shape, ptr %err) {", *(
            f"{label}:\n  " + "\n  ".join(lines) for label, lines in self.blocks), "}"])

    def allowed(self):
        """Refuse what no room is enough for. See native_recursion."""

    def begin(self, entry):
        if self.plan.kept is None:
            self.work = "%store"
            return self.work
        size = self.amount(self.plan.first)
        self.most = self.amount(greater(self.plan.most, number(0)))
        self.room("%store", size)
        self.work = self.at("%store", size)
        return self.work

    def join(self, label, count):
        lines = super().join(label, count)
        self.store(self.work, "%cursor", "ptr")  # the values of the last step are dead
        if self.plan.kept is not None:
            kept = self.parameters[self.plan.kept]
            self.parameters[self.plan.kept] = replace(kept, fresh=True, flat=True)
        return lines

    def cell(self, node, v):
        out = super().cell(node, v)
        if v.parts is not None and v.t == "1":
            out = replace(out, flat=all(part.flat or not part.fresh if part.span else part.parts is None and not loose(part)
                                        for part in v.parts))
        return out

    def op_call(self, node, kids, temp):
        callee = self.unit.units.get(node.data)
        if callee is not None and callee is not self.unit and callee.dynamic and not callee.limited:
            self.refuse(node, "calls a function whose result has a size that no contract limits")
        v = super().op_call(node, kids, temp)
        if v is None:
            return None
        proven = self.known.get(node.data)
        if proven is not None and (proven.atom or proven.result):
            v = replace(v, opaque=False, flat=True, fresh=v.fresh and not proven.atom)
        elif callee is not None and callee.whole:
            v = replace(v, opaque=False)
        return v

    # -- steps

    def step(self, node, env, guards, prefix=None):
        """The arguments of a self call. A list that only gets longer is not stored twice."""
        args = []
        for index, kid in enumerate(node.kids):
            args.append(self.value(kid, env, guards, index == self.plan.kept))
            if args[-1] is None:
                return
        if len(args) != len(self.unit.params):
            self.refuse(node, "call with the wrong number of arguments")
        for index, v in enumerate(args):
            if index != self.plan.kept and loose(v):
                self.refuse(node, "a step passes on a value it built, and no contract limits its length")
        if self.plan.kept is not None:
            args[self.plan.kept] = self.keep(node, args[self.plan.kept])
        self.arrive(args)
        self.jump("loop")

    def fits(self, count):
        self.unless(self.op(f"icmp ule i64 {count}, {self.most}"), lambda: self.ret(6))

    def copy(self, source, count):
        """Put the items at ``source`` into the kept list, which does not overlap them."""
        self.emit(f"call void @llvm.memcpy.p0.p0.i64(ptr {self.at('%store', 8)}, ptr {self.at(source, 8)}, "
                  f"i64 {self.op(f'mul i64 {count}, 16')}, i1 false)")

    def keep(self, node, v):
        """``v`` as the kept list of the next step."""
        old, store = self.parameters[self.plan.kept], self.op("ptrtoint ptr %store to i64")
        first = v.parts[0] if v.parts and v.t == "1" else None
        if first is not None and first.span and first.p == old.p:
            rest = [part if part.span else self.cell(node, part) for part in v.parts[1:]]
            self.settled(node, rest)
            count = self.total([first, *rest])
            self.fits(count)
            move, ready = self.new_label(), self.new_label()
            self.cond(self.op(f"icmp eq i64 {old.p}, {store}"), ready, move)
            self.open(move)
            self.copy(self.op(f"inttoptr i64 {old.p} to ptr"), first.t)
            self.jump(ready)
            self.open(ready)
            end = self.op(f"add i64 {self.op(f'mul i64 {first.t}, 16')}, 8")
            self.write(rest, self.at("%store", end))
            self.store(count, "%store")
            return V(str(TUPLE), store, TUPLE)
        v = self.cell(node, v)
        if not loose(v) or v.p == old.p:
            return v
        self.settled(node, [replace(v, span=True)])
        # It may also be the kept list itself, or belong to an argument. Then it stays there.
        move, ready = self.new_label(), self.new_label()
        before = self.label
        self.cond(self.within(v, self.work), move, ready)
        self.open(move)
        count = self.count(v.p)
        self.fits(count)
        self.copy(self.op(f"inttoptr i64 {v.p} to ptr"), count)
        self.store(count, "%store")
        after = self.label
        self.jump(ready)
        self.open(ready)
        return V(v.t, self.op(f"phi i64 [ {v.p}, %{before} ], [ {store}, %{after} ]"), v.tag)

    def settled(self, node, values):
        """Refuse a list whose items do not outlive the step that built them."""
        if any(v.fresh and not v.flat if v.span else loose(v) for v in values):
            self.refuse(node, "a list that is passed on holds a tuple that was built")

    def within(self, v, start):
        """Whether ``v`` is a tuple in the storage from ``start`` on."""
        low = self.op(f"icmp uge i64 {v.p}, {self.op(f'ptrtoint ptr {start} to i64')}")
        inside = self.op(f"and i1 {low}, {self.op(f'icmp ult i64 {v.p}, %end')}")
        return self.op(f"and i1 {self.op(f'icmp eq i64 {v.t}, {TUPLE}')}, {inside}")

    def finish(self, node, v):
        v = self.cell(node, v)
        self.store(0, "%taken")
        if loose(v):
            self.settled(node, [replace(v, span=True)])
            move, ready = self.new_label(), self.new_label()
            before = self.label
            self.cond(self.within(v, "%store"), move, ready)
            self.open(move)
            size = self.area(self.count(v.p))
            self.module.moves = True
            self.emit(f"call void @llvm.memmove.p0.p0.i64(ptr %store, ptr "
                      f"{self.op(f'inttoptr i64 {v.p} to ptr')}, i64 {size}, i1 false)")
            self.store(size, "%taken")
            store, after = self.op("ptrtoint ptr %store to i64"), self.label
            self.jump(ready)
            self.open(ready)
            v = replace(v, p=self.op(f"phi i64 [ {v.p}, %{before} ], [ {store}, %{after} ]"))
        self.store_cell(v, "%root")
        self.ret(0)


class Translation:
    """The functions that native_programs refuses, and limited twins of some that it takes.

    A loop that only appends has an exact size, which takes a run of its steps to find. Limited code
    cannot wait for that, so it calls a second version of such a loop that relies on the contract.
    """

    room, limited = Room, Limited

    def __init__(self, functions, known):
        self.functions, self.known, self.twins = functions, known, {}

    def usable(self, name):
        proven = self.known.get(name)
        return proven is not None and (proven.atom or proven.result != ())

    def routines(self, module, unit, error):
        """The size and the run routine of a function that was refused with ``error``, or of a second
        version of one that was not refused."""
        if not self.usable(unit.name):
            if error is None:
                raise Refused(unit.name, unit.tree.at, "no contract limits the result")
            raise Refused(error.function, error.node, f"{error}, and no contract limits the result")
        if unit.prefix:
            raise Refused(unit.name, unit.tree.at, "recursion that is not a tail call")
        code = self.prepare(module, unit)
        room = self.room(unit, unit.proven)
        unit.need = room.total
        body = self.limited(module, unit, room, self.known)
        run = body.build()
        return [*code, *self.size(module, unit, room, body), run]

    def prepare(self, module, unit):
        """Let ``unit`` rely on its contract, and give it the versions of its callees that do."""
        code, units = [], dict(unit.units)
        for call in unit.calls:
            callee = units.get(call.data)
            if (callee is not None and call.data not in (unit.name, *unit.circle) and callee.dynamic
                    and not callee.limited and self.usable(call.data)):
                units[call.data] = self.twin(module, callee, code)
        unit.units, unit.proven = units, self.known[unit.name]
        unit.acc, unit.dynamic, unit.limited = None, True, True
        unit.sensitive = frozenset(range(len(unit.params)))
        return code

    def size(self, module, unit, room, body):
        sizer = type(body)(module, unit, room, self.known)
        size = sizer.size()
        unit.size_need, unit.run_need = sizer.need(), body.need()
        if strict.OVERHEAD + max(unit.size_need, unit.run_need) > strict.STACK - strict.RESERVE:
            raise Refused(unit.name, unit.root, "the native stack bound would be exceeded")
        return [size]

    def twin(self, module, unit, code):
        if unit.name not in self.twins:
            params, body, chunks = self.functions[unit.name]
            twin = strict.Unit(unit.units, f"{unit.number}_limited", unit.name, params, body, chunks, True)
            twin.depth, twin.waits, twin.circle = unit.depth, unit.waits, unit.circle
            code += self.routines(module, twin, None)
            self.twins[unit.name] = twin
        return self.twins[unit.name]


def translate(functions, known):
    """``known`` holds the ``limits`` of these functions, under the same names."""
    return strict.image(functions, endless=True, second=Translation(functions, known).routines)
