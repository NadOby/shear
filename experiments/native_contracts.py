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
from dataclasses import dataclass, replace

from experiments import native_functions as strict
from experiments.native_functions import INT, TUPLE, Body, Refused, V
from shear import contracts, facts
from shear.constraints import EvaluationContext
from shear.lang import _decode, _definition_of
from shear.runtime import _evaluate_admission_constraint

__all__ = ["Limits", "Refused", "limits", "refused", "translate"]


# -- formulas ------------------------------------------------------------------
# ("n", 3), ("param", i) is an integer argument, ("len", i) the length of a list
# argument, and add, sub, mul and max join two of them.

def number(value):
    return "n", value


def join(kind, a, b):
    if a[0] == b[0] == "n":
        x, y = a[1], b[1]
        return number({"add": x + y, "sub": x - y, "mul": x * y, "max": max(x, y)}[kind])
    if kind == "max" and a == b or kind in ("add", "sub") and b == number(0):
        return a
    if kind == "add" and a == number(0):
        return b
    if kind == "sub" and b[0] == "n":
        return join("add", a, number(-b[1]))
    if kind == "add" and b[0] == "n" and a[0] == "add" and a[2][0] == "n":
        return join("add", a[1], number(a[2][1] + b[1]))
    return kind, a, b


def area(length):
    """The bytes of a tuple with at most ``length`` items."""
    return join("add", join("mul", number(16), join("max", number(0), length)), number(8))


def grows(formula, at):
    """Whether a larger operand ``at`` never makes the whole smaller."""
    kind, *parts = formula
    return {"add": True, "max": True, "sub": at == 0}.get(
        kind, parts[1 - at][0] == "n" and parts[1 - at][1] >= 0)


# -- limits from contracts -----------------------------------------------------

@dataclass(frozen=True)
class Limits:
    """What is proven about one function."""

    result: tuple | None  # the greatest length of a result, 0 if it is no tuple, or None
    lists: dict  # index of a parameter -> the greatest length of that list
    numbers: dict  # index of a parameter -> the greatest value of that integer


def formula(code, params):
    """Input-form code as a formula, or None."""
    kind, *parts = code
    if kind == "lit":
        return number(parts[0]) if type(parts[0]) is int else None
    if kind == "arg":
        return ("param", params.index(parts[0])) if parts[0] in params else None
    if kind == "len" and parts[0][0] == "arg" and parts[0][1] in params:
        return "len", params.index(parts[0][1])
    if kind in ("add", "sub", "mul"):
        a, b = (formula(part, params) for part in parts)
        return None if a is None or b is None else join(kind, a, b)
    return None


def greatest(condition, name, params, integer=False):
    """What the length of the list ``name``, or the integer itself, cannot exceed if
    ``condition`` holds, or None."""
    sought = ("arg", name) if integer else ("len", ("arg", name))

    def under(code, holds):
        kind, *parts = code
        if kind == "lit":
            return IMPOSSIBLE if (parts[0] is True) != holds else None
        if kind == "if":
            cond, then, other = parts
            yes, no = both(under(cond, True), under(then, holds)), both(under(cond, False), under(other, holds))
            if yes is IMPOSSIBLE or no is IMPOSSIBLE:
                return no if yes is IMPOSSIBLE else yes
            return None if yes is None or no is None else join("max", yes, no)
        if kind == "lt" and holds and parts[0] == sought:
            found = formula(parts[1], params)
            return found and join("sub", found, number(1))
        if kind == "lt" and not holds and parts[1] == sought:
            return formula(parts[0], params)
        if kind == "eq" and not integer and any(
                one == ("item", ("inspect", ("arg", name)), ("lit", 0)) and other[0] == "lit"
                and (other[1] == "tuple") != holds for one, other in (parts, parts[::-1])):
            return IMPOSSIBLE
        if kind == "eq" and holds:
            for one, other in (parts, parts[::-1]):
                if one == sought:
                    return formula(other, params)
                if not integer and one == ("arg", name) and other[0] == "lit" and type(other[1]) is not tuple:
                    return IMPOSSIBLE  # it is not a list at all
        return None

    def both(a, b):
        if IMPOSSIBLE in (a, b):
            return IMPOSSIBLE
        return b if a is None else a

    found = under(condition, True)
    return None if found is IMPOSSIBLE else found


IMPOSSIBLE = ("impossible",)


def plain(fact):
    """Whether no item of a list with this type is itself a tuple."""
    return "tuple" not in facts.kinds(facts.every_part(
        tuple(one for one in facts.opened(fact) if one.kind == "tuple")))


