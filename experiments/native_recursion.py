"""GH-359: functions that wait for their own result or call each other, with a proven depth.

The modules before this one refuse a function that waits for its own result, as
``n * factorial(n - 1)`` does, and functions that call each other. Here the limit of the depth
comes from an argument that gets smaller: a number that is never below 0, the length of a list,
or a measure of nested data, which ``entrance`` counts for the arguments of a call from outside.

A waiting call keeps what it still needs in a frame in the storage of the caller, never on the
stack of the machine. So the run routine is one loop, also for a circle of functions. It enters a
call, or it returns to the last frame. The room is the limit of the depth times the room of one
call. If the result is built from lists, nothing is used again before the end, and the room is the
number of calls times the room of one. See docs/experimental/GH-359.md.
"""
from dataclasses import dataclass, replace

from experiments import native_contracts as contracts_
from experiments import native_functions as strict
from experiments.native_contracts import (
    MEASURES, Limited, Limits, Room, Translation, add, atom, bare, greater, limits, mul, number, refused, scaled, sub, swap)
from experiments.native_functions import BOOL, DEEPEST, INT, TUPLE, Body, Refused, V
from shear.lang import _decode

__all__ = ["Refused", "entrance", "limits", "refused", "translate"]

HEAD = 24  # bytes of a frame before its cells: where to go on, the frame before, the start of the level
PLACES = 200  # places in the code of one function where a call can wait
DEPTHS = ("height", "path")  # the measures that limit how deep a walk can get
LARGEST = 2**62  # what the entrance passes on for a count that is larger
TRIES = 1000  # choices of an argument that limits a circle. They take seconds, and real programs need few
SAME, LESS, INSIDE = 0, 1, 2  # not larger, smaller, and a part of an item


def waiting(unit, names):
    """The calls of these functions outside tail position."""
    found = []

    def visit(node, tail):
        if node.op == "call" and node.data in names and not tail:
            found.append(node)
        for index, kid in enumerate(node.kids):
            visit(kid, tail and (node.op == "let" and index == 1 or node.op == "if" and index > 0))

    visit(unit.tree, True)
    return found


# -- measures of nested data -----------------------------------------------------

def measures(value):
    """The height of ``value``, its longest path, and how many tuples and cells it has. All are 0 if
    it is no tuple.

    The height is 1 more than that of the highest item. The path adds the length of each tuple
    on the way down, and 1 for the tuple. A tuple has 1 cell, and 1 more for each item. A part that
    is used twice counts twice, because a walk visits it twice.
    """
    found, left = {}, [value]
    while left:
        one = left[-1]
        new = [item for item in one if type(item) is tuple and id(item) not in found] if type(one) is tuple else []
        if new:
            left += new
            continue
        left.pop()
        if type(one) is tuple and id(one) not in found:
            below = [found[id(item)] for item in one if type(item) is tuple] or [(0,) * len(MEASURES)]
            heights, paths, nodes, cells = zip(*below)
            found[id(one)] = (1 + max(heights), 1 + len(one) + max(paths),
                              min(1 + sum(nodes), LARGEST), min(1 + len(one) + sum(cells), LARGEST))
    return found.get(id(value), (0,) * len(MEASURES))


def entrance(args):
    """The arguments of a call from outside, with the measures of each behind them."""
    return (*args, *(one for value in args for one in measures(value)))


def has_measure(one):
    """Whether a formula needs what only the entrance counts."""
    return any(part[0] in MEASURES or part[0] in ("mul", "max") and any(map(has_measure, part[1:]))
               for part, _ in one[1])


# -- the room ----------------------------------------------------------------------

def worst(a, b):
    return None if a is None or b is None else min(a, b)


def literal(node):
    """The integer that ``node`` is, or None."""
    held = _decode(node.data) if node.op == "lit" else None
    return held if type(held) is int else None


def holds(node, truth):
    """What is true if ``node`` is ``truth``: ``(a, b, gap)`` says that ``a + gap <= b``."""
    node = bare(node)
    if node.op == "lt":
        a, b = node.kids
        return [(a, b, 1) if truth else (b, a, 0)]
    if node.op != "if":
        return []
    test, then, other = node.kids
    yes, no = (_decode(bare(one).data) if bare(one).op == "lit" else None for one in (then, other))
    if no is not None and no is (not truth):  # only the first branch can give this
        return holds(test, True) + holds(then, truth)
    if yes is not None and yes is (not truth):
        return holds(test, False) + holds(other, truth)
    return []


