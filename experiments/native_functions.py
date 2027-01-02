"""GH-274, GH-277: translate admitted SHEAR chunks to heapless LLVM IR.

Each function becomes a size routine and a run routine that works in caller
storage and checks the end of it before every write. Recursion becomes a loop in
three proven forms: a self tail call that advances an index up to the length of
an unchanged parameter and extends an accumulator in place;
``concat(prefix, f(..))`` with such an index, already used to read that
parameter, which appends each prefix and then the base; and a self tail call that
replaces the same parameter by its own item, which grows nothing. Everything else
a step passes on must be borrowed. The interfaces are in
tests/native_functions_acceptance.py and tests/native_compiler_acceptance.py.

Image.sizing names each size routine: "fixed" runs the function on a scratch
buffer; "closed" takes constant time, running one step and multiplying, when no
check or branch of a loop depends on what a step changes (the index only within
its bounds) and no step calls a function of unfixed size; "dry-run" repeats every
step, for all other loops. A size routine also reports the kind and length of the
result, so a result of unfixed size can be a CONCAT operand.

Limits: equality refuses, as unsupported, values nested over 128 levels (last
elements are free), and compares a shared part again in each place; temporary tuples of one size routine may take 2048 bytes;
a result of unfixed size, or a tuple with such a part or of unknown length,
cannot otherwise be read by the size routine, so reading one is refused; a prefix
recursion of DEEPEST calls or more is unsupported; prefix recursions cannot reach
each other; calls nest at most CHAIN deep; native stack use is bounded at
translation and excess is refused.
"""
import ctypes
import re
from dataclasses import dataclass, replace
from functools import partialmethod
from hashlib import sha256

from shear import EntityID, StateID, VersionID, bytecode
from shear.canonical import CanonicalNode, canonical_serialize, canonicalize
from shear.lang import _decode

NONE, BOOL, INT, STR, ENTITY, TUPLE, OTHER, VERSION, STATE = range(1, 10)
IDENTITIES = {EntityID: ENTITY, VersionID: VERSION, StateID: STATE}
KINDS = {NONE: "none", BOOL: "bool", INT: "int", STR: "str", ENTITY: "entity_id",
         TUPLE: "tuple", VERSION: "version_id", STATE: "state_id"}
CHAIN = 63  # translated calls that can wait on each other
DEEPEST = bytecode.CALL_DEPTH_LIMIT - CHAIN - 1  # calls of one prefix recursion
SCRATCH = 2048  # bytes of temporary tuples one size routine may keep on its frame
NESTING = 128  # tuple levels that equality can have open at once
FRAME, STACK = 4096, 16 << 10
RESERVE = 512  # for the libc leaf calls and whatever enters the image
# A frame is bounded by its allocas, one 8-byte spill slot for every value that can
# stay live, and OVERHEAD for the return address, six saved registers, alignment and
# the few temporaries of an error exit. Addresses at constant offsets and branch
# flags are folded into their users, so they take no slot.
OVERHEAD, ALLOCAS = 128, 96
# In large routines few of the values are needed at once. LLVM may keep a value that the code
# would read again, so twice as many are counted. The tests compare with the real frames.
SMALL, KEPT = 32, 2
EQUAL_STACK = 3 * 8 * NESTING + OVERHEAD


class Refused(Exception):
    """``function`` cannot be translated because of the instruction at ``node``."""

    def __init__(self, function, node, message):
        super().__init__(message)
        self.function, self.node = function, node


@dataclass(frozen=True)
class Image:
    ir: str
    symbols: dict
    sizing: dict
    limited: dict


def digest(functions):
    return sha256(canonical_serialize(canonicalize(tuple(
        (function, params, body, tuple(sorted(chunks.items())))
        for function, (params, body, chunks) in sorted(functions.items()))))).digest()


def check(library, functions):
    embedded = (ctypes.c_ubyte * 32).in_dll(ctypes.CDLL(str(library)), "native_digest")
    return 0 if bytes(embedded) == digest(functions) else 5


# -- chunks to expression trees ------------------------------------------------

@dataclass(frozen=True)
class Node:
    """One instruction applied to the trees that produced its operands."""

    op: str
    at: EntityID
    kids: tuple = ()
    data: object = None


UNARY = {"INT": "int", "TUPLE": "tuple", "LEN": "len"}
BINARY = {op: op.lower() for op in ("ADD", "SUB", "MUL", "LT", "EQ", "CONCAT", "ITEM")}


def parse(function, chunks, root):
    """Stack simulation; post-order of the tree is the machine's order of effects."""
    done, open_nodes = {}, set()

    def tree(at):
        if at in done:
            return done[at]
        if at in open_nodes or at not in chunks:
            raise Refused(function, at if at in chunks else root, "cyclic or missing node")
        open_nodes.add(at)
        done[at] = walk(at, list(chunks[at]))
        open_nodes.remove(at)
        return done[at]

    def walk(at, code):
        stack = []

        def take(count):
            if len(stack) < count:
                raise Refused(function, at, "operand stack underflow")
            taken = tuple(stack[len(stack) - count:])
            del stack[len(stack) - count:]
            return taken

        def finish(result):
            if stack or position != len(code) - 2 or code[-1][0] != "END":
                raise Refused(function, at, "unsupported chunk shape")
            return result

        for position, (op, *data) in enumerate(code):
            if op == "LIT":
                stack.append(Node("lit", at, data=data[0]))
            elif op == "ARG":
                stack.append(Node("arg", at, data=data[0]))
            elif op == "EVAL":
                stack.append(tree(data[0]))
            elif op in UNARY:
                stack.append(Node(UNARY[op], at, take(1), data[0] if data else None))
            elif op in BINARY:
                stack.append(Node(BINARY[op], at, take(2)))
            elif op == "SLICE":
                stack.append(Node("slice", at, take(3)))
            elif op == "MKTUPLE":
                stack.append(Node("mk", at, take(data[0])))
            elif op == "CALL":
                stack.append(Node("call", at, take(data[1]), data[0]))
            elif op == "BRANCH":
                return finish(Node("if", at, (*take(1), tree(data[0]), tree(data[1]))))
            elif op == "GOTO":
                return finish(tree(data[0]))
            elif op == "LETCHECK" and position == 0:
                continue  # checked statically where the name is bound
            elif op == "LETBIND" and code[0] == ("LETCHECK", data[0]):
                return finish(Node("let", at, (*take(1), tree(data[1])), data[0]))
            elif op == "FAIL" and len(stack) == 2 and stack[0].op == "lit" and _decode(stack[0].data) == "no_shape":
                # The end of a ``match``, where the contract leaves no value.
                stack[:] = [Node("fail", at, take(2))]
            elif op == "END" and position == len(code) - 1 and len(stack) == 1:
                return stack[0]
            else:
                raise Refused(function, at, f"unsupported instruction {op}")
        raise Refused(function, at, "chunk does not end")

    return tree(root)


def walk(node, seen=None):
    seen = set() if seen is None else seen
    if id(node) not in seen:
        seen.add(id(node))
        yield node
        for kid in node.kids:
            yield from walk(kid, seen)


def resumes(node, name):
    """Whether ``node`` is ``concat(prefix, name(..))``."""
    if node.op != "concat" or node.kids[1].op != "tuple":
        return False
    call = node.kids[1].kids[0]
    return call.op == "call" and call.data == name


def extends(node, name, lets, concatenated=False, seen=None):
    """Whether ``node`` can be a concatenation onto parameter ``name``."""
    seen = set() if seen is None else seen
    if node.op == "arg":
        if node.data in lets:  # sibling branches may bind one name differently
            if (node.data, concatenated) in seen:  # and names through each other
                return False
            seen.add((node.data, concatenated))
            return any(extends(bound, name, lets, concatenated, seen) for bound in lets[node.data])
        return concatenated and node.data == name
    if node.op == "concat":
        return extends(node.kids[0], name, lets, True, seen)
    if node.op == "tuple":
        return extends(node.kids[0], name, lets, concatenated, seen)
    branches = node.kids[1:] if node.op in ("if", "let") else ()
    return any(extends(kid, name, lets, concatenated, seen)
               for kid in (branches[-1:] if node.op == "let" else branches))


