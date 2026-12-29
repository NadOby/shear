"""GH-274: translate admitted SHEAR chunks to heapless LLVM IR.

Each function becomes a size routine, a dry run that counts the bytes its tuples
take, and a call routine that repeats it in caller storage. Self tail calls
become loops: the accumulator grows in place, everything else a step passes on
must be borrowed. The interface is in tests/native_functions_acceptance.py.
"""
import ctypes
from dataclasses import dataclass, replace
from hashlib import sha256

from shear import EntityID
from shear.canonical import CanonicalNode, canonical_serialize, canonicalize
from shear.lang import _decode

NONE, BOOL, INT, STR, ENTITY, TUPLE, OTHER = range(1, 8)
KINDS = "none", "bool", "int", "str", "entity_id", "tuple"
SCRATCH = 2048  # bytes of temporary tuples one size routine may keep on its frame
NESTING = 128  # tuple levels that equality can have open at once


class Refused(Exception):
    """``function`` cannot be translated because of the instruction at ``node``."""

    def __init__(self, function, node, message):
        super().__init__(message)
        self.function, self.node = function, node


@dataclass(frozen=True)
class Image:
    ir: str
    symbols: dict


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


def extends(node, name, lets, concatenated=False):
    """Whether ``node`` can be a concatenation onto parameter ``name``."""
    if node.op == "arg":
        if node.data in lets:  # sibling branches may bind one name differently
            return any(extends(bound, name, lets, concatenated) for bound in lets[node.data])
        return concatenated and node.data == name
    if node.op == "concat":
        return extends(node.kids[0], name, lets, True)
    if node.op == "tuple":
        return extends(node.kids[0], name, lets, concatenated)
    branches = node.kids[1:] if node.op in ("if", "let") else ()
    return any(extends(kid, name, lets, concatenated)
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


class Module:
    def __init__(self):
        self.constants, self.names, self.uses_eq = [], {}, False

    def constant(self, key, kind, body):
        if key not in self.names:
            self.names[key] = f"@c{len(self.names)}"
            self.constants.append(f"{self.names[key]} = private constant {kind} {body}, align 8")
        return f"ptrtoint (ptr {self.names[key]} to i64)"

    def text(self, tag, value):
        data = value.encode("utf-8", "surrogatepass")
        escaped = "".join(f"\\{byte:02X}" for byte in data)
        return V(str(tag), self.constant(
            ("text", data), f"{{ i64, [{len(data)} x i8] }}",
            f'{{ i64 {len(data)}, [{len(data)} x i8] c"{escaped}" }}'), tag)

    def literal(self, value):
        """The constant for a literal, or None outside the supported domain."""
        if isinstance(value, CanonicalNode) and value[1] == "entity_id":
            value = EntityID(value[2])
        if value is None:
            return V(tag=NONE)
        if type(value) is bool:
            return V("2", str(int(value)), BOOL)
        if type(value) is int and -2**63 <= value < 2**63:
            return V("3", str(value), INT, src=("lit", value))
        if type(value) is str:
            return self.text(STR, value)
        if type(value) is EntityID:
            return self.text(ENTITY, value.value)
        if type(value) is not tuple:
            return None
        items = tuple(map(self.literal, value))
        if None in items:
            return None
        cells = ", ".join(f"{{ i64, i64 }} {{ i64 {v.t}, i64 {v.p} }}" for v in items)
        pointer = self.constant(
            ("tuple", cells), f"{{ i64, [{len(items)} x {{ i64, i64 }}] }}",
            f"{{ i64 {len(items)}, [{len(items)} x {{ i64, i64 }}] [{cells}] }}")
        return V("6", pointer, TUPLE, len(items), src=("items", items))


class Body:
    """One LLVM routine: the dry run of a function, or its storing run."""

    def __init__(self, module, unit, dry):
        self.module, self.unit, self.dry = module, unit, dry
        self.blocks, self.allocas, self.registers, self.labels = [], [], 0, 0
        self.used, self.variable = 0, False  # static scratch bytes and unsized calls so far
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
        self.registers += 1
        self.emit(f"%v{self.registers} = {expression}")
        return f"%v{self.registers}"

    def alloca(self, kind):
        self.registers += 1
        self.allocas.append(f"%v{self.registers} = alloca {kind}, align 8")
        return f"%v{self.registers}"

    def jump(self, label):
        self.emit(f"br label %{label}")

    def cond(self, flag, yes, no):
        self.emit(f"br i1 {flag}, label %{yes}, label %{no}")

    def unless(self, flag, failure):
        """Continue if ``flag``; otherwise run ``failure``, which must return."""
        good, bad = self.new_label(), self.new_label()
        self.cond(flag, good, bad)
        self.open(bad)
        failure()
        self.open(good)

    def ret(self, status):
        self.emit(f"ret i32 {status}")

    def at(self, base, offset):
        return self.op(f"getelementptr i8, ptr {base}, i64 {offset}")

    def load(self, pointer, kind="i64"):
        return self.op(f"load {kind}, ptr {pointer}")

    def store(self, value, pointer, kind="i64"):
        self.emit(f"store {kind} {value}, ptr {pointer}")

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
        pointer = self.module.text(STR, KINDS[0]).p
        for number, name in enumerate(KINDS[1:], 2):
            same = self.op(f"icmp eq i64 {tag}, {number}")
            pointer = self.op(f"select i1 {same}, i64 {self.module.text(STR, name).p}, i64 {pointer}")
        return V("4", pointer, STR)

    def require(self, node, v, tag, expected, operation):
        if v.tag == tag:
            return v
        self.readable(node, v)
        self.unless(self.op(f"icmp eq i64 {v.t}, {tag}"), lambda: self.error(
            node, "wrong_kind", expected=expected, got=self.kind(v.t), operation=operation))
        return replace(v, tag=tag)

    def indexable(self, node, v, operation):
        if v.tag != TUPLE:
            self.readable(node, v)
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
        items = [self.cell(node, part) for part in v.parts]
        size = 8 + 16 * len(items)
        self.used += size
        self.unit.peak = max(self.unit.peak, self.used)
        base = self.load("%cursor", "ptr")
        self.store(self.at(base, size), "%cursor", "ptr")
        if self.dry:
            self.store(self.checked("add", self.load("%total"), size), "%total")
        self.store(len(items), base)
        for index, item in enumerate(items):
            self.store_cell(item, self.at(base, 8 + 16 * index))
        return V("6", self.op(f"ptrtoint ptr {base} to i64"), TUPLE, len(items), fresh=True,
                 opaque=any(item.opaque for item in items))

    def read(self, node, v):
        self.readable(node, v)
        return self.cell(node, v)

    def elements(self, node, v):
        """The cells of a tuple whose length is fixed."""
        if v.parts is not None:
            return v.parts
        if v.src and v.src[0] == "items":
            return v.src[1]
        if v.length is None:
            self.refuse(node, "concatenates a tuple whose length is not fixed")
        self.readable(node, v)
        base = self.op(f"inttoptr i64 {v.p} to ptr")
        return tuple(V(*self.load_cell(self.at(base, 8 + 16 * i)), fresh=v.fresh)
                     for i in range(v.length))

    def merge(self, node, sides):
        """Join two ``(value, label, lines)`` branch results into one value.

        Virtual tuples of equal shape stay virtual, so their leaves are joined.
        """
        leaves = []

        def join(a, b):
            if a.pending is not None or b.pending is not None:
                if (a.pending is None or b.pending is None or a.extended != b.extended
                        or len(a.pending) != len(b.pending)):
                    self.refuse(node, "branches extend the accumulator differently")
                pending = [join(x, y) for x, y in zip(a.pending, b.pending)]
                base = join(replace(a, pending=None), replace(b, pending=None))
                return lambda out: replace(base(out), extended=a.extended,
                                           pending=tuple(part(out) for part in pending))
            if a.parts is not None and b.parts is not None and len(a.parts) == len(b.parts):
                parts = [join(x, y) for x, y in zip(a.parts, b.parts)]
                return lambda out: V(tag=TUPLE, length=len(parts),
                                     parts=tuple(part(out) for part in parts))
            leaves.append((a, b))
            index = len(leaves) - 1
            return lambda out: out[index]

        rebuild = join(sides[0][0], sides[1][0])
        cells, ends = [], []
        for side, (_, label, lines) in enumerate(sides):
            self.label, self.lines = label, lines
            cells.append([self.cell(node, leaf[side]) for leaf in leaves])
            ends.append((self.label, self.lines))
        label = self.new_label()
        for _, lines in ends:
            lines.append(f"br label %{label}")
        self.open(label)
        out = []
        for a, b in zip(*cells):
            t, p = (self.op(f"phi i64 [ {getattr(a, f)}, %{ends[0][0]} ], "
                            f"[ {getattr(b, f)}, %{ends[1][0]} ]") for f in "tp")
            out.append(V(
                t, p, a.tag if a.tag == b.tag else None,
                a.length if a.length == b.length else None,
                src=a.src if a.src == b.src else None,
                fresh=a.fresh or b.fresh, opaque=a.opaque or b.opaque))
        return rebuild(out)

    # -- evaluation

    def value(self, node, env, guards, temp=False):
        """Evaluate ``node``; None means control never gets past it."""
        if node.op == "if":
            flag = self.condition(node, env, guards)
            if flag is None:
                return None
            flag, src = flag
            yes, no = self.new_label(), self.new_label()
            self.cond(flag, yes, no)
            before, sides, peaks = (self.used, self.variable), [], []
            for label, kid, more in ((yes, node.kids[1], {src}), (no, node.kids[2], set())):
                self.used, self.variable = before
                self.open(label)
                v = self.value(kid, env, guards | more, temp)
                if v is not None:
                    sides.append((v, self.label, self.lines))
                    peaks.append((self.used, self.variable))
            if not sides:
                return None
            self.used = max(used for used, _ in peaks)
            self.variable = any(variable for _, variable in peaks)
            if len(sides) == 2:
                return self.merge(node, sides)
            v, self.label, self.lines = sides[0]
            return v
        if node.op == "let":
            env = self.bind(node, env, guards)
            return None if env is None else self.value(node.kids[1], env, guards, temp)
        if node.op == "lit":
            v = self.module.literal(_decode(node.data))
            if v is None:
                self.refuse(node, "literal outside the supported domain")
            return replace(v, parts=v.src[1], t="1", p="0") if temp and v.tag == TUPLE else v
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
        return getattr(self, f"op_{node.op}")(node, kids, temp)

    def condition(self, node, env, guards):
        v = self.value(node.kids[0], env, guards)
        if v is None:
            return None
        self.readable(node, v)
        v = self.require(node, self.cell(node, v), BOOL, "bool", "if")
        return self.op(f"icmp ne i64 {v.p}, 0"), v.src

    def bind(self, node, env, guards):
        if node.data in env:
            self.refuse(node, "let name is already in scope")
        v = self.value(node.kids[0], env, guards)
        return None if v is None else {**env, node.data: v}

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
        self.unless(self.op(f"icmp sge i64 {count}, 0"), lambda: self.ret(2))
        src = ("len", v.src[1]) if v.src and v.src[0] == "param" else None
        return V("3", count, INT, src=src)

    def op_item(self, node, kids, temp):
        v = self.indexable(node, self.read(node, kids[0]), "item")
        index = self.require(node, self.read(node, kids[1]), INT, "int", "item")
        count = self.count(v.p)
        self.unless(self.op(f"icmp ult i64 {index.p}, {count}"), lambda: self.error(
            node, "out_of_range", index=index, length=V("3", count, INT), operation="item"))
        offset = self.op(f"add i64 {self.op(f'mul i64 {index.p}, 16')}, 8")
        base = self.op(f"inttoptr i64 {v.p} to ptr")
        return V(*self.load_cell(self.at(base, offset)), fresh=v.fresh, opaque=v.opaque)

    def integers(self, node, kids):
        for v in kids:
            self.readable(node, v)
            if v.tag != INT:
                self.refuse(node, "arithmetic on an unchecked operand")
        return kids

    def arithmetic(self, node, kids, operation):
        a, b = self.integers(node, kids)
        src = None
        if operation == "add":
            for x, y in ((a, b), (b, a)):
                if (x.src and y.src and x.src[0] == "param" and y.src[0] == "lit"
                        and y.src[1] > 0):
                    src = "advance", x.src[1], y.src[1]
        return V("3", self.checked(operation, a.p, b.p, "s"), INT, src=src)

    def op_add(self, node, kids, temp):
        return self.arithmetic(node, kids, "add")

    def op_sub(self, node, kids, temp):
        return self.arithmetic(node, kids, "sub")

    def op_mul(self, node, kids, temp):
        return self.arithmetic(node, kids, "mul")

    def boolean(self, flag, src=None):
        return V("2", self.op(f"zext i1 {flag} to i64"), BOOL, src=src)

    def op_lt(self, node, kids, temp):
        a, b = self.integers(node, kids)
        src = None
        if a.src and b.src and a.src[0] == "param" and b.src[0] == "len":
            src = "guard", a.src[1], b.src[1]
        return self.boolean(self.op(f"icmp slt i64 {a.p}, {b.p}"), src)

    def op_eq(self, node, kids, temp):
        a, b = (self.read(node, v) for v in kids)
        self.module.uses_eq = True
        result = self.op(f"call i32 @equal(i64 {a.t}, i64 {a.p}, i64 {b.t}, i64 {b.p})")
        self.unless(self.op(f"icmp ne i32 {result}, 2"), lambda: self.ret(2))
        return self.boolean(self.op(f"icmp eq i32 {result}, 1"))

    def op_mk(self, node, kids, temp):
        v = V(tag=TUPLE, length=len(kids), parts=tuple(kids))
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
        v = V(tag=TUPLE, length=len(parts), parts=parts)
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
        for v in args:
            self.readable(node, v)
        array = self.alloca(f"[{2 * len(args)} x i64]")
        for index, v in enumerate(args):
            self.store_cell(v, self.at(array, 16 * index))
        size, appended, root = self.alloca("i64"), self.alloca("i64"), self.alloca("[2 x i64]")
        self.status(f"@size{callee.number}(ptr {array}, ptr {size}, ptr {appended}, ptr %err)")
        bytes_ = self.load(size)
        if self.dry:
            self.store(self.checked("add", self.load("%total"), bytes_), "%total")
        if callee.dynamic:
            self.variable = True
        fresh = callee.dynamic or callee.peak > 0 or any(v.fresh for v in args)
        if self.dry and callee.dynamic:
            return V(fresh=fresh, opaque=True)
        base = self.load("%cursor", "ptr")
        self.status(f"@run{callee.number}(ptr {array}, ptr {base}, ptr {root}, ptr %err, "
                    f"i64 {self.load(appended)})")
        self.store(self.at(base, bytes_), "%cursor", "ptr")
        if not callee.dynamic:
            self.used += callee.peak
            self.unit.peak = max(self.unit.peak, self.used)
        return V(*self.load_cell(root), fresh=fresh, opaque=callee.dynamic)

    def status(self, call):
        result = self.op(f"call i32 {call}")
        self.unless(self.op(f"icmp eq i32 {result}, 0"), lambda: self.ret(result))

    # -- tail position and the loop

    def tail(self, node, env, guards):
        if node.op == "if":
            flag = self.condition(node, env, guards)
            if flag is None:
                return
            flag, src = flag
            yes, no = self.new_label(), self.new_label()
            self.cond(flag, yes, no)
            before = self.used, self.variable
            for label, kid, more in ((yes, node.kids[1], {src}), (no, node.kids[2], set())):
                self.used, self.variable = before
                self.open(label)
                self.tail(kid, env, guards | more)
        elif node.op == "let":
            env = self.bind(node, env, guards)
            if env is not None:
                self.tail(node.kids[1], env, guards)
        elif node.op == "call" and node.data == self.unit.name:
            args = []
            for kid in node.kids:
                args.append(self.value(kid, env, guards))
                if args[-1] is None:
                    return
            self.again(node, args, guards)
        else:
            v = self.value(node, env, guards)
            if v is not None:
                self.leave(node, v)

    def append(self, node, v):
        """Write the accumulator's pending cells and count them."""
        if not v.pending:
            return
        before = self.load("%appended")
        after = self.op(f"add i64 {before}, {len(v.pending)}")
        if not self.dry:
            items = [self.cell(node, item) for item in v.pending]
            source = self.op(f"inttoptr i64 {v.p} to ptr")
            length = self.load(source)
            first, rest = self.new_label(), self.new_label()
            self.cond(self.op(f"icmp eq i64 {before}, 0"), first, rest)
            self.open(first)
            self.emit(f"call void @llvm.memcpy.p0.p0.i64(ptr {self.at('%store', 8)}, "
                      f"ptr {self.at(source, 8)}, i64 {self.op(f'mul i64 {length}, 16')}, i1 false)")
            self.jump(rest)
            self.open(rest)
            end = self.op(f"add i64 {length}, {before}")
            base = self.at("%store", self.op(f"add i64 {self.op(f'mul i64 {end}, 16')}, 8"))
            for index, item in enumerate(items):
                self.store_cell(item, self.at(base, 16 * index))
            self.store(self.op(f"add i64 {length}, {after}"), "%store")
        else:
            for item in v.pending:
                self.cell(node, item)
        self.store(after, "%appended")

    def again(self, node, args, guards):
        """A self tail call: prove the step, extend the accumulator, loop."""
        unit = self.unit
        if len(args) != len(unit.params):
            self.refuse(node, "call with the wrong number of arguments")
        if self.variable:
            self.refuse(node, "a step builds a result whose size is not fixed")
        acc = None if unit.acc is None else args[unit.acc]
        if acc is None or acc.pending is None or not acc.extended:
            self.refuse(node, "every step must extend one accumulator parameter")
        proofs = set()
        for i, name in enumerate(unit.params):
            src = args[i].src
            if src and src[0] == "advance" and src[1] == name:
                for e, bound in enumerate(unit.params):
                    if ("guard", name, bound) in guards and args[e].src == ("param", bound):
                        proofs.add((i, e, src[2]))
        if not proofs:
            self.refuse(node, "no parameter advances by a positive literal up to the "
                              "length of an unchanged parameter")
        pairs = {(i, e) for i, e, _ in proofs}
        unit.bounds = pairs if unit.bounds is None else unit.bounds & pairs
        if not unit.bounds:
            self.refuse(node, "self calls disagree about the loop bound")
        for index, v in enumerate(args):
            if index != unit.acc and (v.fresh or v.opaque or v.pending is not None
                                      or v.parts is not None):
                self.refuse(node, "a step passes on a value it built")
        i, e = min(unit.bounds)
        if self.dry:
            self.estimate(acc, i, e, next(s for a, b, s in proofs if (a, b) == (i, e)))
        self.append(node, acc)
        for index, (v, (incoming_t, incoming_p)) in enumerate(zip(args, self.incoming)):
            if index == unit.acc:
                v = self.parameters[index]
            incoming_t.append(f"[ {v.t}, %{self.label} ]")
            incoming_p.append(f"[ {v.p}, %{self.label} ]")
        self.jump("loop")

    def estimate(self, acc, i, e, step):
        """Refuse sizes that do not fit 64 bits before any further step runs."""
        remaining = self.op(f"sub i64 {self.count(self.parameters[e].p)}, {self.parameters[i].p}")
        steps = self.op(f"udiv i64 {self.op(f'sub i64 {remaining}, 1')}, {step}")
        steps = self.op(f"add i64 {steps}, 1")
        total = self.load("%total")
        each = self.op(f"sub i64 {total}, {self.load('%mark')}")
        each = self.checked("add", each, 16 * len(acc.pending))
        size = self.checked("mul", steps, each)
        length = self.checked("add", self.count(acc.p), self.load("%appended"))
        size = self.checked("add", size, self.checked("mul", length, 16))
        self.checked("add", size, self.checked("add", total, 8))

    def leave(self, node, v):
        returned = v.pending is not None
        if returned:
            self.append(node, v)
        if self.dry:
            total = self.load("%total")
            appended = "0"
            if self.unit.acc is not None:
                appended = self.load("%appended")
                grown, done = self.new_label(), self.new_label()
                plain = self.label
                self.cond(self.op(f"icmp eq i64 {appended}, 0"), done, grown)
                self.open(grown)
                length = self.count(self.parameters[self.unit.acc].p)
                length = self.checked("add", length, appended)
                area = self.checked("add", self.checked("mul", length, 16), 8)
                more = self.checked("add", total, area)
                last = self.label
                self.jump(done)
                self.open(done)
                total = self.op(f"phi i64 [ {total}, %{plain} ], [ {more}, %{last} ]")
            self.store(total, "%bytes")
            self.store(appended, "%count")
        elif returned:
            # The stored copy exists only if some step appended to it.
            original = self.parameters[self.unit.acc]
            stored = self.op("ptrtoint ptr %store to i64")
            none = self.op(f"icmp eq i64 {self.load('%appended')}, 0")
            pointer = self.op(f"select i1 {none}, i64 {original.p}, i64 {stored}")
            self.store_cell(V(original.t, pointer), "%root")
        else:
            self.store_cell(self.cell(node, v), "%root")
        self.ret(0)

    # -- routines

    def build(self):
        unit = self.unit
        count = len(unit.params)
        self.parameters = [V(*self.load_cell(self.at("%args", 16 * i))) for i in range(count)]
        entry = list(self.parameters)
        for name, kind in (("cursor", "ptr"), ("total", "i64"), ("appended", "i64"), ("mark", "i64")):
            self.allocas.append(f"%{name} = alloca {kind}, align 8")
        self.store(0, "%total")
        self.store(0, "%appended")
        start = "%scratch"
        if not self.dry:
            start = "%store"
            if unit.acc is not None:
                grown, ready = self.new_label(), self.new_label()
                plain = self.label
                self.cond(self.op("icmp eq i64 %grow, 0"), ready, grown)
                self.open(grown)
                length = self.count(entry[unit.acc].p)
                length = self.op(f"add i64 {length}, %grow")
                after = self.at("%store", self.op(f"add i64 {self.op(f'mul i64 {length}, 16')}, 8"))
                last = self.label
                self.jump(ready)
                self.open(ready)
                start = self.op(f"phi ptr [ %store, %{plain} ], [ {after}, %{last} ]")
        self.store(start, "%cursor", "ptr")
        env = {}
        if unit.loop:
            before = self.label
            self.jump("loop")
            self.open("loop")
            header = self.lines
            self.parameters = [V(f"%t{i}", f"%p{i}") for i in range(count)]
            self.incoming = [([f"[ {v.t}, %{before} ]"], [f"[ {v.p}, %{before} ]"]) for v in entry]
            if self.dry:  # temporaries of a finished step are dead
                self.store("%scratch", "%cursor", "ptr")
                self.store(self.load("%total"), "%mark")
        for index, (name, v) in enumerate(zip(unit.params, self.parameters)):
            v = replace(v, src=("param", name)) if unit.loop else v
            env[name] = replace(v, pending=()) if index == unit.acc else v
        self.tail(unit.tree, env, frozenset())
        if unit.loop:
            header[:0] = [f"{v} = phi i64 {', '.join(self.incoming[i][side])}"
                          for i in range(count)
                          for side, v in enumerate((f"%t{i}", f"%p{i}"))]
        if self.dry:
            if unit.peak > SCRATCH:
                self.refuse(Node("mk", unit.root), "temporary tuples exceed the frame")
            self.allocas.append(f"%scratch = alloca [{unit.peak} x i8], align 8")
            head = (f"define internal i32 @size{unit.number}"
                    "(ptr %args, ptr %bytes, ptr %count, ptr %err)")
        else:
            head = (f"define internal i32 @run{unit.number}"
                    "(ptr %args, ptr %store, ptr %root, ptr %err, i64 %grow)")
        self.blocks[0][1][:0] = self.allocas
        return "\n".join([head + " {", *(
            f"{label}:\n  " + "\n  ".join(lines) for label, lines in self.blocks), "}"])


class Unit:
    def __init__(self, units, number, name, params, body, chunks):
        self.units, self.number, self.name, self.params = units, number, name, tuple(params)
        self.root, self.tree = body, parse(name, chunks, body)
        nodes = list(walk(self.tree))
        self.calls = [n for n in nodes if n.op == "call"]
        selves = [n for n in self.calls if n.data == name]
        self.loop, self.dynamic, self.peak, self.bounds = bool(selves), bool(selves), 0, None
        lets = {}
        for n in nodes:
            if n.op == "let":
                lets.setdefault(n.data, []).append(n.kids[0])
        accumulators = [i for i, param in enumerate(self.params) if any(
            len(call.kids) == len(self.params) and extends(call.kids[i], param, lets)
            for call in selves)]
        if len(accumulators) > 1:
            raise Refused(name, selves[0].at, "more than one accumulator")
        self.acc = accumulators[0] if accumulators else None


def ordered(units):
    """Callees before callers; recursion other than on itself is refused."""
    order, active = [], set()

    def visit(unit):
        if unit in order:
            return
        active.add(unit)
        for call in unit.calls:
            callee = units.get(call.data)
            if callee is None or callee is unit:
                continue
            if callee in active:
                raise Refused(unit.name, call.at, "mutual recursion")
            visit(callee)
            unit.dynamic = unit.dynamic or callee.dynamic
        active.remove(unit)
        order.append(unit)

    for unit in units.values():
        visit(unit)
    return order


def public(unit):
    n, count = unit.number, len(unit.params)
    checks = []
    for i in range(count):
        checks += [f"  %g{i} = getelementptr i8, ptr %args, i64 {16 * i}",
                   f"  %t{i} = load i64, ptr %g{i}",
                   f"  %c{i} = icmp eq i64 %t{i}, {OTHER}",
                   f"  br i1 %c{i}, label %bad, label %k{i}", f"k{i}:"]
    size = [f"define i32 @native_size_{n}(ptr %args, ptr %bytes, ptr %err) {{", "entry:",
            "  %count = alloca i64, align 8", *checks,
            f"  %s = call i32 @size{n}(ptr %args, ptr %bytes, ptr %count, ptr %err)",
            "  ret i32 %s", *(["bad:", "  ret i32 2"] if count else []), "}"]
    call = [f"define i32 @native_call_{n}(ptr %args, ptr %store, i64 %capacity, ptr %root, ptr %err) {{",
            "entry:", "  %count = alloca i64, align 8", "  %bytes = alloca i64, align 8",
            *checks,
            f"  %s = call i32 @size{n}(ptr %args, ptr %bytes, ptr %count, ptr %err)",
            "  %ok = icmp eq i32 %s, 0", "  br i1 %ok, label %sized, label %failed",
            "failed:", "  ret i32 %s", "sized:", "  %need = load i64, ptr %bytes",
            "  %fits = icmp ule i64 %need, %capacity", "  br i1 %fits, label %go, label %full",
            "full:", "  ret i32 4", "go:", "  %grow = load i64, ptr %count",
            f"  %r = call i32 @run{n}(ptr %args, ptr %store, ptr %root, ptr %err, i64 %grow)",
            "  ret i32 %r", *(["bad:", "  ret i32 2"] if count else []), "}"]
    return "\n".join(size + call)


# Structural equality with an explicit stack; 2 means nested too deeply.
EQUAL = f"""
define internal i32 @equal(i64 %t0, i64 %p0, i64 %u0, i64 %q0) {{
entry:
  %stack = alloca [{NESTING} x {{ i64, i64, i64 }}], align 8
  br label %compare
compare:
  %t = phi i64 [ %t0, %entry ], [ %nt, %resume ]
  %p = phi i64 [ %p0, %entry ], [ %np, %resume ]
  %u = phi i64 [ %u0, %entry ], [ %nu, %resume ]
  %q = phi i64 [ %q0, %entry ], [ %nq, %resume ]
  %depth = phi i64 [ 0, %entry ], [ %left, %resume ]
  %sametag = icmp eq i64 %t, %u
  br i1 %sametag, label %tagged, label %differ
tagged:
  %samebits = icmp eq i64 %p, %q
  br i1 %samebits, label %next, label %deeper
deeper:
  %immediate = icmp ult i64 %t, {STR}
  br i1 %immediate, label %differ, label %boxed
boxed:
  %a = inttoptr i64 %p to ptr
  %b = inttoptr i64 %q to ptr
  %n = load i64, ptr %a
  %m = load i64, ptr %b
  %samecount = icmp eq i64 %n, %m
  br i1 %samecount, label %content, label %differ
content:
  %first = getelementptr i8, ptr %a, i64 8
  %second = getelementptr i8, ptr %b, i64 8
  %tuple = icmp eq i64 %t, {TUPLE}
  br i1 %tuple, label %items, label %text
text:
  %c = call i32 @memcmp(ptr %first, ptr %second, i64 %n)
  %sametext = icmp eq i32 %c, 0
  br i1 %sametext, label %next, label %differ
items:
  %empty = icmp eq i64 %n, 0
  br i1 %empty, label %next, label %room
room:
  %fits = icmp ult i64 %depth, {NESTING}
  br i1 %fits, label %push, label %deep
push:
  %slot = getelementptr {{ i64, i64, i64 }}, ptr %stack, i64 %depth
  %x = ptrtoint ptr %first to i64
  %y = ptrtoint ptr %second to i64
  store i64 %x, ptr %slot
  %slot1 = getelementptr i8, ptr %slot, i64 8
  store i64 %y, ptr %slot1
  %slot2 = getelementptr i8, ptr %slot, i64 16
  store i64 %n, ptr %slot2
  %pushed = add i64 %depth, 1
  br label %next
next:
  %open = phi i64 [ %depth, %tagged ], [ %depth, %text ], [ %depth, %items ], [ %pushed, %push ]
  %finished = icmp eq i64 %open, 0
  br i1 %finished, label %same, label %resume
resume:
  %top = sub i64 %open, 1
  %frame = getelementptr {{ i64, i64, i64 }}, ptr %stack, i64 %top
  %f1 = getelementptr i8, ptr %frame, i64 8
  %f2 = getelementptr i8, ptr %frame, i64 16
  %l = load i64, ptr %frame
  %r = load i64, ptr %f1
  %rest = load i64, ptr %f2
  %lp = inttoptr i64 %l to ptr
  %rp = inttoptr i64 %r to ptr
  %nt = load i64, ptr %lp
  %lp1 = getelementptr i8, ptr %lp, i64 8
  %np = load i64, ptr %lp1
  %nu = load i64, ptr %rp
  %rp1 = getelementptr i8, ptr %rp, i64 8
  %nq = load i64, ptr %rp1
  %l2 = add i64 %l, 16
  %r2 = add i64 %r, 16
  store i64 %l2, ptr %frame
  store i64 %r2, ptr %f1
  %rest2 = sub i64 %rest, 1
  store i64 %rest2, ptr %f2
  %last = icmp eq i64 %rest2, 0
  %left = select i1 %last, i64 %top, i64 %open
  br label %compare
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
    units = {}
    for number, (name, (params, body, chunks)) in enumerate(sorted(functions.items())):
        units[name] = Unit(units, number, name, params, body, chunks)
    module, routines = Module(), []
    for unit in ordered(units):
        routines += [Body(module, unit, True).build(), Body(module, unit, False).build(),
                     public(unit)]
    embedded = "".join(f"\\{byte:02X}" for byte in digest(functions))
    declarations = [f"declare {{ i64, i1 }} @llvm.{name}.with.overflow.i64(i64, i64)"
                    for name in ("uadd", "umul", "sadd", "ssub", "smul")]
    ir = "\n".join([
        f'@native_digest = constant [32 x i8] c"{embedded}", align 8', *module.constants,
        *declarations, "declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)",
        *([EQUAL] if module.uses_eq else []), *routines, ""])
    return Image(ir, {name: (f"native_size_{u.number}", f"native_call_{u.number}")
                      for name, u in units.items()})