class Loop(Room):
    """Also knows the arguments that no step makes larger, which are their own limit, and the
    measures of nested data."""

    def __init__(self, unit, known):
        super().__init__(unit, known)
        self.levels = None
        try:
            self.levels = unit.levels = below(self)
        except Refused:  # then the recursion below it looks at the depth when it starts
            if any(has_measure(callee.levels) for callee in callees(unit) if hasattr(callee, "levels")):
                raise

    @property
    def shrinks(self):
        if self.smaller is None:
            self.smaller = frozenset(
                (kind, i) for i in range(len(self.unit.params)) for kind in ("param", "len", *MEASURES)
                if all(self.relation(kind, kids[i], env, i) is not None for kids, env, _ in self.steps))
        return self.smaller

    smaller = None

    def relation(self, kind, node, env, index):
        """How ``node`` compares with this argument, or None if it can be larger."""
        node, env = self.seen(node, env)
        key = "relation", kind, id(node), id(env), index
        if key not in self.seen_before:  # a name can be used many times, as in ``measure``
            self.seen_before[key] = self.relation_of(kind, node, env, index), env
        return self.seen_before[key][0]

    def relation_of(self, kind, node, env, index):
        if self.same(node, env, index):
            return SAME
        if node.op == "if":
            return worst(*(self.relation(kind, kid, env, index) for kid in node.kids[1:]))
        if node.op == "let":
            return self.relation(kind, node.kids[1], {**env, node.data: (node.kids[0], env)}, index)
        if node.op not in {"param": ("sub",), "len": ("slice",)}.get(kind, ("slice", "item")):
            return None
        whole = self.relation(kind, node.kids[0], env, index)
        if whole is None or node.op == "item":
            return whole if whole is None else INSIDE
        step = literal(self.seen(node.kids[1], env)[0])
        if node.op == "sub" and (step is None or step < 0):
            return None
        # A part cannot end after the list. It is shorter if it starts later, but it can be as high.
        return max(whole, LESS) if step and kind not in ("height", "nodes") else whole

    def apart(self, node, env):
        """``node`` as another node and the integer that is added to it."""
        more = 0
        while True:
            node, env = self.seen(node, env)
            if node.op not in ("add", "sub"):
                return node, env, more
            a, b = node.kids
            step = literal(self.seen(b, env)[0])
            if step is None and node.op == "add":
                a, step = b, literal(self.seen(a, env)[0])
            if step is None:
                return node, env, more
            node, more = a, more + (step if node.op == "add" else -step)

    def length_of(self, node, env, most):
        found = super().length_of(node, env, most)
        if found is None and most and node.op == "item":  # a list is shorter than the path through it
            found = self.measured("path", node, env, True)
        if found is None and most and self.floors and self.param(node) is not None:
            found = self.entry(atom("path", self.param(node)))
        return found

    def measured(self, kind, node, env, most):
        if kind not in MEASURES:
            return super().measured(kind, node, env, most)
        return self.measure(self.nested[kind], *self.seen(node, env), most) if most else None

    @property
    def nested(self):
        if self.nesting is None:  # one function for each kind, as ``measure`` remembers by function
            self.nesting = {kind: lambda node, env, most, kind=kind: self.nested_of(kind, node, env)
                            for kind in MEASURES}
        return self.nesting

    nesting = None

    def nested_of(self, kind, node, env):
        """A measure of ``node`` that is not too small, or None."""
        def of(kid):
            return self.measured(kind, kid, env, True)

        if node.op == "lit":
            return number(measures(_decode(node.data))[MEASURES.index(kind)])
        if node.op == "arg":
            index = self.param(node)
            return None if index is None else self.entry(atom(kind, index))
        if node.op in ("item", "slice"):
            return of(node.kids[0])
        if node.op in ("mk", "concat"):
            kids = [*map(of, node.kids)]
            if None in kids:
                return None
            if node.op == "concat":
                return greater(*kids) if kind == "height" else add(*kids)
            found = number(0)
            for kid in kids:
                found = greater(found, kid) if kind in DEPTHS else add(found, kid)
            return add(found, number(1 if kind in ("height", "nodes") else 1 + len(kids)))
        if node.op == "call":
            proven = self.unit.units[node.data].proven if hasattr(self.unit.units.get(node.data), "proven") else None
            return number(0) if proven is not None and proven.atom else None
        if node.op in ("if", "let"):
            return self.either(node, env, lambda kid, env, _: self.measured(kind, kid, env, True))
        return number(0) if node.op in ("add", "sub", "mul", "lt", "eq", "len") else None


