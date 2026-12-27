"""GH-218 fixed G1 native return witness. Run with python3 -m experiments.lower_return."""
import ctypes as C
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from shear import EntityID, Runtime, bytecode, machine
from shear.examples.compiler_source import CHILD, COMPILE_NODE, LOWER_OP, UPPER
from shear.hosted_bootstrap import AdmissionRejected, HostedSession
from shear.hosted_bootstrap.artifacts import COMPILER
from shear.hosted_bootstrap.descriptors import _plain, describe
from shear.relations import relation_of
from tests.live_support import image_state, no_host_lowering
from tests.test_hosted_pipeline import body_node

NODE = EntityID("handle/0.5")
OWNER = EntityID("handle")
WIDTH = 16
ChildCall = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)


def expression(read, node):
    """Symbolically recover only the admitted constructs used on this path."""
    chunk = read(node)
    operands = [expression(read, instruction[1]) for instruction in chunk
                if instruction[0] == "EVAL"]
    match chunk[-2]:
        case ("LIT", ("__type__", "tuple", (value,))):
            return (("literal", value),)
        case ("LIT", value):
            return ("literal", value)
        case ("ARG", name):
            return ("arg", name)
        case ("ITEM",):
            base, index = operands
            assert base == ("arg", "e") and index[0] == "literal"
            return ("item", index[1])
        case ("CALL", helper, arity):
            assert len(operands) == arity
            return ("call", helper, *operands)
        case ("MKTUPLE", size):
            assert len(operands) == size
            return tuple(operands)
        case ("CONCAT",):
            left, right = operands
            return left + right
        case ("EQ",):
            return ("eq", *operands)
        case ("LETBIND", name, body):
            return ("let", name, operands[0], body)
        case ("BRANCH", yes, no):
            return ("branch", operands[0], yes, no)
        case instruction:
            raise ValueError(f"unsupported admitted instruction {instruction[0]}")


def translate(read, source):
    def expr(node):
        return expression(read, node)

    let_op = expr(body_node(source, LOWER_OP))
    assert let_op[:3] == ("let", "op", ("item", 0))
    let_upper = expr(let_op[3])
    assert let_upper[:3] == ("let", "up", ("call", UPPER, ("arg", "op")))
    branch = expr(let_upper[3])
    assert branch[:2] == ("branch", ("eq", ("arg", "up"), ("literal", None)))
    upper = expr(body_node(source, UPPER))
    assert upper[:2] == ("branch", ("eq", ("arg", "op"), ("literal", "add")))
    tag, upper_result = expr(upper[2])
    assert tag == "literal"
    instructions = expr(branch[3])
    assert tuple(map(len, instructions)) == (2, 2, 2, 2, 1, 1)

    globals_ = []
    code = []
    serial = 0

    def literal(value):
        data = value.encode("ascii")
        assert len(data) < WIDTH and data.isalnum()
        name = f"@text{len(globals_)}"
        globals_.append(f'{name} = private constant [{WIDTH} x i8] c"{value}'
                        + r"\00" * (WIDTH - len(data)) + '"')
        return name

    def pointer(value):
        nonlocal serial
        match value:
            case ("literal", text):
                return literal(text)
            case ("arg", "op"):
                return "%op"
            case ("arg", "up"):
                return "%up"
            case ("call", helper, ("item", index), ("arg", "mode")) if helper == CHILD:
                assert index in (1, 2)
                serial += 1
                name = f"child{serial}"
                code.extend([
                    f"%input_{name} = getelementptr i8, ptr %input, i64 {WIDTH * index}",
                    f"%{name} = alloca [{WIDTH} x i8]",
                    f"%status_{name} = call i32 %child(ptr %input_{name}, ptr %{name})",
                    f"%ok_{name} = icmp eq i32 %status_{name}, 0",
                    f"br i1 %ok_{name}, label %{name}_ok, label %fail",
                    f"{name}_ok:",
                ])
                return f"%{name}"
            case _:
                raise ValueError("unsupported arithmetic operand")

    for index, value in enumerate(item for row in instructions for item in row):
        ptr = pointer(value)
        code.append(f"%out{index} = getelementptr i8, ptr %output, i64 {index * WIDTH}")
        code.append(f"call void @llvm.memcpy.p0.p0.i64(ptr %out{index}, "
                    f"ptr {ptr}, i64 {WIDTH}, i1 false)")
    upper_input = literal(upper[1][2][1])
    upper_output = literal(upper_result)
    return "\n".join(globals_) + f"""
declare i32 @strcmp(ptr, ptr)
declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)
define internal ptr @upper(ptr %op) {{
  %cmp = call i32 @strcmp(ptr %op, ptr {upper_input})
  %match = icmp eq i32 %cmp, 0
  %result = select i1 %match, ptr {upper_output}, ptr null
  ret ptr %result
}}
define i32 @lower_op(ptr %input, ptr %output, ptr %child) {{
  %op = getelementptr i8, ptr %input, i64 {WIDTH * let_op[2][1]}
  %up = call ptr @upper(ptr %op)
  %supported = icmp ne ptr %up, null
  br i1 %supported, label %arith, label %fail
arith:
  %upper_witness = getelementptr i8, ptr %output, i64 {WIDTH * 10}
  store i8 1, ptr %upper_witness
  {chr(10).join(code)}
  ret i32 0
fail:
  ret i32 1
}}
"""