# -- values during emission ----------------------------------------------------

@dataclass(frozen=True)
class V:
    t: str = "1"  # LLVM operands for the cell
    p: str = "0"
    tag: int | None = None  # when known at translation
    length: int | None = None
    parts: tuple | None = None  # a tuple not yet written anywhere
    pending: tuple | None = None  # the accumulator, with cells still to append
    extended: bool = False  # the accumulator has been through CONCAT
    src: tuple | None = None  # provenance used to prove a loop's bound
    fresh: bool = False  # may point into storage written by this step
    opaque: bool = False  # not computed by the dry run, so never read
    deps: frozenset = frozenset()  # indices of the parameters it was computed from
    made: object = None  # the MKTUPLE node of a virtual tuple
    span: bool = False  # not a cell: the t items of the tuple at p, inside parts
    count: str | None = None  # the length, where the dry run cannot load it
    flat: bool = False  # no item points into storage written by this step; see native_contracts


class Module:
    def __init__(self):
        self.constants, self.names, self.uses_eq = [], {}, False
        self.moves = False  # whether memmove is called

    def constant(self, key, kind, body):
        if key not in self.names:
            self.names[key] = f"@c{len(self.names)}"
            self.constants.append(f"{self.names[key]} = private constant {kind} {body}, align 8")
        return f"ptrtoint (ptr {self.names[key]} to i64)"

    def text(self, tag, value):
        data = value.encode("utf-8", "surrogatepass")
        escaped = "".join(f"\\{byte:02X}" for byte in data)
        return V(str(tag), self.constant(("text", data), f"{{ i64, [{len(data)} x i8] }}",
            f'{{ i64 {len(data)}, [{len(data)} x i8] c"{escaped}" }}'), tag)

    def literal(self, value):
        """The constant for a literal, or None outside the supported domain."""
        if isinstance(value, CanonicalNode):
            kinds = {"entity_id": EntityID, "version_id": VersionID, "state_id": StateID}
            if value[1] in kinds:
                value = kinds[value[1]](value[2])
        if value is None:
            return V(tag=NONE)
        if type(value) is bool:
            return V("2", str(int(value)), BOOL)
        if type(value) is int and -2**63 <= value < 2**63:
            return V("3", str(value), INT, src=("lit", value))
        if type(value) is str:
            return self.text(STR, value)
        if type(value) in IDENTITIES:
            return self.text(IDENTITIES[type(value)], value.value)
        if type(value) is not tuple:
            return None
        items = tuple(map(self.literal, value))
        if None in items:
            return None
        cells = ", ".join(f"{{ i64, i64 }} {{ i64 {v.t}, i64 {v.p} }}" for v in items)
        pointer = self.constant(("tuple", cells), f"{{ i64, [{len(items)} x {{ i64, i64 }}] }}",
            f"{{ i64 {len(items)}, [{len(items)} x {{ i64, i64 }}] [{cells}] }}")
        return V("6", pointer, TUPLE, len(items), src=("items", items))


def alive(blocks):
    """The largest number of values that are needed at the same time in the blocks of a routine."""
    sources, uses, follows, ends = {}, {}, {}, {}

    def named(text):
        found = set()
        for name in re.findall(r"(?<!label )%[\w.]+", text):
            # An address may be worked out again, from the value behind it.
            found |= {name, *sources.get(name, ())}
        return found

    for label, lines in blocks:
        uses[label], follows[label] = [], re.findall(r"label %([\w.]+)", lines[-1]) if lines else []
        for line in lines:
            made, found, expression = line.partition(" = ")
            if not found or not made.startswith("%"):
                uses[label].append((None, named(line)))
            elif expression.startswith("phi "):
                uses[label].append((made, set()))
                for value, before in re.findall(r"\[ ([^,\]]+), %([\w.]+) \]", expression):
                    ends.setdefault(before, set()).update(named(value))
            else:
                names = named(expression)
                if expression.startswith("getelementptr"):
                    sources[made] = frozenset(names)
                uses[label].append((made, names))
    made = {name for rows in uses.values() for name, _ in rows if name}
    before, most, todo = {label: frozenset() for label in uses}, 0, list(uses)
    callers = {label: [] for label in uses}
    for one, after in follows.items():
        for label in after:
            callers[label].append(one)
    while todo:
        label = todo.pop()
        needed = {*ends.get(label, ()), *(name for after in follows[label] for name in before.get(after, ()))} & made
        for name, names in reversed(uses[label]):
            most = max(most, len(needed | {name} if name else needed))
            needed.discard(name)
            needed |= names & made
        most = max(most, len(needed))
        if needed != before[label]:
            before[label] = frozenset(needed)
            todo += callers.get(label, ())
    return most