def callees(unit):
    found = {call.data: unit.units.get(call.data) for call in unit.calls}
    return [callee for callee in found.values() if callee is not None and callee is not unit]


def below(room):
    """How many calls of recursions that wait can be open at once below this function."""
    unit, found, known = room.unit, number(0), {}

    def reaches(unit):
        """Whether a call of this ordinary function can end in a recursion that waits."""
        if id(unit) not in known:
            left, seen = [unit], {id(unit)}
            known[id(unit)] = False
            while left and not known[id(unit)]:
                for callee in callees(left.pop()):
                    if id(callee) not in seen:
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
        callee = unit.units.get(node.data) if node.op == "call" else None
        if callee is None or node.data in (unit.circle or (unit.name,)):
            return
        levels = room.meet(callee.levels, node, env) if hasattr(callee, "levels") else number(0)
        if levels is None or not hasattr(callee, "levels") and (callee.prefix or reaches(callee)):
            raise Refused(unit.name, node.at, "the depth below this call is not known before the start")
        found = greater(found, levels)

    visit(unit.tree, {})
    return found


@dataclass(frozen=True)
class Edge:
    """A call from one function of the circle to another, or to itself."""

    source: object  # the Part that calls
    target: str
    node: object
    env: dict
    tests: list  # what ``holds`` here, with the names that it can use
    waits: bool