def build(root, ir):
    (root / "lower.ll").write_text(ir, encoding="ascii")
    for command in (
        ["llvm-as", "lower.ll", "-o", "lower.bc"],
        ["opt", "-passes=verify", "-disable-output", "lower.bc"],
        ["llc", "-O0", "-relocation-model=pic", "-filetype=obj", "lower.bc", "-o", "lower.o"],
        ["clang", "-shared", "lower.o", "-o", "lower.so"],
    ):
        try:
            subprocess.run(command, cwd=root, check=True)
        except (OSError, subprocess.CalledProcessError) as error:
            raise RuntimeError(f"LLVM tool failure in {command[0]}") from error
    function = C.CDLL(str(root / "lower.so")).lower_op
    function.argtypes = (C.c_void_p, C.c_void_p, ChildCall)
    function.restype = C.c_int
    return function


def invoke(function, args, run_child):
    descriptor, mode = map(_plain, args)
    expected = ("add", EntityID("handle/0.6"), EntityID("handle/0.7"))
    if descriptor != expected or type(mode) is not int or mode != 1:
        raise AdmissionRejected("native lower_op requires old handle/0.5 in node mode")
    source = C.create_string_buffer(3 * WIDTH)
    output = C.create_string_buffer(10 * WIDTH + 1)
    for index, value in enumerate((descriptor[0], *(ref.value for ref in descriptor[1:]))):
        C.memmove(C.addressof(source) + WIDTH * index, value.encode("ascii"), len(value))
    errors = []

    @ChildCall
    def child(incoming, outgoing):
        try:
            operand = EntityID(C.string_at(incoming).decode("ascii"))
            result = _plain(run_child(operand, mode))
            assert result == operand
            value = result.value.encode("ascii")
            assert len(value) < WIDTH
            C.memset(outgoing, 0, WIDTH)
            C.memmove(outgoing, value, len(value))
            return 0
        except Exception as error:
            errors.append(error)
            return 1

    status = function(source, output, child)
    C.memset(source, ord("!"), C.sizeof(source))
    del source, child
    if errors:
        raise errors[0]
    if status:
        raise RuntimeError("verified LLVM lower_op returned failure")
    if output[-1] != b"\x01":
        raise AssertionError("missing native upper witness")
    return output.raw[:-1]


def unpack(data):
    fields = [data[i:i + WIDTH].split(b"\0", 1)[0].decode("ascii")
              for i in range(0, len(data), WIDTH)]
    result = []
    for offset, size in ((0, 2), (2, 2), (4, 2), (6, 2), (8, 1), (9, 1)):
        instruction = fields[offset:offset + size]
        if instruction[0] == "EVAL":
            instruction[1] = EntityID(instruction[1])
        result.append(tuple(instruction))
    return tuple(result)