class Body:
    """One LLVM routine: the dry run of a function, or its storing run."""

    relies = False  # on proven contracts, as native_contracts does

    def __init__(self, module, unit, dry):
        self.module, self.unit, self.dry = module, unit, dry
        self.blocks, self.allocas, self.registers, self.labels = [], [], 0, 0
        self.used, self.variable = 0, False  # static scratch bytes and unsized calls so far
        self.facts, self.spans = frozenset(), False  # (index, tuple) reads done on this path
        self.closed, self.rest = dry and unit.loop and unit.uniform, False
        self.slots, self.widest, self.deep, self.cold = 0, 0, 0, False
        self.guards, self.deepest = frozenset(), None
        self.alive = None  # how many values are needed at once, if that was counted
        self.open("entry")

    # -- IR primitives

    def open(self, label):
        self.label, self.lines = label, []
        self.blocks.append((label, self.lines))

    def new_label(self):
        self.labels += 1
        return f"b{self.labels}"

    def emit(self, line):
        self.lines.append(line)

    def op(self, expression):
        folded = expression.startswith(("icmp", "xor")) or (
            expression.startswith("getelementptr") and expression.rsplit(" ", 1)[1].isdigit())
        self.slots += not (folded or self.cold)
        self.registers += 1
        self.emit(f"%v{self.registers} = {expression}")
        return f"%v{self.registers}"

    def frame(self):
        scratch = self.unit.peak if self.dry else 0
        slots = self.slots if self.alive is None else min(self.slots, KEPT * self.alive)
        return ALLOCAS + 16 * self.widest + scratch + 8 * slots + OVERHEAD

    def limit(self, node):
        if self.frame() > FRAME or self.frame() + self.deep > STACK - RESERVE:
            self.refuse(node, "the native stack bound would be exceeded")

    def below(self, node, need):
        if need > self.deep:
            self.deep, self.deepest = need, node

    def jump(self, label):
        self.emit(f"br label %{label}")

    def cond(self, flag, yes, no):
        self.emit(f"br i1 {flag}, label %{yes}, label %{no}")

    def unless(self, flag, failure):
        """Continue if ``flag``; otherwise run ``failure``, which must return."""
        good, bad = self.new_label(), self.new_label()
        self.cond(flag, good, bad)
        self.open(bad)
        cold, self.cold = self.cold, True
        failure()
        self.cold = cold
        self.open(good)

    def ret(self, status):
        self.emit(f"ret i32 {status}")

    def at(self, base, offset):
        return self.op(f"getelementptr i8, ptr {base}, i64 {offset}")

    def load(self, pointer, kind="i64"):
        return self.op(f"load {kind}, ptr {pointer}")

    def store(self, value, pointer, kind="i64"):
        self.emit(f"store {kind} {value}, ptr {pointer}")

    def split(self, flag, *sides):
        """Emit two branches. Only one of them runs, so the frame takes the larger.

        Returns ``(result, state, block)`` for each.
        """
        labels = self.new_label(), self.new_label()
        self.cond(flag, *labels)
        before = self.used, self.variable, self.facts, self.slots
        ends = []
        for label, side in zip(labels, sides):
            self.used, self.variable, self.facts, self.slots = before
            self.open(label)
            result = side()
            ends.append((result, (self.used, self.variable, self.facts, self.slots),
                         (self.label, self.lines)))
        self.slots = max(state[3] for _, state, _ in ends)
        return ends

    def room(self, pointer, size):
        """Return status 6 unless ``size`` bytes at ``pointer`` lie inside storage."""
        cold, self.cold = self.cold, True  # nothing here outlives the branch
        address = self.op(f"ptrtoint ptr {pointer} to i64")
        inside = self.op(f"icmp ule i64 {address}, %end")
        fits = self.op(f"icmp ule i64 {size}, {self.op(f'sub i64 %end, {address}')}")
        self.unless(self.op(f"and i1 {inside}, {fits}"), lambda: self.ret(6))
        self.cold = cold

    def load_cell(self, pointer):
        return self.load(pointer), self.load(self.at(pointer, 8))

    def store_cell(self, value, pointer):
        self.store(value.t, pointer)
        self.store(value.p, self.at(pointer, 8))

    def checked(self, operation, a, b, sign="u"):
        """64-bit arithmetic whose overflow is unsupported."""
        pair = self.op(f"call {{ i64, i1 }} @llvm.{sign}{operation}.with.overflow.i64(i64 {a}, i64 {b})")
        over = self.op(f"extractvalue {{ i64, i1 }} {pair}, 1")
        self.unless(self.op(f"xor i1 {over}, true"), lambda: self.ret(2))
        return self.op(f"extractvalue {{ i64, i1 }} {pair}, 0")

    def count(self, pointer):
        return self.load(self.op(f"inttoptr i64 {pointer} to ptr"))

    def length(self, v):
        """The item count of ``v``, or 0 if it is not a tuple."""
        if v.count is not None:
            return v.count
        if v.length is not None:
            return str(v.length)
        if v.tag == TUPLE:
            return self.count(v.p)
        if v.tag is not None:
            return "0"
        tuple_ = self.op(f"icmp eq i64 {v.t}, {TUPLE}")
        empty = self.module.literal(()).p
        return self.count(self.op(f"select i1 {tuple_}, i64 {v.p}, i64 {empty}"))

    def total(self, parts):
        """The item count of a virtual tuple's parts."""
        spans = [part.t for part in parts if part.span]
        total = str(len(parts) - len(spans))
        for length in spans:
            total = self.checked("add", total, length)
        return total

    def area(self, count):
        """The bytes of a tuple of ``count`` items."""
        return self.checked("add", self.checked("mul", count, 16), 8)

    # -- failures

    def refuse(self, node, message):
        raise Refused(self.unit.name, node.at, message)

    def site(self, node):
        for offset, name in ((32, self.unit.name), (48, node.at)):
            self.store_cell(self.module.text(ENTITY, name.value), self.at("%err", offset))

    def error(self, node, kind, **detail):
        text = self.module.text
        self.store_cell(text(STR, "language"), "%err")
        self.store_cell(text(STR, kind), self.at("%err", 16))
        self.site(node)
        self.store(len(detail), self.at("%err", 64))
        for index, (name, value) in enumerate(sorted(detail.items())):
            self.store_cell(text(STR, name), self.at("%err", 72 + 32 * index))
            self.store_cell(text(STR, value) if type(value) is str else value,
                            self.at("%err", 88 + 32 * index))
        self.ret(1)

    def kind(self, tag):
        """The string cell naming a runtime tag."""
        pointer = self.module.text(STR, KINDS[NONE]).p
        for number, name in list(KINDS.items())[1:]:
            same = self.op(f"icmp eq i64 {tag}, {number}")
            pointer = self.op(f"select i1 {same}, i64 {self.module.text(STR, name).p}, i64 {pointer}")
        return V("4", pointer, STR)

    def depends(self, v):
        """A check that is emitted on ``v``, for the proof that loop steps are alike."""
        if v.pending is None:
            self.unit.hard |= v.deps

    def require(self, node, v, tag, expected, operation):
        if v.tag == tag:
            return v
        if tag == INT and v.src and v.src[0] == "param":
            self.unit.ints |= v.deps  # harmless on the loop index, which stays an int
        else:
            self.depends(v)
        self.unless(self.op(f"icmp eq i64 {v.t}, {tag}"), lambda: self.error(
            node, "wrong_kind", expected=expected, got=self.kind(v.t), operation=operation))
        return replace(v, tag=tag)

    def indexable(self, node, v, operation):
        if v.tag != TUPLE:
            self.readable(node, v)
            self.depends(v)
            self.unless(self.op(f"icmp ne i64 {v.t}, {STR}"), lambda: self.ret(2))
        return self.require(node, v, TUPLE, "indexable", operation)

    # -- values

    def readable(self, node, v):
        if v.opaque:
            self.refuse(node, "reads a result whose size is not fixed")

    def cell(self, node, v):
        """``v`` as a cell in memory, writing a virtual tuple if necessary."""
        if v.pending is not None:
            self.refuse(node, "the accumulator may only be extended, passed on or returned")
        if v.parts is None:
            return v
        if v.t != "1":  # a literal, already in the image
            return replace(v, parts=None)
        items = [part if part.span else self.cell(node, part) for part in v.parts]
        spans = any(item.span for item in items)
        opaque = any(item.opaque for item in items)
        count = self.total(items)
        size = self.area(count) if spans else str(8 + 16 * len(items))
        deps = frozenset().union(*(item.deps for item in items))
        unwritten = self.dry and (spans or opaque)
        if not spans and not unwritten:
            self.scratch(v.made or node, int(size))
        if unwritten:  # only its size is known
            self.store(self.checked("add", self.load("%total"), size), "%total")
            return V("6", "0", TUPLE, v.length, fresh=True, opaque=True, deps=deps, count=count,
                     made=v.made)
        base = self.load("%cursor", "ptr")
        self.room(base, size)
        self.store(self.at(base, size), "%cursor", "ptr")
        if self.dry:
            self.store(self.checked("add", self.load("%total"), size), "%total")
        self.store(count, base)
        self.write(items, self.at(base, 8))
        return V("6", self.op(f"ptrtoint ptr {base} to i64"), TUPLE, v.length, fresh=True,
                 opaque=opaque, deps=deps, made=v.made)

    def write(self, items, target):
        """Store cells and copy spans from ``target`` on, into checked room."""
        for item in items:
            size = 16
            if item.span:
                size = self.op(f"mul i64 {item.t}, 16")
                source = self.at(self.op(f"inttoptr i64 {item.p} to ptr"), 8)
                self.emit(f"call void @llvm.memcpy.p0.p0.i64(ptr {target}, ptr {source}, "
                          f"i64 {size}, i1 false)")
            else:
                self.store_cell(item, target)
            target = self.at(target, size)

    def scratch(self, node, size):
        self.used += size
        self.unit.peak = max(self.unit.peak, self.used)
        if self.used > SCRATCH:
            self.refuse(node, "temporary tuples exceed the scratch limit")

    def read(self, node, v):
        v = self.cell(node, v)
        self.readable(node, v)
        return v

    def elements(self, node, v):
        """The parts of a tuple: its cells if their number is fixed, else one span."""
        if v.parts is not None:
            return v.parts
        if v.src and v.src[0] == "items":
            return v.src[1]
        if v.length is not None and not v.opaque:
            base = self.op(f"inttoptr i64 {v.p} to ptr")
            return tuple(V(*self.load_cell(self.at(base, 8 + 16 * i)), fresh=v.fresh and not v.flat,
                           deps=v.deps)
                         for i in range(v.length))
        self.depends(v)
        self.spans = True
        return (V(self.length(v), v.p, span=True, fresh=v.fresh, opaque=v.opaque, deps=v.deps,
                  flat=v.flat),)

    def merge(self, node, sides):
        """Join two ``(value, label, lines)`` branch results into one value.

        Virtual tuples of equal shape stay virtual, so their leaves are joined.
        """
        leaves = []

        def alike(x, y):
            return len(x) == len(y) and all(a.span == b.span for a, b in zip(x, y))

        def join(a, b):
            if a.pending is not None or b.pending is not None:
                if (a.pending is None or b.pending is None or a.extended != b.extended
                        or not alike(a.pending, b.pending)):
                    self.refuse(node, "branches extend the accumulator differently")
                pending = [join(x, y) for x, y in zip(a.pending, b.pending)]
                base = join(replace(a, pending=None), replace(b, pending=None))
                return lambda out: replace(base(out), extended=a.extended,
                                           pending=tuple(part(out) for part in pending))
            if a.parts is not None and b.parts is not None and alike(a.parts, b.parts):
                parts = [join(x, y) for x, y in zip(a.parts, b.parts)]
                return lambda out: V(tag=TUPLE, length=a.length if a.length == b.length else None,
                                     made=a.made, parts=tuple(part(out) for part in parts))
            leaves.append((a, b))
            index = len(leaves) - 1
            return lambda out: out[index]

        rebuild = join(sides[0][0], sides[1][0])
        cells, ends = [], []
        for side, (_, block) in enumerate(sides):
            self.label, self.lines = block
            cells.append([self.cell(node, leaf[side]) for leaf in leaves])
            ends.append((self.label, self.lines))
        unsized = [a.opaque or b.opaque for a, b in zip(*cells)]
        for side, block in enumerate(ends):
            self.label, self.lines = block
            cells[side] = [replace(v, count=self.length(v)) if need and not v.span else v
                           for v, need in zip(cells[side], unsized)]
        label = self.new_label()
        for _, lines in ends:
            lines.append(f"br label %{label}")
        self.open(label)

        def phi(a, b):
            return self.op(f"phi i64 [ {a}, %{ends[0][0]} ], [ {b}, %{ends[1][0]} ]")

        out = []
        for a, b in zip(*cells):
            out.append(V(phi(a.t, b.t), phi(a.p, b.p), a.tag if a.tag == b.tag else None,
                a.length if a.length == b.length else None, src=a.src if a.src == b.src else None,
                fresh=a.fresh or b.fresh, opaque=a.opaque or b.opaque, deps=a.deps | b.deps,
                span=a.span, flat=(a.flat or not a.fresh) and (b.flat or not b.fresh), count=None if a.count is None else phi(a.count, b.count)))
        return rebuild(out)

    # -- evaluation

    def value(self, node, env, guards, temp=False):
        """Evaluate ``node``; None means control never gets past it."""
        if node.op == "if":
            flag = self.condition(node, env, guards)
            if flag is None:
                return None
            flag, src = flag
            ends = self.split(flag,
                lambda: self.value(node.kids[1], env, guards | {src}, temp),
                lambda: self.value(node.kids[2], env, guards, temp))
            live = [end for end in ends if end[0] is not None]
            if not live:
                return None
            self.used = max(state[0] for _, state, _ in live)
            self.variable = any(state[1] for _, state, _ in live)
            self.facts = frozenset.intersection(*(state[2] for _, state, _ in live))
            if len(live) == 2:
                return self.merge(node, [(v, block) for v, _, block in live])
            v, _, (self.label, self.lines) = live[0]
            return v
        if node.op == "let":
            env = self.bind(node, env, guards)
            return None if env is None else self.value(node.kids[1], env, guards, temp)
        if node.op == "lit":
            v = self.module.literal(_decode(node.data))
            if v is None:
                self.refuse(node, "literal outside the supported domain")
            return replace(v, parts=v.src[1]) if temp and v.tag == TUPLE else v
        if node.op == "arg":
            if node.data not in env:
                self.refuse(node, "unknown name")
            return env[node.data]
        kids = []
        for kid in node.kids:
            v = self.value(kid, env, guards, node.op == "tuple" and node.data == "concat")
            if v is None:
                return None
            kids.append(v)
        self.guards = guards
        result = getattr(self, f"op_{node.op}")(node, kids, temp)
        self.limit(node)
        return result

    def condition(self, node, env, guards):
        v = self.value(node.kids[0], env, guards)
        if v is None:
            return None
        self.readable(node, v)
        v = self.require(node, self.cell(node, v), BOOL, "bool", "if")
        if v.src and v.src[0] == "guard":
            self.unit.pairs.add(tuple(map(self.unit.params.index, v.src[1:])))
        else:
            self.depends(v)
        return self.op(f"icmp ne i64 {v.p}, 0"), v.src

    def bind(self, node, env, guards):
        if node.data in env:
            self.refuse(node, "let name is already in scope")
        v = self.value(node.kids[0], env, guards)
        return None if v is None else {**env, node.data: v}

    def op_fail(self, node, kids, temp):
        self.ret(2)

    def op_int(self, node, kids, temp):
        return self.require(node, kids[0], INT, "int", node.data)

    def op_tuple(self, node, kids, temp):
        if node.data in ("len", "item", "slice"):
            return self.indexable(node, kids[0], node.data)
        return self.require(node, kids[0], TUPLE, "tuple", node.data)

    def op_len(self, node, kids, temp):
        v = self.indexable(node, self.cell(node, kids[0]), "len")
        self.readable(node, v)
        count = self.count(v.p)
        self.depends(v)
        self.unless(self.op(f"icmp sge i64 {count}, 0"), lambda: self.ret(2))
        src = ("len", v.src[1]) if v.src and v.src[0] == "param" else None
        return V("3", count, INT, src=src, deps=v.deps)

    def op_item(self, node, kids, temp):
        v = self.indexable(node, self.read(node, kids[0]), "item")
        index = self.require(node, self.read(node, kids[1]), INT, "int", "item")
        count = self.count(v.p)
        if (v.src and index.src and v.src[0] == index.src[0] == "param"
                and ("guard", index.src[1], v.src[1]) in self.guards):
            self.unit.pairs.add(tuple(map(self.unit.params.index, (index.src[1], v.src[1]))))
        else:
            self.depends(v)
            self.depends(index)
        self.unless(self.op(f"icmp ult i64 {index.p}, {count}"), lambda: self.error(
            node, "out_of_range", index=index, length=V("3", count, INT), operation="item"))
        src = None
        if v.src and v.src[0] == "param":
            src = "child", v.src[1]
            if index.src and index.src[0] == "param":
                self.facts |= {(index.src[1], v.src[1])}
        offset = self.op(f"add i64 {self.op(f'mul i64 {index.p}, 16')}, 8")
        base = self.op(f"inttoptr i64 {v.p} to ptr")
        return V(*self.load_cell(self.at(base, offset)), fresh=v.fresh and not v.flat, opaque=v.opaque,
                 deps=v.deps | index.deps, src=src)

    def op_slice(self, node, kids, temp):
        """Some items of a tuple, which are copied only where they are needed."""
        v = self.read(node, kids[0])
        start, stop = self.integers(node, kids[1:])
        if v.tag != TUPLE:
            self.refuse(node, "a slice of an unchecked operand")
        for one in (v, start, stop):
            self.depends(one)
        count = self.count(v.p)
        # Without a sign, a number below 0 is larger than every count.
        ordered = self.op(f"icmp ule i64 {start.p}, {stop.p}")
        inside = self.op(f"icmp ule i64 {stop.p}, {count}")
        self.unless(self.op(f"and i1 {ordered}, {inside}"), lambda: self.error(
            node, "out_of_range", length=V("3", count, INT), operation="slice", start=start, stop=stop))
        self.spans = True
        part = V(self.op(f"sub i64 {stop.p}, {start.p}"),
                 self.op(f"add i64 {v.p}, {self.op(f'mul i64 {start.p}, 16')}"), span=True,
                 fresh=v.fresh, opaque=v.opaque, deps=v.deps | start.deps | stop.deps, flat=v.flat)
        v = V(tag=TUPLE, parts=(part,), made=node)
        return v if temp else self.cell(node, v)

    def integers(self, node, kids):
        for v in kids:
            self.readable(node, v)
            if v.tag != INT:
                self.refuse(node, "arithmetic on an unchecked operand")
        return kids

    def arithmetic(self, node, kids, temp, operation):
        a, b = self.integers(node, kids)
        src = None
        if operation == "add":
            for x, y in ((a, b), (b, a)):
                if (x.src and y.src and x.src[0] == "param" and y.src[0] == "lit" and y.src[1] > 0):
                    src = "advance", x.src[1], y.src[1]
        if src:  # overflows only if a step of at least this size would
            self.unit.adds.add((self.unit.params.index(src[1]), src[2]))
        else:
            self.depends(a)
            self.depends(b)
        return V("3", self.checked(operation, a.p, b.p, "s"), INT, src=src, deps=a.deps | b.deps)

    op_add = partialmethod(arithmetic, operation="add")
    op_sub = partialmethod(arithmetic, operation="sub")
    op_mul = partialmethod(arithmetic, operation="mul")

    def boolean(self, flag, operands, src=None):
        a, b = operands
        return V("2", self.op(f"zext i1 {flag} to i64"), BOOL, src=src, deps=a.deps | b.deps)

    def op_lt(self, node, kids, temp):
        a, b = self.integers(node, kids)
        src = None
        if a.src and b.src and a.src[0] == "param" and b.src[0] == "len":
            src = "guard", a.src[1], b.src[1]
        return self.boolean(self.op(f"icmp slt i64 {a.p}, {b.p}"), (a, b), src)

    def op_eq(self, node, kids, temp):
        a, b = (self.read(node, v) for v in kids)
        self.module.uses_eq = True
        self.below(node, EQUAL_STACK)
        self.depends(a)
        self.depends(b)
        result = self.op(f"call i32 @equal(i64 {a.t}, i64 {a.p}, i64 {b.t}, i64 {b.p})")
        self.unless(self.op(f"icmp ne i32 {result}, 2"), lambda: self.ret(2))
        return self.boolean(self.op(f"icmp eq i32 {result}, 1"), (a, b))

    def op_mk(self, node, kids, temp):
        v = V(tag=TUPLE, length=len(kids), parts=tuple(kids), made=node)
        return v if temp else self.cell(node, v)

    def op_concat(self, node, kids, temp):
        left, right = kids
        if left.tag != TUPLE or right.tag != TUPLE:
            self.refuse(node, "concatenation of unchecked operands")
        if right.pending is not None:
            self.refuse(node, "the accumulator can only be extended on the right")
        if left.pending is not None:
            return replace(left, pending=left.pending + self.elements(node, right),
                           extended=True, src=None)
        parts = self.elements(node, left) + self.elements(node, right)
        length = None if any(part.span for part in parts) else len(parts)
        v = V(tag=TUPLE, length=length, parts=parts, made=node)
        return v if temp else self.cell(node, v)

    def op_call(self, node, kids, temp):
        if node.data == self.unit.name:
            self.refuse(node, "recursion that is not a tail call")
        args = [self.cell(node, v) for v in kids]
        callee = self.unit.units.get(node.data)
        if callee is None:
            self.site(node)
            self.ret(3)
            return None
        if len(args) != len(callee.params):
            self.refuse(node, "call with the wrong number of arguments")
        if callee.limited and not self.relies:
            self.refuse(node, "calls a function whose result has a limit and not a known size")
        for index, v in enumerate(args):
            self.readable(node, v)
            if index in callee.sensitive:
                self.depends(v)
        self.widest = max(self.widest, len(args))
        for index, v in enumerate(args):
            self.store_cell(v, self.at("%callargs", 16 * index))
        if callee.dynamic:
            self.variable = True
        fresh = callee.dynamic or callee.peak > 0 or any(v.fresh for v in args)
        deps = frozenset().union(*(v.deps for v in args))
        if self.dry and callee.dynamic:
            self.below(node, callee.size_need)
            self.status(f"@size{callee.number}"
                        "(ptr %callargs, ptr %used, ptr %growth, ptr %callshape, ptr %err)")
            self.store(self.checked("add", self.load("%total"), self.load("%used")), "%total")
            tag, length = self.load_cell("%callshape")
            return V(tag, fresh=fresh, opaque=True, deps=deps, count=length)
        # The callee runs once, here, and reports how many bytes it took.
        self.below(node, callee.run_need)
        if not callee.dynamic:
            self.scratch(node, callee.peak)
        base = self.load("%cursor", "ptr")
        self.status(f"@run{callee.number}"
                    f"(ptr %callargs, ptr {base}, i64 %end, ptr %callroot, ptr %err, ptr %used)")
        taken = self.load("%used")
        self.store(self.at(base, taken), "%cursor", "ptr")
        if self.dry:
            self.store(self.checked("add", self.load("%total"), taken), "%total")
        return V(*self.load_cell("%callroot"), fresh=fresh, opaque=callee.dynamic, deps=deps)

    def status(self, call):
        result = self.op(f"call i32 {call}")
        self.unless(self.op(f"icmp eq i32 {result}, 0"), lambda: self.ret(result))

    # -- tail position and the loop

    def tail(self, node, env, guards):
        unit = self.unit
        if node.op == "if":
            flag = self.condition(node, env, guards)
            if flag is None:
                return
            flag, src = flag
            self.split(flag, lambda: self.tail(node.kids[1], env, guards | {src}),
                       lambda: self.tail(node.kids[2], env, guards))
        elif node.op == "let":
            env = self.bind(node, env, guards)
            if env is not None:
                self.tail(node.kids[1], env, guards)
        elif unit.prefix and resumes(node, unit.name):
            left = self.value(node.kids[0], env, guards)
            if left is None:
                return
            if left.tag != TUPLE or left.pending is not None:
                self.refuse(node, "a prefix recursion needs a tuple prefix")
            self.step(node.kids[1].kids[0], env, guards, self.elements(node, left))
        elif node.op == "call" and node.data == unit.name:
            if unit.prefix:
                self.refuse(node, "every self call of a prefix recursion must follow a prefix")
            self.step(node, env, guards)
        else:
            v = self.value(node, env, guards, unit.prefix)
            if v is not None:
                self.leave(node, v)

    def step(self, node, env, guards, prefix=None):
        args = []
        for kid in node.kids:
            args.append(self.value(kid, env, guards))
            if args[-1] is None:
                return
        self.again(node, args, guards, prefix)

    def accumulator(self):
        """The tuple that a loop extends, as it was on entry."""
        if self.unit.prefix:
            return self.module.literal(())
        return self.parameters[self.unit.acc]

    def append(self, node, v):
        """Write the accumulator's pending cells and count them."""
        if not v.pending:
            return
        items = [item if item.span else self.cell(node, item) for item in v.pending]
        added = self.total(items)
        before = self.load("%appended")
        after = self.checked("add", before, added)
        if not self.dry:
            write, done = self.new_label(), self.new_label()
            self.cond(self.op(f"icmp ne i64 {after}, 0"), write, done)  # else no area exists
            self.open(write)
            source = self.op(f"inttoptr i64 {v.p} to ptr")
            length = self.load(source)
            count = self.checked("add", length, after)
            self.room("%store", self.area(count))
            first, rest = self.new_label(), self.new_label()
            self.cond(self.op(f"icmp eq i64 {before}, 0"), first, rest)
            self.open(first)
            self.emit(f"call void @llvm.memcpy.p0.p0.i64(ptr {self.at('%store', 8)}, "
                      f"ptr {self.at(source, 8)}, i64 {self.op(f'mul i64 {length}, 16')}, i1 false)")
            self.jump(rest)
            self.open(rest)
            end = self.op(f"add i64 {length}, {before}")
            self.write(items, self.at("%store", self.op(f"add i64 {self.op(f'mul i64 {end}, 16')}, 8")))
            self.store(count, "%store")
            self.jump(done)
            self.open(done)
        self.store(after, "%appended")

    def again(self, node, args, guards, prefix):
        """A self call: prove the step, extend the accumulator, loop."""
        unit = self.unit
        if self.rest:  # the bound has failed, so no step is left
            self.ret(2)
            return
        if len(args) != len(unit.params):
            self.refuse(node, "call with the wrong number of arguments")
        unit.variable = unit.variable or self.variable
        for index, v in enumerate(args):
            if index != unit.acc and (v.fresh or v.opaque or v.pending is not None
                                      or v.parts is not None):
                raise Refused(unit.name, (v.made or node).at, "a step passes on a value it built")
        acc = None if unit.acc is None else args[unit.acc]
        if unit.acc is not None and (acc.pending is None or not acc.extended):
            self.refuse(node, "every step must extend one accumulator parameter")
        proofs = {}  # what bounds the loop -> the literal step
        for i, name in enumerate(unit.params):
            src = args[i].src
            if unit.descent:
                if src == ("child", name):
                    proofs[i] = None
            elif src and src[0] == "advance" and src[1] == name:
                for e, bound in enumerate(unit.params):
                    proven = (name, bound) in self.facts if unit.prefix else (
                        ("guard", name, bound) in guards)
                    if proven and args[e].src == ("param", bound):
                        proofs[i, e] = src[2]
        if not proofs and (unit.prefix or not unit.endless):
            self.refuse(node, "no parameter is replaced by its own item" if unit.descent else
                        "no parameter advances by a positive literal up to the "
                        "length of an unchanged parameter")
        unit.bounds = set(proofs) if unit.bounds is None else unit.bounds & set(proofs)
        if not unit.bounds and (unit.prefix or not unit.endless):
            self.refuse(node, "self calls disagree about what ends the loop")
        unit.changed |= {index for index, v in enumerate(args)
                         if v.src != ("param", unit.params[index])}
        if unit.prefix:  # the hosted machine keeps each of these calls waiting
            calls = self.checked("add", self.load("%calls"), 1)
            self.unless(self.op(f"icmp ult i64 {calls}, {DEEPEST}"), lambda: self.ret(2))
            self.store(calls, "%calls")
            self.append(node, replace(self.accumulator(), pending=prefix))
        elif not unit.descent:
            if unit.bounds:
                i, e = min(unit.bounds)
                unit.steps.add(proofs[i, e])
                if self.dry and not self.closed:
                    self.estimate(acc, i, e, proofs[i, e])
            self.append(node, acc)
            args = [self.parameters[index] if index == unit.acc else v
                    for index, v in enumerate(args)]
            if self.closed:
                args[i] = V("3", self.all_steps(i, e, proofs[i, e]), INT)
        self.arrive(args)
        self.jump("rest" if self.closed else "loop")

    def arrive(self, args):
        for v, (incoming_t, incoming_p) in zip(args, self.incoming):
            incoming_t.append(f"[ {v.t}, %{self.label} ]")
            incoming_p.append(f"[ {v.p}, %{self.label} ]")

    def steps_left(self, i, e, step):
        """How often a parameter below the bound can advance; at least once."""
        remaining = self.op(f"sub i64 {self.count(self.parameters[e].p)}, {self.parameters[i].p}")
        steps = self.op(f"udiv i64 {self.op(f'sub i64 {remaining}, 1')}, {step}")
        return self.op(f"add i64 {steps}, 1")

    def all_steps(self, i, e, step):
        """Count every step from the first one; return the index after the last."""
        steps = self.steps_left(i, e, step)
        self.store(self.checked("mul", steps, self.load("%total")), "%total")
        self.store(self.checked("mul", steps, self.load("%appended")), "%appended")
        before = self.op(f"mul i64 {self.op(f'sub i64 {steps}, 1')}, {step}")
        last = self.op(f"add i64 {self.parameters[i].p}, {before}")
        return self.checked("add", last, step, "s")

    def estimate(self, acc, i, e, step):
        """Refuse sizes that do not fit 64 bits before any further step runs."""
        steps = self.steps_left(i, e, step)
        total = self.load("%total")
        each = self.op(f"sub i64 {total}, {self.load('%mark')}")
        added = self.total(acc.pending)
        each = self.checked("add", each, self.checked("mul", added, 16))
        size = self.checked("mul", steps, each)
        length = self.checked("add", self.count(acc.p), self.load("%appended"))
        size = self.checked("add", size, self.checked("mul", length, 16))
        self.checked("add", size, self.checked("add", total, 8))

    def leave(self, node, v):
        if not self.unit.prefix:
            self.finish(node, v)
            return
        if v.tag != TUPLE or v.pending is not None:
            self.refuse(node, "a prefix recursion needs a tuple base")

        def after_a_prefix():
            self.finish(node, replace(self.accumulator(), pending=self.elements(node, v),
                                      extended=True))

        stepped = self.op(f"icmp ne i64 {self.load('%calls')}, 0")
        self.split(stepped, after_a_prefix, lambda: self.finish(node, v))

    def finish(self, node, v):
        """Return ``v``; with pending cells, the accumulator with them appended."""
        returned = v.pending is not None
        if returned:
            self.append(node, v)
        else:
            v = self.cell(node, v)
            if self.unit.loop:  # callers trust the reported kind and length
                self.depends(v)
        grows = self.unit.acc is not None or self.unit.prefix
        if self.dry:
            total = self.load("%total")
            appended = "0"
            if grows:
                appended = self.load("%appended")
                grown, done = self.new_label(), self.new_label()
                plain = self.label
                self.cond(self.op(f"icmp eq i64 {appended}, 0"), done, grown)
                self.open(grown)
                length = self.count(self.accumulator().p)
                area = self.area(self.checked("add", length, appended))
                more = self.checked("add", total, area)
                last = self.label
                self.jump(done)
                self.open(done)
                total = self.op(f"phi i64 [ {total}, %{plain} ], [ {more}, %{last} ]")
            self.store(total, "%bytes")
            self.store(appended, "%count")
            if returned:
                original = self.accumulator()
                tag, length = original.t, self.op(f"add i64 {self.length(original)}, {appended}")
            else:
                tag, length = v.t, self.length(v)
            self.store_cell(V(tag, length), "%shape")
            self.ret(0)
            return
        cursor = self.op(f"ptrtoint ptr {self.load('%cursor', 'ptr')} to i64")
        self.store(self.op(f"sub i64 {cursor}, {self.op('ptrtoint ptr %store to i64')}"), "%taken")
        if returned:
            # The stored copy exists only if some step appended to it.
            original = self.accumulator()
            stored = self.op("ptrtoint ptr %store to i64")
            none = self.op(f"icmp eq i64 {self.load('%appended')}, 0")
            pointer = self.op(f"select i1 {none}, i64 {original.p}, i64 {stored}")
            v = V(original.t, pointer)
        self.store_cell(v, "%root")
        self.ret(0)

    # -- routines

    def begin(self, entry):
        """Where a storing run puts its first temporary tuple."""
        unit = self.unit
        if unit.acc is None and not unit.prefix:
            return "%store"
        # Temporary tuples follow the accumulator.
        self.status(f"@size{unit.number}"
                    "(ptr %args, ptr %need, ptr %growth, ptr %callshape, ptr %err)")
        grow = self.load("%growth")
        grown, ready = self.new_label(), self.new_label()
        plain = self.label
        self.cond(self.op(f"icmp eq i64 {grow}, 0"), ready, grown)
        self.open(grown)
        original = self.module.literal(()) if unit.prefix else entry[unit.acc]
        length = self.op(f"add i64 {self.count(original.p)}, {grow}")
        after = self.at("%store", self.op(f"add i64 {self.op(f'mul i64 {length}, 16')}, 8"))
        last = self.label
        self.jump(ready)
        self.open(ready)
        return self.op(f"phi ptr [ %store, %{plain} ], [ {after}, %{last} ]")

    def build(self):
        unit = self.unit
        count = len(unit.params)
        self.parameters = [V(*self.load_cell(self.at("%args", 16 * i))) for i in range(count)]
        entry = list(self.parameters)
        for name, kind in (("cursor", "ptr"), ("total", "i64"), ("appended", "i64"), ("mark", "i64"),
                           ("used", "i64"), ("growth", "i64"), ("need", "i64"), ("calls", "i64"),
                           ("callroot", "[2 x i64]"), ("callshape", "[2 x i64]")):
            self.allocas.append(f"%{name} = alloca {kind}, align 8")
        self.store(0, "%total")
        self.store(0, "%appended")
        self.store(0, "%calls")
        start = "%scratch" if self.dry else self.begin(entry)
        self.store(start, "%cursor", "ptr")
        if unit.loop:
            self.incoming = [([], []) for _ in range(count)]
        if unit.loop and not self.closed:
            self.arrive(entry)
            self.jump("loop")
            header = self.join("loop", count)
        self.body()
        if self.closed and self.incoming[0][0]:  # one more pass, past the last step
            self.used, self.variable, self.rest = 0, False, True
            header = self.join("rest", count)
            self.body()
        if unit.loop and (self.rest or not self.closed):
            header[:0] = [f"{v} = phi i64 {', '.join(self.incoming[i][side])}" for i in range(count)
                          for side, v in enumerate((f"%t{i}", f"%p{i}"))]
            self.slots += 2 * count
        if self.slots > SMALL:
            self.alive = alive(self.blocks)
        self.limit(self.deepest or Node("mk", unit.root))
        if self.dry:
            self.allocas += [f"%scratch = alloca [{unit.peak} x i8], align 8",
                             "%base = ptrtoint ptr %scratch to i64",
                             f"%end = add i64 %base, {unit.peak}"]
            head = (f"define internal i32 @size{unit.number}"
                    "(ptr %args, ptr %bytes, ptr %count, ptr %shape, ptr %err)")
        else:
            head = (f"define internal i32 @run{unit.number}"
                    "(ptr %args, ptr %store, i64 %end, ptr %root, ptr %err, ptr %taken)")
        self.allocas.append(f"%callargs = alloca [{2 * self.widest} x i64], align 8")
        self.blocks[0][1][:0] = self.allocas
        return "\n".join([head + " {", *(
            f"{label}:\n  " + "\n  ".join(lines) for label, lines in self.blocks), "}"])

    def join(self, label, count):
        """Open the block whose parameters are phis; return its lines."""
        self.open(label)
        self.parameters = [V(f"%t{i}", f"%p{i}") for i in range(count)]
        if self.dry:  # temporaries of a finished step are dead
            self.store("%scratch", "%cursor", "ptr")
            self.store(self.load("%total"), "%mark")
        return self.lines

    def body(self):
        unit, env = self.unit, {}
        for index, (name, v) in enumerate(zip(unit.params, self.parameters)):
            v = replace(v, deps=frozenset((index,)), src=("param", name) if unit.loop else None)
            env[name] = replace(v, pending=()) if index == unit.acc else v
        self.tail(unit.tree, env, frozenset())

    def need(self):
        return self.frame() + self.deep