class Part(Loop):
    """One function of a circle. What holds for its arguments is said about those of the first call."""

    def __init__(self, unit, known, circle):
        self.unit, self.known, self.circle, self.steps, self.seen_before = unit, known, circle, [], {}
        self.kept, self.most, self.edges, self.both, self.floors = None, None, [], [], circle.whole
        self.find(unit.tree, {}, [], True)
        self.steps = [(edge.node.kids, edge.env, edge.node) for edge in self.edges]
        self.fixed = {i for i in range(len(unit.params))
                      if all(self.same(kids[i], env, i) for kids, env, _ in self.steps if len(kids) > i)}

    def find(self, node, env, tests, tail):
        """Collect the calls inside the circle, and which of them one step can both make."""
        groups = []
        if node.op == "let":
            groups = [self.find(node.kids[0], env, tests, False),
                      self.find(node.kids[1], {**env, node.data: (node.kids[0], env)}, tests, tail)]
        elif node.op == "if":
            groups = [self.find(node.kids[0], env, tests, False), [
                edge for kid, truth in zip(node.kids[1:], (True, False)) for edge in self.find(
                    kid, env, [*tests, *((*one, env) for one in holds(node.kids[0], truth))], tail)]]
        else:
            if node.op == "call" and node.data in self.circle.names:
                if len(node.kids) != len(self.circle.units[node.data].params):
                    raise Refused(self.unit.name, node.at, "call with the wrong number of arguments")
                groups = [[Edge(self, node.data, node, env, tests, not tail)]]
                self.edges += groups[0]
            groups += [self.find(kid, env, tests, False) for kid in node.kids]
        found = []
        for group in groups:
            self.both += [(a, b) for a in found for b in group]
            found += group
        return found

    def entry(self, one, most=True, through=()):
        alone, whole = len(self.circle.names) == 1, self.circle.whole

        def leaf(part, most):
            kind, index = part
            if alone and (index in self.fixed or most and part in self.shrinks):
                return atom(*part)
            found = None if alone else self.circle.origin(self.unit.name, part, most)
            if found is None and most and (alone or whole) and part not in through:
                limits = {"param": self.known.numbers, "len": self.known.lists}.get(kind, {}).get(index, ())
                found = self.first_of(limits, lambda limit: self.entry(limit, True, (*through, part)))
            if found is None and most and alone and whole:
                # It can start again at a literal number. This comes last, because it can be a large limit
                # where the caller knows a better one, such as the length of the list that a slice is from.
                found = self.circle.origin(self.unit.name, part, most)
            return found

        return swap(one, leaf, most, self.floor(self.known))

    def walk(self, node, env, joined):
        return super().walk(node, env, False)  # a value that waits is always written

    def compare(self, kind, edge, mine, other):
        """How the measure that a call passes on compares with ours, or None if it can be larger.

        ``mine`` and ``other`` are the argument, and for a path the place in this list, if one counts.
        """
        (index, place), (to, at), kids = mine, other, edge.node.kids
        found = self.relation(kind, kids[to], edge.env, index)
        if kind != "path" or found is None or found == INSIDE or place is None:
            return found
        if at is None or not self.same(kids[to], edge.env, index):
            return None
        if self.same(kids[at], edge.env, place):
            return SAME
        node, env, step = self.apart(kids[at], edge.env)
        if step < 1 or not self.same(node, env, place):
            return None
        return LESS if self.inside(edge, index, place, to, at) else None

    def inside(self, edge, index, place, to, at):
        """Whether the place is less than the length of the list when this call is made."""
        known = self.circle.known
        if atom("len", to) in known[edge.target].numbers.get(at, ()):  # the next place is at most that
            return True
        if sub(atom("len", index), number(1)) in known[self.unit.name].numbers.get(place, ()):
            return True
        for a, b, gap, env in edge.tests:
            a, inner, more = self.apart(a, env)
            b, outer, less = self.apart(b, env)
            if more + gap - less > 0 and self.same(a, inner, place) and b.op == "len" and self.same(
                    b.kids[0], outer, index):
                return True
        return False

    def position(self, node, env):
        """A place in a list as ``(parameter or None, integer)``, or something equal to nothing else."""
        node, _, more = self.apart(node, env)
        if node.op == "lit":
            return None, more + (literal(node) or 0)
        index = self.param(node)
        return (object(), 0) if index is None else (index, more)

    def piece(self, edge, mine, other):
        """Which part of our argument a call works on, as the steps to it, or None if it is no part
        of what this call itself has to visit. The last step can be the rest of a list."""
        (index, place), (to, at), steps = mine, other, []
        node, env = self.seen(edge.node.kids[to], edge.env)
        while not self.same(node, env, index):
            if node.op == "slice" and not steps:
                where = self.position(node.kids[1], env)
                if where != (None, 0):
                    steps = [("rest", *where)]
            elif node.op == "item":
                steps.insert(0, ("item", *self.position(node.kids[1], env)))
            else:
                return None
            node, env = self.seen(node.kids[0], env)
        if not steps and at is not None:
            where = self.position(edge.node.kids[at], edge.env)
            if where[0] is None and where[1] > 0 or place is not None and where[0] == place:
                steps = [("rest", *where)]
            elif place is not None:
                return None
        if place is not None and not (steps and steps[0][1] == place and steps[0][2] >= 0):
            return None  # what comes before the place belongs to another call
        return steps

    @staticmethod
    def disjoint(a, b):
        """Whether two pieces have no part in common."""
        for (how, where, more), (how_b, where_b, more_b) in zip(a, b):
            if (how, where, more) == (how_b, where_b, more_b):
                continue
            if where != where_b or how == how_b == "rest":
                return False
            return how == how_b or (more < more_b if how == "item" else more_b < more)
        return False