def limits(state, names):
    """The proven limits of ``names``, which are entities of the loaded program ``state``."""
    failures = contracts.check_state(state)
    if failures:
        raise ValueError(f"not proven: {failures[0]}")
    program, found = contracts.program_of(state), {}
    for name in names:
        if name in program.lenient:
            raise ValueError(f"{name.value} allows calls that are not proven")
        callee = program.callee(name)
        if not callee.typed:
            continue
        params, clauses, result = callee.params, callee.clauses, None
        if "tuple" not in facts.kinds(callee.result):
            result = number(0)
        elif clauses.guarantees is not None and plain(callee.result):
            result = greatest(clauses.guarantees, contracts.RESULT, params)
        lists, numbers = {}, {}
        if clauses.requires is not None:
            for index, need in enumerate(callee.needs):
                kinds = () if need is None else facts.kinds(program.types.fact(need))
                integer = kinds == ("int",)
                if integer or "tuple" in kinds and plain(program.types.fact(need)):
                    most = greatest(clauses.requires, params[index], params, integer)
                    if most is not None:
                        (numbers if integer else lists)[index] = most
        found[name] = Limits(result, lists, numbers)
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

    def __init__(self, unit, known):
        self.unit, self.known, self.steps = unit, known, []
        self.find(unit.tree, {})
        last = range(len(unit.params))
        self.fixed = {i for i in last if all(self.same(kids[i], env, i) for kids, env, _ in self.steps)}
        built = {i: node for kids, env, node in self.steps for i in last
                 if self.seen(kids[i], env)[0].op in ("mk", "concat", "call", "if", "let")}
        kept = sorted(i for i in built if i in known.lists)
        if len(kept) > 1:
            raise Refused(unit.name, built[kept[1]].at, "a step passes on more than one list that it builds")
        self.kept = kept[0] if kept else None
        self.most = None
        if kept:
            self.most = self.entry(known.lists[self.kept])
            if self.most is None:
                raise Refused(unit.name, built[self.kept].at,
                              "the limit of the list that a step builds is not known before the function starts")
        self.first = number(0) if self.most is None else area(self.most)
        self.total = join("add", self.first, self.walk(unit.tree, {}, False)[1])

    def entry(self, one, most=True, through=()):
        """A formula about the parameters of any step as one about the arguments of the first, or
        None. With ``most`` it may be too large: a number that changes may have a limit itself."""
        kind, *parts = one
        if kind == "n":
            return one
        if kind in ("param", "len"):
            index = parts[0]
            if index in self.fixed:
                return one
            limit = (self.known.numbers if kind == "param" else self.known.lists).get(index)
            if not most or limit is None or one in through:
                return None
            return self.entry(limit, True, (*through, one))
        a = self.entry(parts[0], most and grows(one, 0), through)
        b = self.entry(parts[1], most and grows(one, 1), through)
        return None if a is None or b is None else join(kind, a, b)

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

    def value(self, node, env, most=False):
        node, env = self.seen(node, env)
        if node.op == "lit":
            held = _decode(node.data)
            return number(held) if type(held) is int else None
        if node.op == "arg":
            index = self.param(node)
            return None if index is None else self.entry(("param", index), most)
        if node.op == "len":
            return self.length(node.kids[0], env, most)
        if node.op in ("add", "sub", "mul"):
            a, b = (self.value(kid, env, most and node.op != "mul" and (node.op, at) != ("sub", 1))
                    for at, kid in enumerate(node.kids))
            return None if a is None or b is None else join(node.op, a, b)
        return self.either(node, env, self.value) if most else None

    def length(self, node, env, most=False):
        node, env = self.seen(node, env)
        if node.op == "lit":
            held = _decode(node.data)
            return number(len(held)) if type(held) is tuple else None
        if node.op == "mk":
            return number(len(node.kids))
        if node.op == "concat":
            a, b = (self.length(kid, env, most) for kid in node.kids)
            return None if a is None or b is None else join("add", a, b)
        if node.op == "arg":
            index = self.param(node)
            return None if index is None else self.entry(("len", index), most)
        if not most:
            return None
        if node.op == "call":
            callee = self.unit.units.get(node.data)
            return callee.keeps and self.meet(callee.keeps, node, env) if callee and callee.limited else None
        return self.either(node, env, self.length)

    def either(self, node, env, measure):
        if node.op == "let":
            return measure(node.kids[1], {**env, node.data: (node.kids[0], env)}, True)
        if node.op == "if":
            a, b = (measure(kid, env, True) for kid in node.kids[1:])
            return None if a is None or b is None else join("max", a, b)
        return None

    def meet(self, one, call, env, most=True):
        """A formula about the parameters of ``call`` as one about ours, or None."""
        kind, *parts = one
        if kind == "n":
            return one
        if kind in ("param", "len"):
            return (self.value if kind == "param" else self.length)(call.kids[parts[0]], env, most)
        a = self.meet(parts[0], call, env, most and grows(one, 0))
        b = self.meet(parts[1], call, env, most and grows(one, 1))
        return None if a is None or b is None else join(kind, a, b)

    def walk(self, node, env, joined):
        """The bytes that stay after ``node`` and the most that are in use until then.

        ``joined`` says that a new tuple is copied into a longer one and never stored.
        """
        stay = high = number(0)

        def then(more):
            nonlocal stay, high
            high, stay = join("max", high, join("add", stay, more[1])), join("add", stay, more[0])

        if node.op == "let":
            then(self.walk(node.kids[0], env, False))
            then(self.walk(node.kids[1], {**env, node.data: (node.kids[0], env)}, False))
            return stay, high
        if node.op == "if":
            then(self.walk(node.kids[0], env, False))
            a, b = (self.walk(kid, env, False) for kid in node.kids[1:])
            then((join("max", a[0], b[0]), join("max", a[1], b[1])))
            return stay, high
        step = node.op == "call" and node.data == self.unit.name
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
            keeps = number(0) if callee.keeps == number(0) else area(callee.keeps)
            keeps, need = (self.meet(one, node, env) for one in (keeps, callee.need))
            if keeps is None or need is None:
                raise Refused(self.unit.name, node.at,
                              "the room for this call is not known before the function starts")
            then((keeps, need))
        elif node.op in ("mk", "concat") and not joined:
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
        self.plan, self.known = room, known

    def scratch(self, node, size):
        """Temporary tuples are in the storage and not on a frame, so they have no fixed limit."""

    def amount(self, one, made):
        """The value of a formula at the entry. What does not fit 64 bits is unsupported."""
        if one not in made:
            kind, *parts = one
            if kind == "n":
                made[one] = str(parts[0])
            elif kind == "param":  # what is no integer breaks the contract or is not used
                v = self.parameters[parts[0]]
                made[one] = self.op(f"select i1 {self.op(f'icmp eq i64 {v.t}, {INT}')}, i64 {v.p}, i64 0")
            elif kind == "len":
                made[one] = self.length(self.parameters[parts[0]])
            else:
                a, b = (self.amount(part, made) for part in parts)
                made[one] = self.checked(kind, a, b, "s") if kind != "max" else self.op(
                    f"select i1 {self.op(f'icmp sgt i64 {a}, {b}')}, i64 {a}, i64 {b}")
        return made[one]

    def size(self):
        """The size routine: the formula."""
        self.parameters = [V(*self.load_cell(self.at("%args", 16 * i))) for i in range(len(self.unit.params))]
        self.store(self.amount(self.plan.total, {}), "%bytes")
        self.store(0, "%count")
        self.ret(0)
        return "\n".join([f"define internal i32 @size{self.unit.number}"
                          "(ptr %args, ptr %bytes, ptr %count, ptr %shape, ptr %err) {", *(
            f"{label}:\n  " + "\n  ".join(lines) for label, lines in self.blocks), "}"])

    def begin(self, entry):
        if self.plan.kept is None:
            self.work = "%store"
            return self.work
        made = {}
        size = self.amount(self.plan.first, made)
        self.most = self.amount(join("max", number(0), self.plan.most), made)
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
        if proven is not None and proven.result is not None:
            v = replace(v, opaque=False, flat=True, fresh=v.fresh and proven.result != number(0))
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


def routines(module, unit, known, error):
    """The routines of a function that native_programs refuses with ``error``."""
    proven = known.get(unit.name)
    if proven is None or proven.result is None:
        raise Refused(error.function, error.node, f"{error}, and no contract limits the result")
    if unit.prefix:
        raise Refused(unit.name, unit.tree.at, "recursion that is not a tail call")
    unit.acc, unit.dynamic, unit.limited = None, True, True
    unit.sensitive = frozenset(range(len(unit.params)))
    room = Room(unit, proven)
    unit.need, unit.keeps = room.total, proven.result
    body = Limited(module, unit, room, known)
    run = body.build()
    sizer = Limited(module, unit, room, known)
    size = sizer.size()
    unit.size_need, unit.run_need = sizer.need(), body.need()
    if strict.OVERHEAD + max(unit.size_need, unit.run_need) > strict.STACK - strict.RESERVE:
        raise Refused(unit.name, unit.root, "the native stack bound would be exceeded")
    return [size, run]


def translate(functions, known):
    """``known`` holds the ``limits`` of these functions, under the same names."""
    return strict.image(functions, endless=True,
                        second=lambda module, unit, error: routines(module, unit, known, error))