class Unit:
    def __init__(self, units, number, name, params, body, chunks, endless=False):
        self.endless = endless  # also accept loops that nothing proven ends
        self.reaches = None  # the call with which one prefix recursion can reach another
        self.circle = ()  # the names of the functions that call each other, if it is one of them
        self.units, self.number, self.name, self.params = units, number, name, tuple(params)
        self.root, self.tree = body, parse(name, chunks, body)
        nodes = list(walk(self.tree))
        self.calls = [n for n in nodes if n.op == "call"]
        selves = [n for n in self.calls if n.data == name]
        self.loop, self.dynamic, self.peak, self.bounds = bool(selves), bool(selves), 0, None
        self.prefix = any(resumes(n, name) for n in nodes)
        self.limited = False  # only an upper limit of its storage is known
        self.whole = False  # its result can point to all that it wrote: see native_recursion
        self.variable = False  # a step calls a function of unfixed size
        # For uniformity: parameters that checks depend on, and what a loop changes.
        self.hard, self.ints, self.adds, self.pairs = set(), set(), set(), set()
        self.changed, self.steps, self.uniform = set(), set(), False
        lets = {}
        for n in nodes:
            if n.op == "let":
                lets.setdefault(n.data, []).append(n.kids[0])
        accumulators = [] if self.prefix else [i for i, param in enumerate(self.params) if any(
            len(call.kids) == len(self.params) and extends(call.kids[i], param, lets)
            for call in selves)]
        if len(accumulators) > 1:
            raise Refused(name, selves[0].at, "more than one accumulator")
        self.acc = accumulators[0] if accumulators else None
        self.descent = self.loop and not self.prefix and self.acc is None