def main():
    if not __debug__:
        raise RuntimeError("Run the witness with assertions enabled")
    state = image_state()
    target = Runtime(state)
    session = HostedSession(target)
    session.prepare()
    chain = session._chain
    admitted = chain._sets[1]
    compiler = chain._runtime.active
    source = compiler.state
    resolve = admitted.resolver()
    expected = dict(admitted.artifacts())
    original_open = machine._open
    original_run = machine.run
    version = state.values[NODE].version_id
    descriptor = describe(state, NODE, OWNER).value
    oracle = bytecode.lower(relation_of(state.values[NODE]))
    dependencies = set()
    edges = []

    def key(node):
        return node, source.values[node].version_id

    def verify(node, owner):
        old = expected[key(node)]
        seen = admitted.get(*key(node))
        if (chain._runtime.active is not compiler or chain._sets[1] is not admitted
                or seen is not old or old.domain != COMPILER or old.generation != 1
                or old.produced_by != 0 or old.reused_from is not None
                or old.state_id != source.id or old.owner != owner
                or (old.entity, old.version) != key(node)):
            raise AdmissionRejected(
                f"stale compiler binding for {node.value}: expected {old.artifact_id}, "
                f"observed {getattr(seen, 'artifact_id', 'missing')}; restore the G1 binding")
        old.verify()
        if resolve(source, node, owner) is not old.chunk:
            raise AdmissionRejected(f"chunk binding changed for {node.value}")
        return old.chunk

    def read(node):
        owner = source.owner_of(node)
        dependencies.add((node, owner))
        return verify(node, owner)

    def traced(graph, node, owner):
        assert graph is source
        return verify(node, owner)

    def run_child(operand, mode):
        result = original_run(chain._runtime, CHILD, operand, mode, resolver=traced)
        edges.append(CHILD)
        return result

    def opened(frame, args, where=None, operation="call"):
        chunk, env, node = original_open(frame, args, where, operation)
        if frame.entity == COMPILE_NODE:
            if (frame.hold.version is not compiler or target.active.state is not state
                    or session._bound().compiler_generation != 1
                    or len(args) != 1 or _plain(args[0]) != descriptor):
                raise AdmissionRejected("expected old handle/0.5 descriptor at G1")
        if frame.entity != LOWER_OP:
            return chunk, env, node
        assert frame.hold.version is compiler and where[0] == COMPILE_NODE
        assert ("CALL", LOWER_OP, 2) in verify(where[1], COMPILE_NODE)
        for dependency in sorted(dependencies):
            verify(*dependency)
        edges.append(LOWER_OP)
        data = invoke(function, args, run_child)
        edges.insert(1, UPPER)  # Native success and callbacks require the non-null upper edge.
        return (("ARG", "native_result"), ("END",)), {"native_result": unpack(data)}, node

    ir = translate(read, source)
    with TemporaryDirectory() as directory:
        function = build(Path(directory), ir)
        with (patch.object(machine, "_open", opened),
              patch.object(admitted, "_resolve", traced), no_host_lowering()):
            chunk, proof = session.produce(NODE)
            artifact = session.admit(NODE, version, chunk, proof)
            assert chunk == oracle and artifact.chunk is chunk
            assert edges == [LOWER_OP, UPPER, CHILD, CHILD]
            old_version = target.active
            bound = session._bound()
            for opcode, *args in chunk:
                if opcode == "EVAL":
                    ref, = args
                    expected_child = session.admitted(old_version)[ref, state.values[ref].version_id]
                    assert bound._resolver.for_version(old_version, ref, OWNER) is expected_child.chunk

            edges.clear()

            upper_key = key(body_node(source, UPPER))
            replacement = expected[key(body_node(source, CHILD))]
            def snapshot():
                return (target.versions, chain._runtime.versions, old_version.holds,
                        compiler.holds, dict(old_version.cells), dict(compiler.cells),
                        dict(bound._productions), dict(session.admitted(old_version)))

            before = snapshot()
            with patch.dict(admitted._artifacts, {upper_key: replacement}):
                try:
                    session.produce(NODE)
                except AdmissionRejected as error:
                    assert expected[upper_key].artifact_id in str(error)
                    assert replacement.artifact_id in str(error)
                    print(error)
                else:
                    raise AssertionError("accepted stale upper binding")
            assert not edges and target.active is old_version
            assert snapshot() == before
            retry, proof = session.produce(NODE)
            retried = session.admit(NODE, version, retry, proof)
            assert retry == chunk and retried.artifact_id == artifact.artifact_id
            assert edges == [LOWER_OP, UPPER, CHILD, CHILD]
            print("native edges", [edge.value for edge in edges], "exact retry", retry)
            print("checked translation nodes", len(dependencies), "target artifact", artifact.artifact_id)


if __name__ == "__main__":
    main()