class Circle:
    """A function that waits for its own result, or some that call each other: the limit of the
    depth and the room, as formulas about the arguments of ``unit``."""

    kept, many = None, False

    def __init__(self, unit, units, known, whole=False):
        """With ``whole`` nothing that a call wrote is used again."""
        self.unit, self.units, self.known, self.names = unit, units, known, tuple(units)
        self.whole = whole
        self.parts = {name: Part(one, known[name], self) for name, one in units.items()}
        self.edges = [edge for part in self.parts.values() for edge in part.edges]
        self.depth = self.limit()
        self.calls = self.later_calls() if whole else None
        self.stays = self.high = self.under = number(0)
        for part in self.parts.values():
            stays, high = part.walk(part.unit.tree, {}, False)
            self.stays, self.high = greater(self.stays, stays), greater(self.high, high)
            self.under = greater(self.under, below(part))
        self.levels = add(self.depth, self.under)

    def limit(self, every=False):
        """How many calls of the circle can wait at once, or with ``every`` follow each other."""
        counted = next((edge for edge in self.edges if edge.waits or every), None)
        if counted is None:
            return number(0)
        for kind in ("len", "param", *DEPTHS):
            chosen = self.choose(kind, every)
            if chosen is not None:
                repeats = self.repeats(kind, chosen, every)
                return add(scaled(atom(kind, chosen[self.unit.name][0]), repeats + 1), number(repeats))
        self.unlimited(counted, "the number of calls" if every else "the depth")

    def unlimited(self, edge, what):
        raise Refused(edge.source.unit.name, edge.node.at, (
            f"there are too many ways to choose the arguments that limit {what} of this recursion"
            if self.many else
            f"{what} of this recursion has no proven limit: pass on an int in 0.. that gets smaller, a part of "
            "an argument, or the same list with the next place after a test such as i < len(items)"))

    def later_calls(self):
        """How many calls there can be after the first."""
        several = [pair for part in self.parts.values() for pair in part.both]
        if not several:
            return self.limit(True)

        def apart(chosen):
            """Whether the calls of one step always work on different parts."""
            pieces = {id(edge): edge.source.piece(edge, chosen[edge.source.unit.name], chosen[edge.target])
                      for edge in self.edges}
            return None not in pieces.values() and all(
                Part.disjoint(pieces[id(a)], pieces[id(b)]) for a, b in several)

        chosen = self.choose("path", True, apart)
        if chosen is None:
            edge = several[0][1]
            if self.many:
                self.unlimited(edge, "the number of calls")
            raise Refused(edge.source.unit.name, edge.node.at,
                          "a step makes several calls, and the result can be a list. Then they must work on "
                          "different parts of one argument, such as e.left and e.right")
        # Each part is visited once, and ``repeats`` more times by calls that pass it on as it is.
        # A list with places is visited once for each place and at its end: that is its cells.
        slices = any(edge.source.seen(edge.node.kids[chosen[edge.target][0]], edge.env)[0].op == "slice"
                     for edge in self.edges)
        places = slices or any(place is not None for _, place in chosen.values())
        others = any(index not in self.known[name].always for name, (index, _) in chosen.items())
        visits = atom("cells" if places or others else "nodes", chosen[self.unit.name][0])
        return sub(scaled(greater(scaled(visits, 1 + (places and others)), number(1)),
                          self.repeats("path", chosen, True) + 1), number(1))

    def choose(self, kind, every=False, fits=lambda chosen: True):
        """An argument of each function so that no call makes the measure larger, and each way
        around that waits makes it smaller. None if there is none, or after too many tries.
        With ``every`` each way around counts as one that waits."""
        options = {}
        for name, unit in self.units.items():
            counts = sorted(self.known[name].counts)
            options[name] = [(i, place) for place in (None, *(counts if kind == "path" else ()))
                             for i in (counts if kind == "param" else range(len(unit.params))) if i != place]
        # For each edge the pairs of options that it allows.
        self.pairs = []
        for edge in self.edges:
            source, kids, found = edge.source, edge.node.kids, {}
            related = {(i, to) for i in range(len(source.unit.params)) for to in range(len(kids))
                    if source.relation(kind, kids[to], edge.env, i) is not None}
            for mine in options[source.unit.name]:
                for other in options[edge.target]:
                    if (mine[0], other[0]) in related and (source.unit.name != edge.target or mine == other):
                        how = source.compare(kind, edge, mine, other)
                        if how is not None:
                            found[mine, other] = how
            self.pairs.append((edge, found))

        def search(options):
            options = self.narrow(options)
            if options is None or self.repeats(
                    kind, {name: one for name, (one, *more) in options.items() if not more}, every) is None:
                return None
            name = next((name for name, left in options.items() if len(left) > 1), None)
            if name is None:
                chosen = {name: one for name, (one,) in options.items()}
                return chosen if fits(chosen) else None
            for one in options[name]:
                self.tries += 1
                if self.tries > TRIES:
                    return None
                found = search({**options, name: [one]})
                if found is not None:
                    return found
            return None

        self.tries = 0
        found = search(options)
        self.many |= self.tries > TRIES
        return found

    def narrow(self, options):
        """Leave out what fits no option of a neighbour. None if nothing is left somewhere."""
        options, changed = dict(options), True
        while changed:
            changed = False
            for edge, pairs in self.pairs:
                source, target = edge.source.unit.name, edge.target
                mine, others = set(options[source]), set(options[target])
                fit = [pair for pair in pairs if pair[0] in mine and pair[1] in others]
                for at, name in enumerate((source, target)):
                    fits = {pair[at] for pair in fit}
                    left = [one for one in options[name] if one in fits]
                    if not left:
                        return None
                    changed |= len(left) < len(options[name])
                    options[name] = left
        return options

    def repeats(self, kind, chosen, every=False):
        """How many calls can wait before the measure gets smaller, or None if there is no limit.
        Calls of a function that is not chosen yet are left out."""
        level, same = dict.fromkeys(self.names, 0), []
        for edge, pairs in self.pairs:
            source, target = edge.source.unit.name, edge.target
            if source in chosen and target in chosen and pairs[chosen[source], chosen[target]] == SAME:
                same.append((source, target, edge.waits or every))
        for _ in range(len(self.names) + 1):
            changed = False
            for source, target, waits in same:
                if level[source] < level[target] + waits:
                    level[source], changed = level[target] + waits, True
            if not changed:
                return max(level.values())
        return None

    def origin(self, name, part, most):
        """An argument of any call in the circle as a formula about the first call, or None."""
        seen, left, roots = set(), [(name, part)], []
        while left:
            one = name, (kind, index) = left.pop()
            if one in seen:
                continue
            seen.add(one)
            if name == self.unit.name:
                roots.append(atom(kind, index))
            for edge in self.edges:
                if edge.target != name:
                    continue
                node, source = edge.node.kids[index], edge.source
                value = literal(source.seen(node, edge.env)[0]) if kind == "param" else None
                if value is not None:
                    roots.append(number(value))
                    continue
                for by in (kind, "path") if kind == "len" and most else (kind,):  # a list is shorter than its path
                    found = next((i for i in range(len(source.unit.params)) if (
                        source.relation(by, node, edge.env, i) is not None if most
                        else source.same(node, edge.env, i))), None)
                    if found is not None:
                        break
                else:
                    return None
                left.append((source.unit.name, (by, found)))
        if not most:
            return roots[0] if len(set(roots)) == 1 else None
        found = roots[0]
        for root in roots[1:]:
            found = greater(found, root)
        return found

    def finish(self, frame):
        """The room, with frames of at most ``frame`` bytes.

        Every call but one keeps what stays and has at most one frame, for the next call. The one
        that runs needs the most that is in use at once.
        """
        count = greater(self.calls if self.whole else self.depth, number(0))  # also if the contract is broken
        self.total = self.parts[self.unit.name].small(
            add(mul(add(number(frame), self.stays), count), self.high), self.unit.tree)