def ordered(units):
    """Callees before callers; bound what can wait on what.

    Recursion other than on itself is refused, and so are chains of more than
    CHAIN calls and a prefix recursion that can reach another one.
    """
    order, active = [], set()

    def visit(unit):
        if unit in order:
            return
        active.add(unit)
        unit.depth, unit.waits = 0, unit.prefix
        for call in unit.calls if not unit.circle else [one for name in unit.circle for one in units[name].calls]:
            callee = units.get(call.data)
            if callee is unit or call.data in unit.circle:
                continue
            if callee in active:
                raise Refused(unit.name, call.at, "mutual recursion")
            if len(active) > CHAIN + 1:
                raise Refused(unit.name, call.at, "calls nest too deeply")
            if callee is not None:
                visit(callee)
                unit.dynamic = unit.dynamic or callee.dynamic
                if unit.prefix and callee.waits:
                    unit.reaches = unit.reaches or call
                unit.waits = unit.waits or callee.waits
            unit.depth = max(unit.depth, 1 + (0 if callee is None else callee.depth))
            if unit.depth > CHAIN:
                raise Refused(unit.name, call.at, "calls nest too deeply")
        active.remove(unit)
        order.append(unit)

    for unit in units.values():
        visit(unit)
    return order


def circles(units):
    """Mark the functions that call each other."""
    def reached(name):
        found, left = set(), [name]
        while left:
            new = {call.data for call in units[left.pop()].calls if call.data in units} - found
            found |= new
            left += new
        return found

    below = {name: reached(name) for name in units}
    for name, unit in units.items():
        circle = tuple(sorted(one for one in below[name] if name in below[one]))
        unit.circle = circle if len(circle) > 1 else ()


