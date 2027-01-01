"""GH-359: recursion that is not a tail call, with a proven limit of its depth.

The modules before this one refuse a function that waits for its own result, as
``n * factorial(n - 1)`` does. Here the limit of the depth comes from an argument that gets
smaller in each waiting call: a number that is never below 0, or the length of a list.

A waiting call keeps what it still needs in a frame in the storage of the caller, never on the
stack of the machine. So the run routine is one loop. It enters a call, or it returns to the
last frame. The room is the limit of the depth times the room of one call. See
docs/experimental/GH-359.md.
"""
from dataclasses import replace

from experiments import native_contracts as contracts_
from experiments import native_functions as strict
from experiments.native_contracts import Limited, Room, Translation, add, atom, bare, greater, limits, mul, number, refused
from experiments.native_functions import BOOL, DEEPEST, INT, TUPLE, Body, Refused, V
from shear.lang import _decode

__all__ = ["Refused", "limits", "refused", "translate"]

HEAD = 24  # bytes of a frame before its cells: where to go on, the frame before, the start of the level
PLACES = 200  # places in the code of one function where a call can wait


def waiting(unit):
    """The self calls outside tail position."""
    found = []

    def visit(node, tail):
        if node.op == "call" and node.data == unit.name and not tail:
            found.append(node)
        for index, kid in enumerate(node.kids):
            visit(kid, tail and (node.op == "let" and index == 1 or node.op == "if" and index > 0))

    visit(unit.tree, True)
    return found


class Loop(Room):
    """Also knows the arguments that no step makes larger. They are their own limit."""

    @property
    def shrinks(self):
        if self.smaller is None:
            self.smaller = frozenset(
                (kind, i) for i in range(len(self.unit.params)) for kind in ("param", "len")
                if all(self.less(kind, kids[i], env, i) or self.same(kids[i], env, i) for kids, env, _ in self.steps))
        return self.smaller

    smaller = None

    def less(self, kind, node, env, index):
        """Whether ``node`` is less than this argument (``n - 1``), or a part without its start (``t[1:]``)."""
        node, env = self.seen(node, env)
        if node.op != ("sub" if kind == "param" else "slice") or not self.same(node.kids[0], env, index):
            return False
        step, _ = self.seen(node.kids[1], env)
        held = _decode(step.data) if step.op == "lit" else None
        return type(held) is int and held > 0  # a part cannot end after the list


class Depth(Loop):
    """The limit of the depth, and the room of one call."""

    def __init__(self, unit, known):
        self.unit, self.known, self.steps, self.seen_before = unit, known, [], {}
        self.kept, self.most, self.first = None, None, number(0)
        self.find(unit.tree, {})
        self.fixed = {i for i in range(len(unit.params))
                      if all(self.same(kids[i], env, i) for kids, env, _ in self.steps)}
        calls = set(map(id, waiting(unit)))
        # The contract says that a number in ``counts`` is never below 0, and so says each call.
        self.depth = next((one for one in sorted(self.shrinks) if (one[0] == "len" or one[1] in known.counts) and all(
            self.less(one[0], kids[one[1]], env, one[1]) for kids, env, node in self.steps if id(node) in calls)), None)
        if self.depth is None:
            raise Refused(unit.name, waiting(unit)[0].at,
                          "the depth of this recursion has no proven limit: pass on an int in 0.. that gets "
                          "smaller, or a shorter part of a list")
        self.stays, self.high = self.walk(unit.tree, {}, False)
        self.levels = add(atom(*self.depth), self.below())

    def find(self, node, env):
        """Collect all self calls with the names that they can use."""
        if node.op == "let":
            self.find(node.kids[0], env)
            self.find(node.kids[1], {**env, node.data: (node.kids[0], env)})
            return
        if node.op == "call" and node.data == self.unit.name:
            if len(node.kids) != len(self.unit.params):
                raise Refused(self.unit.name, node.at, "call with the wrong number of arguments")
            self.steps.append((node.kids, env, node))
        for kid in node.kids:
            self.find(kid, env)

    def below(self):
        """How many calls of other functions of this kind can wait above this one."""
        found, known = number(0), {}

        def reaches(unit):
            """Whether a call of this ordinary function can end in a recursion that waits."""
            if id(unit) not in known:
                left, seen = [unit], {id(unit)}
                known[id(unit)] = False
                while left and not known[id(unit)]:
                    for call in left.pop().calls:
                        callee = unit.units.get(call.data)
                        if callee is not None and id(callee) not in seen:
                            seen.add(id(callee))
                            left.append(callee)
                            known[id(unit)] |= hasattr(callee, "levels") or callee.prefix
            return known[id(unit)]

        def visit(node, env):
            nonlocal found
            if node.op == "let":
                visit(node.kids[0], env)
                visit(node.kids[1], {**env, node.data: (node.kids[0], env)})
                return
            for kid in node.kids:
                visit(kid, env)
            callee = self.unit.units.get(node.data) if node.op == "call" else None
            if callee is None or callee is self.unit:
                return
            levels = self.meet(callee.levels, node, env) if hasattr(callee, "levels") else number(0)
            if levels is None or callee.prefix or not hasattr(callee, "levels") and reaches(callee):
                raise Refused(self.unit.name, node.at, "the depth below this call is not known before the start")
            found = greater(found, levels)

        visit(self.unit.tree, {})
        return found

    def walk(self, node, env, joined):
        return super().walk(node, env, False)  # a value that waits is always written

    def finish(self, frame):
        """The room, with frames of at most ``frame`` bytes."""
        depth = greater(atom(*self.depth), number(0))  # also if the contract is broken
        self.total = self.small(add(mul(add(number(frame), self.stays), depth), self.high),
                                self.unit.tree)


