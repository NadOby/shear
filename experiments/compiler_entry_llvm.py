"""Checked LLVM translation of admitted arithmetic, conditional, equality, argument and integer literal paths."""
from . import a3

WIDTH = 80
CAPACITY = 1024


class UnsupportedShape(ValueError):
    """The admitted instruction sequence is outside this translation."""


def require(condition):
    if not condition:
        raise UnsupportedShape("unsupported admitted compiler path")


def translate(read, *, kind="add", swap=False, equality=False, argument=False,
              literal_operand=False, ordered_argument=False):
    """Translate only the checked descriptor, linked call and local bindings."""
    if kind not in ("add", "if") and not (
        (equality and kind == "eq") or (argument and kind == "arg")
        or (literal_operand and kind == "lit")
    ):
        raise UnsupportedShape(f"no admitted LLVM translation for {kind}")
    conditional = kind == "if"
    projected_operand = kind in ("arg", "lit")
    unmatched_upper = conditional or kind == "eq" or projected_operand
    require(not ordered_argument or kind == "arg")
    suppliers = []

    def root(name):
        return f"{name}/0.0"

    def chunk(node):
        if ordered_argument:
            suppliers.append(node)
        instructions = a3.descriptor(read(node))
        require(instructions[-1] == ("END",))
        return instructions[:-1]

    def project(code, name):
        match code:
            case (("EVAL", base), ("TUPLE", "item"), ("EVAL", index),
                  ("INT", "item"), ("ITEM",)):
                require(chunk(base) == (("ARG", name),))
                match chunk(index):
                    case (("LIT", int() as value),) if type(value) is int:
                        return value
        raise UnsupportedShape(f"unsupported projection of {name}")

    def linked(code, name, arity):
        args = code[:-1]
        require(code[-1] == ("CALL", name, arity) and len(args) == arity)
        require(all(len(arg) == 2 and arg[0] == "EVAL" for arg in args))
        return tuple(arg[1] for arg in args)

    def bind(node, name):
        match chunk(node):
            case (("LETCHECK", checked), ("EVAL", value),
                  ("LETBIND", bound, continuation)) if checked == bound == name:
                return value, continuation
        raise UnsupportedShape(f"unsupported local binding {name}")

    def branch(node, name, expected):
        match chunk(node):
            case (("EVAL", test), ("BRANCH", yes, no)):
                match chunk(test):
                    case (("EVAL", left), ("EVAL", right), ("EQ",)):
                        require(chunk(left) == (("ARG", name),))
                        require(chunk(right) == (("LIT", expected),))
                        return yes, no
        raise UnsupportedShape(f"unsupported equality branch for {name}")

    descriptor, mode = linked(chunk(root("compile_node")), "lower_op", 2)
    field = project(chunk(descriptor), "d")
    require(field == 0)
    require(chunk(mode) == (("LIT", 1),))
    op, continuation = bind(root("lower_op"), "op")
    op_index = project(chunk(op), "e")
    require(op_index == 0)
    up, continuation = bind(continuation, "up")
    up_arg, = linked(chunk(up), "upper", 1)
    require(chunk(up_arg) == (("ARG", "op"),))
    if unmatched_upper:
        unmatched = root("upper")
        upper_tests = ("add", "sub", "mul", "lt")
        for op_name in upper_tests:
            _, unmatched = branch(unmatched, "op", op_name)
        require(chunk(unmatched) == (("LIT", None),))
        dispatch, _ = branch(continuation, "up", None)
        dispatch_tests = ("lit", "arg", "eq", "if")
        dispatch_tests = dispatch_tests[:dispatch_tests.index(kind) + 1]
        for op_name in dispatch_tests:
            selected, dispatch = branch(dispatch, "op", op_name)
    else:
        _, selected = branch(continuation, "up", None)
        matched, _ = branch(root("upper"), "op", "add")
        match chunk(matched):
            case (("LIT", str() as upper_result),):
                pass
            case _:
                raise UnsupportedShape("unsupported upper result")

    child_indexes = []
    operand_indexes = []

    def result(node):
        code = chunk(node)
        match code:
            case (("LIT", tuple() as value),):
                return tuple(("text", item) for item in value)
            case (("LIT", str() as value),):
                return "text", value
            case (("ARG", name),) if name in ("op", "up"):
                return "local", name
            case (*args, ("MKTUPLE", size)):
                require(len(args) == size)
                require(all(len(arg) == 2 and arg[0] == "EVAL" for arg in args))
                return tuple(result(arg[1]) for arg in args)
            case (("EVAL", first), ("TUPLE", "concat"), ("EVAL", last),
                  ("TUPLE", "concat"), ("CONCAT",)):
                return result(first) + result(last)
            case (*_, ("ITEM",)) if projected_operand:
                index = project(code, "e")
                require(index == 1)
                operand_indexes.append(index)
                if kind == "lit":
                    return "integer", None if swap else index
                return "operand", 0 if swap else index
            case (*_, ("CALL", "child", 2)):
                child, child_mode = linked(code, "child", 2)
                index = project(chunk(child), "e")
                require(index in range(1, 4 if conditional else 3))
                require(chunk(child_mode) == (("ARG", "mode"),))
                child_indexes.append(index)
                if swap and (not conditional or index in (2, 3)):
                    index = (5 if conditional else 3) - index
                return "child", index
        raise UnsupportedShape(f"unsupported return expression at {node}")

    rows = result(selected)
    expected_children = {"if": [1, 2, 3], "eq": [1, 2], "add": [1, 2], "arg": [], "lit": []}
    require(child_indexes == expected_children[kind])
    require(operand_indexes == ([1] if projected_operand else []))
    shapes = {"if": (2, 3, 1), "eq": (2, 2, 1, 1), "add": (2, 2, 2, 2, 1, 1),
              "arg": (2, 1), "lit": (2, 1)}
    shape = shapes[kind]
    require(tuple(map(len, rows)) == shape)

    constants = []
    code = []
    offset = 0

    def literal(value):
        data = value.encode("ascii")
        require(data.isalnum() and len(data) < WIDTH)
        symbol = f"@text{len(constants)}"
        padded = value + r"\00" * (WIDTH - len(data))
        constants.append(f'{symbol} = private constant [{WIDTH} x i8] c"{padded}"')
        return symbol

    def output_pointer():
        name = f"%out{offset}"
        code.append(f"  {name} = getelementptr i8, ptr %out, i64 {offset}")
        return name

    def emit_byte(value):
        nonlocal offset
        pointer = output_pointer()
        code.append(f"  store i8 {value}, ptr {pointer}")
        offset += 1

    def emit_field(kind, value):
        nonlocal offset
        tag = ord("S")
        match kind:
            case "text":
                source = literal(value)
            case "local":
                source = f"%{value}"
            case "integer" if value is None:
                tag = ord("I")
                source = literal("1")
            case "operand" | "integer":
                if kind == "integer":
                    tag = ord("I")
                source = f"%operand{offset}"
                code.append(f"  {source} = getelementptr %Operands, ptr %e, i32 0, i32 {value}")
            case "child":
                tag = ord("E")
                name = f"child{offset}"
                source = f"%{name}"
                code.extend((
                    f"  %in_{name} = getelementptr %Operands, ptr %e, i32 0, i32 {value}",
                    f"  {source} = alloca [{WIDTH} x i8]",
                    f"  %status_{name} = call i32 %service(i32 5, ptr %in_{name}, "
                    f"i32 %mode, ptr {source})",
                    f"  %ok_{name} = icmp eq i32 %status_{name}, 0",
                    f"  br i1 %ok_{name}, label %{name}_ok, label %fail",
                    f"{name}_ok:",
                ))
            case _:
                raise UnsupportedShape("unsupported transport field")
        emit_byte(tag)
        pointer = output_pointer()
        code.append(f"  call void @llvm.memcpy.p0.p0.i64(ptr {pointer}, ptr {source}, "
                    f"i64 {WIDTH}, i1 false)")
        offset += WIDTH

    emit_byte(len(rows))
    for row in rows:
        emit_byte(len(row))
        for field_kind, value in row:
            emit_field(field_kind, value)
    require(offset <= CAPACITY)
    if unmatched_upper:
        # A non-null match sentinel never reaches the unmatched emitter.
        upper = []
        for index, name in enumerate(upper_tests):
            operand = literal(name)
            upper.extend((
                f"  %upper_cmp{index} = call i32 @strcmp(ptr %op, ptr {operand})",
                f"  %upper_hit{index} = icmp eq i32 %upper_cmp{index}, 0",
                f"  br i1 %upper_hit{index}, label %matched, label %upper_next{index}",
                f"upper_next{index}:",
            ))
        upper.extend(("  ret ptr null", "matched:", "  ret ptr %op"))
        dispatch = ["  %unmatched = icmp eq ptr %up, null",
                    "  br i1 %unmatched, label %dispatch0, label %fail"]
        for index, name in enumerate(dispatch_tests):
            operand = literal(name)
            hit, miss = ("emit", "fail") if name == kind else ("fail", f"dispatch{index + 1}")
            dispatch.extend((
                f"dispatch{index}:",
                f"  %cmp{index} = call i32 @strcmp(ptr %op, ptr {operand})",
                f"  %hit{index} = icmp eq i32 %cmp{index}, 0",
                f"  br i1 %hit{index}, label %{hit}, label %{miss}",
            ))
    else:
        upper_input = literal("add")
        upper_output = literal(upper_result)
        upper = (
            f"  %cmp = call i32 @strcmp(ptr %op, ptr {upper_input})",
            "  %match = icmp eq i32 %cmp, 0",
            f"  %result = select i1 %match, ptr {upper_output}, ptr null",
            "  ret ptr %result",
        )
        dispatch = ("  %supported = icmp ne ptr %up, null",
                    "  br i1 %supported, label %emit, label %fail")
    return "\n".join(constants) + f"""
%Operands = type [4 x [{WIDTH} x i8]]
%Descriptor = type {{ %Operands, [4 x [{WIDTH} x i8]] }}
declare i32 @strcmp(ptr, ptr)
declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)

define i32 @compile_node(ptr %d, ptr %out, ptr %service) {{
  %entry_event = call i32 %service(i32 1, ptr null, i32 0, ptr null)
  %e = getelementptr %Descriptor, ptr %d, i32 0, i32 {field}
  %n = call i32 @lower_op(ptr %e, i32 1, ptr %out, ptr %service)
  ret i32 %n
}}

define internal ptr @upper(ptr %op, ptr %service) {{
  %upper_event = call i32 %service(i32 4, ptr %op, i32 0, ptr null)
{chr(10).join(upper)}
}}

define internal i32 @lower_op(ptr %e, i32 %mode, ptr %out, ptr %service) {{
  %call_event = call i32 %service(i32 2, ptr %e, i32 %mode, ptr null)
  %op = getelementptr %Operands, ptr %e, i32 0, i32 {op_index}
  %bind_event = call i32 %service(i32 3, ptr %op, i32 0, ptr null)
  %up = call ptr @upper(ptr %op, ptr %service)
{chr(10).join(dispatch)}
emit:
{argument_openings(suppliers)}
{chr(10).join(code)}
  ret i32 {offset}
fail:
  ret i32 -1
}}
"""


def argument_openings(suppliers):
    """Reopen the argument specialization's retained reads at invocation."""
    nodes = tuple(dict.fromkeys(suppliers))
    lines = []
    for index, node in enumerate(suppliers):
        lines.extend((
            f"  %opened{index} = call i32 %service(i32 {6 + nodes.index(node)}, "
            "ptr null, i32 0, ptr null)",
            f"  %open_ok{index} = icmp eq i32 %opened{index}, 0",
            f"  br i1 %open_ok{index}, label %open_next{index}, label %fail",
            f"open_next{index}:",
        ))
    return "\n".join(lines)