def uniform(unit):
    """Whether every step of a loop takes the same path and the same bytes."""
    if unit.prefix or unit.descent or unit.variable:
        return False
    if not unit.bounds:  # None: no step was emitted; empty: nothing proven ends the loop
        return unit.bounds is None
    index = min(unit.bounds)[0]
    depended = unit.hard | (unit.ints - {index})
    for pair in unit.pairs - {min(unit.bounds)}:
        depended.update(pair)
    depended.update(i for i, step in unit.adds if i != index or step > min(unit.steps))
    return not depended & (unit.changed | {unit.acc})


def routines(module, unit):
    """The internal size and run routines, bounding the stack each one needs."""
    body = Body(module, unit, False)
    run = body.build()
    if unit.endless:  # a loop that takes no storage has a result of fixed size
        unit.dynamic = unit.loop and (not unit.descent or unit.peak > 0)
    unit.dynamic = unit.dynamic or body.spans or any(  # only now is this known of the callees
        unit.units[call.data].dynamic for call in unit.calls
        if call.data != unit.name and call.data in unit.units)
    unit.sensitive = frozenset(range(len(unit.params)) if unit.loop else unit.hard)
    unit.run_need = body.need()
    last = body.deepest or Node("mk", unit.root)
    if unit.dynamic:
        unit.uniform = unit.loop and uniform(unit)
        sizer = Body(module, unit, True)
        size = sizer.build()
        unit.size_need = sizer.need()
    else:  # run it on a scratch buffer
        size = f"""define internal i32 @size{unit.number}(ptr %args, ptr %bytes, ptr %count, ptr %shape, ptr %err) {{
entry:
  %scratch = alloca [{unit.peak} x i8], align 8
  %base = ptrtoint ptr %scratch to i64
  %end = add i64 %base, {unit.peak}
  %root = alloca [2 x i64], align 8
  store i64 0, ptr %count
  %s = call i32 @run{unit.number}(ptr %args, ptr %scratch, i64 %end, ptr %root, ptr %err, ptr %bytes)
  ret i32 %s
}}"""
        unit.size_need = unit.peak + OVERHEAD + unit.run_need
    if unit.loop and unit.dynamic:  # the run calls the size routine first
        unit.run_need = max(unit.run_need, body.frame() + unit.size_need)
    if OVERHEAD + max(unit.size_need, unit.run_need) > STACK - RESERVE:
        raise Refused(unit.name, last.at, "the native stack bound would be exceeded")
    return [size, run]