class Deep(Limited):
    """The run routine. ``after`` says what a value is for: a linked list of steps, or None for
    the result of this call. Each step is the code that waits for the value."""

    def __init__(self, module, unit, room, known):
        super().__init__(module, unit, room, known)
        self.allocas += ["%waiting = alloca ptr, align 8", "%level = alloca ptr, align 8",
                         "%result = alloca [2 x i64], align 8"]
        self.places, self.frames, self.selves = [], 0, {}

    def allowed(self):
        fits = self.op(f"icmp sle i64 {self.amount(self.plan.levels)}, {DEEPEST}")
        self.unless(fits, lambda: self.ret(2))  # the hosted machine has such a limit too

    def begin(self, entry):
        self.allowed()
        self.store("null", "%waiting", "ptr")
        self.store("%store", "%level", "ptr")
        return "%store"

    def join(self, label, count):
        return Body.join(self, label, count)

    def body(self):
        self.go(self.unit.tree, dict(zip(self.unit.params, self.parameters)), None)
        self.returns()

    def waits(self, node):
        if id(node) not in self.selves:
            self.selves[id(node)] = node.op == "call" and node.data == self.unit.name or any(
                [self.waits(kid) for kid in node.kids])
        return self.selves[id(node)]

    # -- evaluation

    def go(self, node, env, after):
        """Evaluate ``node`` and go on with ``after``."""
        if not self.waits(node):
            v = self.value(node, env, frozenset())
            if v is not None:
                self.feed(node, v, after)
        elif node.op in ("let", "if"):
            if node.op == "let" and node.data in env:
                self.refuse(node, "let name is already in scope")
            self.go(node.kids[0], env, ((node, env, ()), after))
        else:
            self.operands(node, env, (), after)

    def operands(self, node, env, done, after):
        if len(done) < len(node.kids):
            self.go(node.kids[len(done)], env, ((node, env, done), after))
        elif node.op != "call" or node.data != self.unit.name:
            self.guards = frozenset()
            v = getattr(self, f"op_{node.op}")(node, list(done), False)
            self.limit(node)
            if v is not None:
                self.feed(node, v, after)
        elif after is None:
            if any(map(contracts_.loose, done)):
                self.refuse(node, "a step passes on a value it built, and no contract limits its length")
            self.store(self.load("%level", "ptr"), "%cursor", "ptr")
            self.arrive([self.cell(node, v) for v in done])
            self.jump("loop")
        else:
            self.wait(node, done, after)

    def feed(self, at, v, after):
        """Go on with ``v``."""
        if after is None:
            self.store_cell(self.cell(at, v), "%result")
            self.jump("back")
            return
        (node, env, done), after = after
        if node.op == "let":
            self.go(node.kids[1], {**env, node.data: v}, after)
        elif node.op == "if":
            self.readable(node, v)
            v = self.require(node, self.cell(node, v), BOOL, "bool", "if")
            self.split(self.op(f"icmp ne i64 {v.p}, 0"), lambda: self.go(node.kids[1], env, after),
                       lambda: self.go(node.kids[2], env, after))
        else:
            self.operands(node, env, (*done, v), after)

    # -- calls that wait

    def map(self, after, change):
        """``after`` with ``change(value)`` for each value that it can still use."""
        if after is None:
            return None
        (node, env, done), rest = after
        kids = node.kids[1:] if node.op in ("let", "if") else node.kids[len(done) + 1:]
        names = {one.data for kid in kids for one in strict.walk(kid) if one.op == "arg"}
        # The names stay in scope, so that the same mistakes are found.
        env = {name: change(v) if name in names else V() for name, v in env.items()}
        return (node, env, tuple(map(change, done))), self.map(rest, change)

    def wait(self, node, args, after):
        """Keep ``after`` in a frame and enter the call."""
        if len(self.places) == PLACES:
            self.refuse(node, "too many places where a call can wait")
        args = [self.cell(node, v) for v in args]
        slots = {}

        def keep(v):
            v = replace(self.read(node, v), src=None)
            if v.t.startswith("%") or v.p.startswith("%"):
                slots.setdefault((v.t, v.p), len(slots))
            return v

        after = self.map(after, keep)
        size = HEAD + 16 * len(slots)
        self.frames = max(self.frames, size)
        frame = self.load("%cursor", "ptr")
        self.room(frame, size)
        self.store(len(self.places), frame)
        self.store(self.load("%waiting", "ptr"), self.at(frame, 8), "ptr")
        self.store(self.load("%level", "ptr"), self.at(frame, 16), "ptr")
        for (t, p), slot in slots.items():
            self.store_cell(V(t, p), self.at(frame, HEAD + 16 * slot))
        self.store(frame, "%waiting", "ptr")
        end = self.at(frame, size)
        self.store(end, "%cursor", "ptr")
        self.store(end, "%level", "ptr")
        self.places.append((node, after, slots))
        self.arrive(args)
        self.jump("loop")

    def done(self):
        self.store(0, "%taken")
        self.store_cell(V(*self.load_cell("%result")), "%root")
        self.ret(0)

    def returns(self):
        """Give a result to the last frame, or to the caller if none waits."""
        self.open("back")
        if not self.places:  # an untranslated call ends each way to a waiting one
            self.done()
            return
        frame = self.load("%waiting", "ptr")
        self.cond(self.op(f"icmp eq ptr {frame}, null"), "done", "resume")
        self.open("done")
        self.done()
        self.open("resume")
        self.store(self.load(self.at(frame, 8), "ptr"), "%waiting", "ptr")
        self.store(self.load(self.at(frame, 16), "ptr"), "%level", "ptr")
        self.store(frame, "%cursor", "ptr")
        switch, place = self.lines, self.load(frame)
        before, most, number_ = self.slots, self.slots, 0
        while number_ < len(self.places):  # the code after a call can wait again
            node, after, slots = self.places[number_]
            self.open(f"place{number_}")
            self.slots = before
            cells = {key: self.load_cell(self.at(frame, HEAD + 16 * slot)) for key, slot in slots.items()}

            def again(v):
                t, p = cells.get((v.t, v.p), (v.t, v.p))
                return replace(v, t=t, p=p)

            self.feed(node, V(*self.load_cell("%result")), self.map(after, again))
            most, number_ = max(most, self.slots), number_ + 1
        self.slots = most
        targets = " ".join(f"i64 {at}, label %place{at}" for at in range(1, number_))
        switch.append(f"switch i64 {place}, label %place0 [ {targets} ]")


class Recursion(Translation):
    """The functions that native_contracts takes, and recursion with a limit."""

    room = Loop

    def routines(self, module, unit, error):
        if not waiting(unit):
            return super().routines(module, unit, error)
        if not self.usable(unit.name) or not self.known[unit.name].atom:
            raise Refused(unit.name, waiting(unit)[0].at,
                          "recursion that is not a tail call, and its result can be a list")
        code = self.prepare(module, unit)
        try:
            room = Depth(unit, unit.proven)
            unit.levels = room.levels
            body = Deep(module, unit, room, self.known)
            run = body.build()
        except RecursionError:  # some Python calls for each step that waits for a value
            raise Refused(unit.name, waiting(unit)[0].at, "too much is left to do after a waiting call") from None
        room.finish(body.frames)
        unit.need = room.total
        return [*code, *self.size(module, unit, room, body), run]


def translate(functions, known):
    """``known`` holds the ``limits`` of these functions, under the same names."""
    return strict.image(functions, endless=True, second=Recursion(functions, known).routines)