class Watched(Limited):
    """Refuses a depth at the entrance, where the measures are known."""

    def allowed(self):
        if self.plan.levels is not None and has_measure(self.plan.levels):
            self.shallow()

    def shallow(self):
        fits = self.op(f"icmp sle i64 {self.amount(self.plan.levels)}, {DEEPEST}")
        self.unless(fits, lambda: self.ret(2))  # the hosted machine has such a limit too


class Deep(Watched):
    """The run routine. ``after`` says what a value is for: a linked list of steps, or None for
    the result of this call. Each step is the code that waits for the value."""

    def __init__(self, module, unit, room, known):
        super().__init__(module, unit, room, known)
        self.allocas += ["%waiting = alloca ptr, align 8", "%level = alloca ptr, align 8",
                         "%result = alloca [2 x i64], align 8"]
        self.places, self.frames, self.selves = [], 0, {}
        self.first, self.owner = unit, {id(node): one for one in room.units.values() for node in strict.walk(one.tree)}

    def allowed(self):
        self.shallow()

    def begin(self, entry):
        if not has_measure(self.plan.levels):  # else every entrance that can reach this has looked at it
            self.allowed()
        self.store("null", "%waiting", "ptr")
        self.store("%store", "%level", "ptr")
        return "%store"

    def join(self, label, count):
        return Body.join(self, label, count)

    def body(self):
        # Where a call enters each function: a label, and the values that arrive there.
        self.ways = {name: (f"loop{at}", [([], []) for _ in one.params])
                     for at, (name, one) in enumerate(self.plan.units.items())}
        self.ways[self.first.name] = "loop", self.incoming
        self.go(self.first.tree, dict(zip(self.first.params, self.parameters)), None)
        self.others()
        self.returns()
        self.unit = self.first

    def enter(self, node, args):
        label, incoming = self.ways[node.data]
        for v, (tags, values) in zip(args, incoming):
            tags.append(f"[ {v.t}, %{self.label} ]")
            values.append(f"[ {v.p}, %{self.label} ]")
        self.jump(label)

    def waits(self, node):
        if id(node) not in self.selves:
            self.selves[id(node)] = node.op == "call" and node.data in self.plan.names or any(
                [self.waits(kid) for kid in node.kids])
        return self.selves[id(node)]

    # -- evaluation

    def go(self, node, env, after):
        """Evaluate ``node`` and go on with ``after``."""
        self.unit = self.owner[id(node)]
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
        elif node.op != "call" or node.data not in self.plan.names:
            self.guards = frozenset()
            v = getattr(self, f"op_{node.op}")(node, list(done), False)
            self.limit(node)
            if v is not None:
                self.feed(node, v, after)
        elif after is None:
            if not self.plan.whole and any(map(contracts_.loose, done)):
                self.refuse(node, "a step passes on a value it built, and no contract limits its length")
            if not self.plan.whole:
                self.store(self.load("%level", "ptr"), "%cursor", "ptr")
            self.enter(node, [self.cell(node, v) for v in done])
        else:
            self.wait(node, done, after)

    def feed(self, at, v, after):
        """Go on with ``v``."""
        if after is None:
            self.store_cell(self.cell(at, v), "%result")
            self.jump("back")
            return
        (node, env, done), after = after
        self.unit = self.owner[id(node)]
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
        self.enter(node, args)

    def done(self):
        proven = self.known[self.first.name]
        if not self.plan.whole:
            self.store(0, "%taken")
            self.store_cell(V(*self.load_cell("%result")), "%root")
            self.ret(0)
        elif proven.atom or proven.result:  # a list without lists in it can move to the start
            self.finish(self.first.tree, V(*self.load_cell("%result"), fresh=not proven.atom, flat=True))
        else:
            cursor = self.op(f"ptrtoint ptr {self.load('%cursor', 'ptr')} to i64")
            self.store(self.op(f"sub i64 {cursor}, {self.op('ptrtoint ptr %store to i64')}"), "%taken")
            self.store_cell(V(*self.load_cell("%result")), "%root")
            self.ret(0)

    def others(self):
        """The code of the other functions and after each call that waited. Both can add more."""
        before, most, at = self.slots, self.slots, 0
        left, headers = {name: one for name, one in self.plan.units.items() if one is not self.first}, []
        while True:
            self.slots, self.facts = before, frozenset()
            entered = next((name for name in left if self.ways[name][1] and self.ways[name][1][0][0]), None)
            if entered is not None:
                one, (label, incoming) = left.pop(entered), self.ways[entered]
                self.open(label)
                cells = [V(f"%{label}.t{i}", f"%{label}.p{i}") for i in range(len(one.params))]
                self.slots += 2 * len(cells)
                headers.append((self.lines, cells, incoming))
                self.go(one.tree, dict(zip(one.params, cells)), None)
            elif at < len(self.places):
                node, after, slots = self.places[at]
                self.open(f"place{at}")
                cells = {key: self.load_cell(self.at("%frame", HEAD + 16 * slot)) for key, slot in slots.items()}

                def again(v):
                    t, p = cells.get((v.t, v.p), (v.t, v.p))
                    return replace(v, t=t, p=p)

                self.feed(node, V(*self.load_cell("%result")), self.map(after, again))
                at += 1
            else:
                break
            most = max(most, self.slots)
        self.slots = most
        for lines, cells, incoming in headers:
            lines[:0] = [f"{name} = phi i64 {', '.join(ways)}" for v, both in zip(cells, incoming)
                         for name, ways in zip((v.t, v.p), both)]

    def returns(self):
        """Give a result to the last frame, or to the caller if none waits."""
        self.open("back")
        if not self.places:
            self.done()
            return
        self.emit("%frame = load ptr, ptr %waiting")
        self.slots += 1
        self.cond(self.op("icmp eq ptr %frame, null"), "done", "resume")
        self.open("done")
        self.done()
        self.open("resume")
        self.store(self.load(self.at("%frame", 8), "ptr"), "%waiting", "ptr")
        self.store(self.load(self.at("%frame", 16), "ptr"), "%level", "ptr")
        if not self.plan.whole:
            self.store("%frame", "%cursor", "ptr")
        targets = " ".join(f"i64 {at}, label %place{at}" for at in range(1, len(self.places)))
        self.emit(f"switch i64 {self.load('%frame')}, label %place0 [ {targets} ]")