def public(unit):
    """``size``, ``call`` and ``limited``; the last skips only the capacity comparison."""
    n, count = unit.number, len(unit.params)
    checks = [line for i in range(count) for line in (
        f"  %g{i} = getelementptr i8, ptr %args, i64 {16 * i}  %t{i} = load i64, ptr %g{i}",
        f"  %c{i} = icmp eq i64 %t{i}, {OTHER}  br i1 %c{i}, label %bad, label %k{i}", f"k{i}:")]
    bad = "bad:\n  ret i32 2" if count else ""
    enter = "\n".join(["entry:", "  %count = alloca i64, align 8",
                       "  %bytes = alloca i64, align 8",
                       "  %shape = alloca [2 x i64], align 8", *checks])
    size = f"call i32 @size{n}(ptr %args, ptr %bytes, ptr %count, ptr %shape, ptr %err)"
    compare = """  %need = load i64, ptr %bytes  %fits = icmp ule i64 %need, %capacity
  br i1 %fits, label %go, label %full
full:
  ret i32 4
go:
"""
    calls = [f"""define i32 @native_{name}_{n}(ptr %args, ptr %store, i64 %capacity, ptr %root, ptr %err) {{
{enter}
  %s = {size}
  %ok = icmp eq i32 %s, 0  br i1 %ok, label %sized, label %failed
failed:
  ret i32 %s
sized:
{compared}  %first = ptrtoint ptr %store to i64
  %end = call i64 @llvm.uadd.sat.i64(i64 %first, i64 %capacity)
  %r = call i32 @run{n}(ptr %args, ptr %store, i64 %end, ptr %root, ptr %err, ptr %bytes)
  ret i32 %r
{bad}
}}""" for name, compared in (("call", compare), ("limited", ""))]
    return "\n".join([f"""define i32 @native_size_{n}(ptr %args, ptr %out, ptr %err) {{
{enter}
  %s = call i32 @size{n}(ptr %args, ptr %out, ptr %count, ptr %shape, ptr %err)
  ret i32 %s
{bad}
}}""", *calls])


