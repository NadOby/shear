"""Bounded LLVM specialization of retained G1 compiler instructions."""
from dataclasses import dataclass

from shear import EntityID
from shear.hosted_bootstrap.descriptors import _plain

from .compiler_entry_llvm import CAPACITY, WIDTH, UnsupportedShape, require


EXTENDED_RESULT_CAPACITY = 2048
OPERAND_SLOTS = 4
SIX_OPERAND_SLOTS = 6
EIGHT_OPERAND_SLOTS = 8
NONE_MARKER = "N"
NONE_PAYLOAD = NONE_MARKER.encode("ascii").ljust(WIDTH, b"\0")
STRUCTURED_MARKER = "T"
EMPTY_TUPLE_PAYLOAD = b"T".ljust(WIDTH, b"\0")
STRUCTURED_HEADER = STRUCTURED_MARKER.encode("ascii") + b"\x01S"


class ResultCapacity(UnsupportedShape):
    """The specialized producer output exceeds the bounded result buffer."""

    def __init__(self, required, capacity):
        super().__init__(f"native result capacity {capacity} bytes, required {required}")


@dataclass(frozen=True)
class Field:
    tag: str
    pointer: str


@dataclass(frozen=True)
class Length:
    adjustment: int = 0


def translate(read, shape, *, fault=None, operand_slots=OPERAND_SLOTS,
              checked_empty_tuple=False, result_capacity=CAPACITY):
    """Specialize on operand types and count while keeping operand values native.

    The opcode selects the specialization. Every followed length branch is
    checked in LLVM, including the final false test in the unrolled evals.
    Supplier opens and child calls run in instruction order inside the producer.
    """
    kind, *tags = shape
    size = len(shape)
    require(operand_slots in (OPERAND_SLOTS, SIX_OPERAND_SLOTS, EIGHT_OPERAND_SLOTS))
    require(1 <= size <= operand_slots)
    require(NONE_MARKER not in tags or (kind, tuple(tags)) == ("lit", (NONE_MARKER,)))
    require(STRUCTURED_MARKER not in tags or
            (operand_slots in (SIX_OPERAND_SLOTS, EIGHT_OPERAND_SLOTS)
             and shape == ("lit", STRUCTURED_MARKER)))
    constants, code, suppliers = [], [], []
    names = {}

    def constant(value):
        data = value.encode("ascii")
        require(0 < len(data) < WIDTH and b"\0" not in data)
        return field_constant(data)

    def field_constant(data):
        if data not in names:
            name = f"@text{len(constants)}"
            padded = data.ljust(WIDTH, b"\0")
            escaped = "".join(f"\\{byte:02x}" for byte in padded)
            constants.append(f'{name} = private constant [{WIDTH} x i8] c"{escaped}"')
            names[data] = name
        return names[data]

    def assign(expression):
        name = f"%v{len(code)}"
        code.append(f"  {name} = {expression}")
        return name

    def guard(test):
        label = f"ok{len(code)}"
        code.extend((f"  br i1 {test}, label %{label}, label %fail", f"{label}:"))

    def service(index, incoming="null", mode=0, outgoing="null"):
        status = assign(f"call i32 %service(i32 {index}, ptr {incoming}, "
                        f"i32 {mode}, ptr {outgoing})")
        guard(assign(f"icmp eq i32 {status}, 0"))

    def structured_guard(pointer):
        def read_byte(index):
            address = assign(f"getelementptr i8, ptr {pointer}, i64 {index}")
            return assign(f"load i8, ptr {address}")

        if checked_empty_tuple:
            length = read_byte(3)
            empty = assign(f"icmp eq i8 {length}, 0")
        for index, byte in enumerate(STRUCTURED_HEADER):
            expected = byte
            if checked_empty_tuple and index:
                expected = assign(f"select i1 {empty}, i8 0, i8 {byte}")
            guard(assign(f"icmp eq i8 {read_byte(index)}, {expected}"))
        if not checked_empty_tuple:
            length = read_byte(3)
            guard(assign(f"icmp ne i8 {length}, 0"))
        guard(assign(f"icmp ule i8 {length}, {WIDTH - 4}"))
        for index in range(WIDTH - 4):
            byte = read_byte(index + 4)
            content = assign(f"icmp ult i8 {index}, {length}")
            ascii_byte = assign(f"icmp sgt i8 {byte}, 0")
            zero = assign(f"icmp eq i8 {byte}, 0")
            guard(assign(f"select i1 {content}, i1 {ascii_byte}, i1 {zero}"))

    operands = []
    count = "0"
    for index in range(operand_slots):
        pointer = assign(f"getelementptr i8, ptr %d, i64 {WIDTH * index}")
        first = assign(f"load i8, ptr {pointer}")
        present = assign(f"icmp ne i8 {first}, 0")
        count = assign(f"add i32 {count}, {assign(f'zext i1 {present} to i32')}")
        guard(present if index < size else assign(f"xor i1 {present}, true"))
        if index == 0:
            comparison = assign(f"call i32 @strcmp(ptr {pointer}, ptr {constant(kind)})")
            guard(assign(f"icmp eq i32 {comparison}, 0"))
            operands.append(kind)
        elif index < size:
            tag = tags[index - 1]
            if tag == NONE_MARKER:
                raw = assign(f"load i{WIDTH * 8}, ptr {pointer}, align 1")
                canonical = assign(
                    f"load i{WIDTH * 8}, ptr {constant(NONE_MARKER)}, align 1")
                guard(assign(f"icmp eq i{WIDTH * 8} {raw}, {canonical}"))
            elif tag == STRUCTURED_MARKER:
                structured_guard(pointer)
            operands.append(Field(tag, pointer))

    def open_chunk(node):
        if node not in suppliers:
            suppliers.append(node)
        service(6 + suppliers.index(node))
        instructions = _plain(read(node))
        require(instructions[-1] == ("END",))
        return instructions[:-1]

    frames = {
        "compile_node": ("d",),
        "lower_op": ("e", "mode"),
        "upper": ("op",),
        "evals": ("e", "i", "acc", "mode"),
    }

    def invoke(target, args, depth):
        name = target.value
        if name == "child":
            operand, mode = args
            require(isinstance(operand, Field) and operand.tag == "E" and mode == 1)
            child = assign(f"alloca [{WIDTH} x i8]")
            service(5, operand.pointer, mode, child)
            return Field("E", child)
        require(name in frames)
        params = dict(zip(frames[name], args, strict=True))
        return lower(EntityID(f"{name}/0.0"), params, depth + 1)

    def test(value):
        if type(value) is bool:
            return value
        condition, expected = value
        guard(condition if expected else assign(f"xor i1 {condition}, true"))
        return expected

    def lower(node, params, depth):
        require(depth < 100)
        stack = []
        for instruction in open_chunk(node):
            match instruction:
                case ("EVAL", EntityID() as child):
                    stack.append(lower(child, params, depth + 1))
                case ("ARG", name):
                    require(name in params)
                    stack.append(params[name])
                case ("LIT", value):
                    stack.append(value)
                case ("LETCHECK", name):
                    require(name not in params)
                case ("LETBIND", name, EntityID() as continuation):
                    return lower(continuation, {**params, name: stack.pop()}, depth + 1)
                case ("TUPLE", _):
                    require(type(stack[-1]) is tuple)
                case ("INT", _):
                    require(type(stack[-1]) in (int, Length))
                case ("ITEM",):
                    index, values = stack.pop(), stack.pop()
                    require(type(index) is int and 0 <= index < len(values))
                    stack.append(values[index])
                case ("LEN",):
                    values = stack.pop()
                    stack.append(Length() if values is input_operands else len(values))
                case ("EQ",):
                    right, left = stack.pop(), stack.pop()
                    require(type(left) in (str, int, type(None)) and
                            type(right) in (str, int, type(None)))
                    stack.append(type(left) is type(right) and left == right)
                case ("LT",):
                    right, left = stack.pop(), stack.pop()
                    require(type(left) is int and right == Length())
                    condition = assign(f"icmp slt i32 {left}, {count}")
                    stack.append((condition, left < size))
                case ("ADD",):
                    right, left = stack.pop(), stack.pop()
                    require(type(left) is type(right) is int)
                    stack.append(left + right)
                case ("SUB",):
                    right, left = stack.pop(), stack.pop()
                    require(type(left) is Length and type(right) is int)
                    stack.append(Length(left.adjustment - right))
                case ("BRANCH", yes, no):
                    return lower(yes if test(stack.pop()) else no, params, depth + 1)
                case ("CALL", EntityID() as target, arity):
                    require(len(stack) == arity)
                    stack[:] = [invoke(target, stack, depth)]
                case ("MKTUPLE", arity):
                    require(len(stack) == arity)
                    stack[:] = [tuple(stack)]
                case ("CONCAT",):
                    right, left = stack.pop(), stack.pop()
                    stack.append(left + right)
                case _:
                    require(False)
        require(len(stack) == 1)
        return stack[0]

    input_operands = tuple(operands)
    rows = invoke(EntityID("compile_node"), ((input_operands,),), 0)
    require(type(rows) is tuple and 1 <= len(rows) <= 16)
    offset = 0

    def emit_byte(value):
        nonlocal offset
        pointer = assign(f"getelementptr i8, ptr %out, i64 {offset}")
        code.append(f"  store i8 {value}, ptr {pointer}")
        offset += 1

    def emit_field(value):
        nonlocal offset
        if type(value) is Length:
            adjusted = assign(f"add i32 {count}, {value.adjustment}")
            bounded = assign(f"icmp ule i32 {adjusted}, {operand_slots}")
            guard(bounded)
            digit = assign(f"trunc i32 {adjusted} to i8")
            ascii_digit = assign(f"add i8 {digit}, 48")
            storage = assign(f"alloca [{WIDTH} x i8]")
            code.append(f"  store [{WIDTH} x i8] zeroinitializer, ptr {storage}")
            code.append(f"  store i8 {ascii_digit}, ptr {storage}")
            value = Field("I", storage)
        elif type(value) is int:
            value = Field("I", constant(str(value)))
        elif type(value) is str:
            value = Field("S", constant(value))
        require(type(value) is Field)
        emit_byte(ord(value.tag))
        pointer = assign(f"getelementptr i8, ptr %out, i64 {offset}")
        code.append(f"  call void @llvm.memcpy.p0.p0.i64(ptr {pointer}, ptr {value.pointer}, "
                    f"i64 {WIDTH}, i1 false)")
        offset += WIDTH

    emit_byte(len(rows))
    for row in rows:
        require(type(row) is tuple and 1 <= len(row) <= 8)
        if fault == "empty_tuple" and row[0] == "LIT":
            opcode, value = row
            require(type(value) is Field and value.tag == STRUCTURED_MARKER)
            singleton = STRUCTURED_HEADER + b"\x03END"
            row = opcode, Field(STRUCTURED_MARKER, field_constant(singleton))
        if fault == "literal" and row[0] == "LIT":
            opcode, value = row
            require(type(value) is Field and value.tag == NONE_MARKER)
            row = opcode, 0
        if row[0] == "CALL" and fault:
            opcode, target, arity = row
            if fault == "target":
                target = Field("E", constant("lower_op"))
            else:
                require(fault == "arity" and type(arity) is Length)
                arity = Length(arity.adjustment + 1)
            row = opcode, target, arity
        emit_byte(len(row))
        for field in row:
            emit_field(field)
        if fault == "structured" and row[0] == "LIT":
            require(len(row) == 2 and type(row[1]) is Field and row[1].tag == STRUCTURED_MARKER)
            # Replace the final string byte while preserving the checked field shape.
            length_ptr = assign(f"getelementptr i8, ptr %out, i64 {offset - WIDTH + 3}")
            length = assign(f"load i8, ptr {length_ptr}")
            index = assign(f"zext i8 {length} to i64")
            address = assign(f"getelementptr i8, ptr %out, i64 {offset - WIDTH + 3}")
            last = assign(f"getelementptr i8, ptr {address}, i64 {index}")
            code.append(f"  store i8 {ord('X')}, ptr {last}")
    if offset > result_capacity:
        raise ResultCapacity(offset, result_capacity)
    code.extend((f"  ret i32 {offset}", "fail:", "  ret i32 -1", "}"))
    return "\n".join((
        *constants,
        "declare i32 @strcmp(ptr, ptr)",
        "declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)",
        "define i32 @compile_node(ptr %d, ptr %out, ptr %service) {",
        *code, "",
    )), tuple(suppliers)