class Recursion(Translation):
    """The functions that native_contracts takes, recursion with a limit, functions that call
    each other, and functions whose result is built from lists."""

    room, limited = Loop, Watched

    def __init__(self, functions, known):
        super().__init__(functions, {name: known.get(name) or Limits(False, (), {}, {}) for name in functions})
        self.made = []  # code of other versions, also if the function that needed them was refused

    def routines(self, module, unit, error):
        """First the way that uses storage again, then the one that keeps everything."""
        before = {name: set(held) if type(held) is set else held for name, held in vars(unit).items()}
        try:
            code = self.again(module, unit, error)
        except Refused as first:
            vars(unit).clear()
            vars(unit).update(before)
            try:
                code = self.deep(module, unit, True)
            except Refused as second:
                atoms = all(self.known[name].atom for name in unit.circle or (unit.name,))
                raise (first if atoms else second) from None
        code = [*self.made, *code]
        self.made.clear()  # the same list, because ``twin`` adds to it after this
        return code

    def twin(self, module, unit, code):
        return super().twin(module, unit, self.made)

    def again(self, module, unit, error):
        names = unit.circle or (unit.name,)
        calls = waiting(unit, names)
        if not unit.circle and not calls:
            return super().routines(module, unit, error)
        for name in names:
            if not self.known[name].atom:
                raise Refused(name, unit.tree.at, "its result can be a list")
        return self.deep(module, unit, False)

    def deep(self, module, unit, whole):
        names = unit.circle or (unit.name,)
        units = {name: unit if name == unit.name else unit.units[name] for name in names}
        unit.loop = True
        for one in units.values():  # a second version of a function calls itself and not the first
            one.units = {**one.units, **units}
        for call in [call for one in units.values() for call in one.calls] if whole else ():
            callee = unit.units.get(call.data)
            if callee is not None and call.data not in names and callee.dynamic and not callee.limited:
                for one in units.values():
                    one.units = {**one.units, call.data: self.twin(module, callee, None)}
        for one in units.values():
            self.prepare(module, one)
        known = self.known
        if whole:  # also lists of lists have a length
            known = {name: replace(one, lists={**one.lists, **one.nested}) for name, one in known.items()}
        try:
            room = Circle(unit, units, known, whole)
            unit.levels = room.levels
            body = Deep(module, unit, room, self.known)
            run = body.build()
        except RecursionError:  # some Python calls for each step that waits for a value
            at = (waiting(unit, names) or [unit.tree])[0].at
            raise Refused(unit.name, at, "too much is left to do after a waiting call") from None
        room.finish(body.frames)
        unit.need = room.total
        unit.whole = whole and not self.known[unit.name].atom and not self.known[unit.name].result
        return [*self.size(module, unit, room, body), run]


def translate(functions, known):
    """``known`` holds the ``limits`` of these functions, under the same names."""
    return strict.image(functions, endless=True, second=Recursion(functions, known).routines, circle=True)