# Structural equality with an explicit stack; 2 means nested too deeply.
EQUAL = f"""
define internal i32 @equal(i64 %t0, i64 %p0, i64 %u0, i64 %q0) {{
entry:
  %stack = alloca [{NESTING} x {{ i64, i64, i64 }}], align 8
  br label %compare
compare:
  %t = phi i64 [ %t0, %entry ], [ %nt, %resume ]  %p = phi i64 [ %p0, %entry ], [ %np, %resume ]
  %u = phi i64 [ %u0, %entry ], [ %nu, %resume ]  %q = phi i64 [ %q0, %entry ], [ %nq, %resume ]
  %depth = phi i64 [ 0, %entry ], [ %left, %resume ]
  %sametag = icmp eq i64 %t, %u     br i1 %sametag, label %tagged, label %differ
tagged:
  %samebits = icmp eq i64 %p, %q    br i1 %samebits, label %next, label %deeper
deeper:
  %immediate = icmp ult i64 %t, {STR}   br i1 %immediate, label %differ, label %boxed
boxed:
  %a = inttoptr i64 %p to ptr       %b = inttoptr i64 %q to ptr
  %n = load i64, ptr %a             %m = load i64, ptr %b
  %samecount = icmp eq i64 %n, %m   br i1 %samecount, label %content, label %differ
content:
  %first = getelementptr i8, ptr %a, i64 8  %second = getelementptr i8, ptr %b, i64 8
  %tuple = icmp eq i64 %t, {TUPLE}  br i1 %tuple, label %items, label %text
text:
  %c = call i32 @memcmp(ptr %first, ptr %second, i64 %n)
  %sametext = icmp eq i32 %c, 0     br i1 %sametext, label %next, label %differ
items:
  %empty = icmp eq i64 %n, 0        br i1 %empty, label %next, label %room
room:
  %fits = icmp ult i64 %depth, {NESTING}    br i1 %fits, label %push, label %deep
push:
  %slot = getelementptr {{ i64, i64, i64 }}, ptr %stack, i64 %depth
  %x = ptrtoint ptr %first to i64   store i64 %x, ptr %slot
  %y = ptrtoint ptr %second to i64  %slot1 = getelementptr i8, ptr %slot, i64 8
  store i64 %y, ptr %slot1
  %slot2 = getelementptr i8, ptr %slot, i64 16  store i64 %n, ptr %slot2
  %pushed = add i64 %depth, 1       br label %next
next:
  %open = phi i64 [ %depth, %tagged ], [ %depth, %text ], [ %depth, %items ], [ %pushed, %push ]
  %finished = icmp eq i64 %open, 0  br i1 %finished, label %same, label %resume
resume:
  %top = sub i64 %open, 1
  %frame = getelementptr {{ i64, i64, i64 }}, ptr %stack, i64 %top
  %f1 = getelementptr i8, ptr %frame, i64 8     %f2 = getelementptr i8, ptr %frame, i64 16
  %l = load i64, ptr %frame         %lp = inttoptr i64 %l to ptr
  %r = load i64, ptr %f1            %rp = inttoptr i64 %r to ptr
  %nt = load i64, ptr %lp           %lp1 = getelementptr i8, ptr %lp, i64 8
  %np = load i64, ptr %lp1          %nu = load i64, ptr %rp
  %rp1 = getelementptr i8, ptr %rp, i64 8       %nq = load i64, ptr %rp1
  %l2 = add i64 %l, 16              store i64 %l2, ptr %frame
  %r2 = add i64 %r, 16              store i64 %r2, ptr %f1
  %rest = load i64, ptr %f2         %rest2 = sub i64 %rest, 1
  store i64 %rest2, ptr %f2         %last = icmp eq i64 %rest2, 0
  %left = select i1 %last, i64 %top, i64 %open  br label %compare
differ:
  ret i32 0
same:
  ret i32 1
deep:
  ret i32 2
}}
declare i32 @memcmp(ptr, ptr, i64)
"""


def translate(functions):
    return image(functions)


def image(functions, endless=False, second=None, circle=False):
    """``endless`` also accepts self tail calls without a proven end: see native_programs.

    ``second`` may still give the routines of a function that is refused here: see
    native_contracts. With ``circle`` it also gets the functions that call each other.
    """
    units = {}
    for number, (name, (params, body, chunks)) in enumerate(sorted(functions.items())):
        units[name] = Unit(units, number, name, params, body, chunks, endless)
    module, code, sizing = Module(), [], {}
    if circle:
        circles(units)
    for unit in ordered(units):
        try:
            if unit.circle:
                raise Refused(unit.name, unit.tree.at, "mutual recursion")
            if unit.reaches:
                raise Refused(unit.name, unit.reaches.at, "one prefix recursion can reach another")
            code += routines(module, unit)
        except Refused as error:
            if second is None:
                raise
            params, body, chunks = functions[unit.name]
            again = Unit(units, unit.number, unit.name, params, body, chunks, endless)
            again.depth, again.waits, again.circle = unit.depth, unit.waits, unit.circle
            units[unit.name] = unit = again
            code += second(module, unit, error)
        code.append(public(unit))
        callees = [call.data for call in unit.calls if call.data != unit.name and call.data in units]
        closed = (not unit.loop or unit.uniform) and all(sizing[c] not in ("dry-run", "limited") for c in callees)
        if unit.limited:
            sizing[unit.name] = "limited"
            continue
        sizing[unit.name] = ("closed" if closed else "dry-run") if unit.dynamic else "fixed"
    embedded = "".join(f"\\{byte:02X}" for byte in digest(functions))
    declarations = [f"declare {{ i64, i1 }} @llvm.{name}.with.overflow.i64(i64, i64)"
                    for name in ("uadd", "umul", "sadd", "ssub", "smul")]
    ir = "\n".join([f'@native_digest = constant [32 x i8] c"{embedded}", align 8', *module.constants,
        *declarations, "declare i64 @llvm.uadd.sat.i64(i64, i64)", "declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)",
        *(["declare void @llvm.memmove.p0.p0.i64(ptr, ptr, i64, i1)"] if module.moves else []),
        *([EQUAL] if module.uses_eq else []), *code, ""])
    return Image(ir, {name: (f"native_size_{u.number}", f"native_call_{u.number}")
                      for name, u in units.items()}, sizing,
                 {name: f"native_limited_{u.number}" for name, u in units.items()})
