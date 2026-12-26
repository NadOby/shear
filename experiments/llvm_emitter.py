"""GH-184 direct LLVM translation of the frozen GH-137 subset.

Mirror the reference traversal locally so the C11 control stays unchanged.
"""
from shear import EntityID as ID
from shear.canonical import canonicalize, canonical_serialize
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import TARGET
from shear.lang import Function
from tests.test_lang import make_state

from .native import CONDITIONAL, EMIT, ENDS, ENTRY, OFFSET, PLAN, graph, prepare


def prepare_emitter():
    def resolve(parameter, literal, result, fallback=("tuple",)):
        lhs = (("arg", "lhs"), ("tuple", ("lit", "ARG"), ("lit", parameter)))
        rhs = (("arg", "rhs"), ("tuple", ("lit", "LIT"), ("lit", literal)))
        def evaluation(name):
            return ("tuple", ("lit", "EVAL"), ("arg", name))

        supplied = ("tuple", evaluation("first"), ("arg", "left"),
                    evaluation("second"), ("arg", "right"))
        matches = ("if", ("eq", supplied, ("tuple", *lhs, *rhs)), ("lit", True),
                   ("eq", supplied, ("tuple", *rhs, *lhs)))
        return ("if", ("eq", ("arg", "lhs"), ("arg", "rhs")), ("tuple",),
                ("if", matches, result, fallback))

    body = ("tuple",)
    for amount in (7, 9):
        tokens = ("tuple", ("lit", "  %sum = add i64 %y, "), ("lit", str(amount)))
        body = resolve("y", amount, tokens, body)
    body = ("if", ("eq", ("arg", "opcode"), ("tuple", ("lit", "ADD"))), body, ("tuple",))

    def operation(slot):
        shape = ("arg", slot)
        call = ("tuple", ("tuple", ("lit", "EVAL"), ("arg", "dependency")),
                ("tuple", ("lit", "CALL"), ("lit", "offset"), ("lit", 1)))
        identity = ("tuple", ("tuple", ("lit", "ARG"), ("lit", "x")))
        resolved = ("if", ("eq", ("arg", "argument"), identity), ("lit", "call"), ("lit", False))
        return ("if", ("eq", shape, call), resolved,
                ("if", ("eq", shape, identity), ("lit", "identity"), ("lit", False)))

    def select(name):
        edge = ("arg", name)
        first = ("eq", edge, ("arg", "first"))
        second = ("eq", edge, ("arg", "second"))
        return ("if", first, ("if", second, ("lit", False), operation("left")),
                ("if", second, operation("right"), ("lit", False)))

    expected_edge = ("tuple", ("lit", "BRANCH"), ("arg", "then"), ("arg", "else"))
    plan = ("if", ("eq", ("arg", "instruction"), expected_edge),
            ("tuple", select("then"), select("else")), ("tuple",))

    def result(name):
        return ("if", ("eq", ("arg", name), ("lit", "call")),
                ("lit", "  %result = call i64 @offset(i64 %x)\n  ret i64 %result"),
                ("if", ("eq", ("arg", name), ("lit", "identity")),
                 ("lit", "  ret i64 %x"), ("lit", False)))

    branch = ("tuple", ("lit", "  %negative = icmp slt i64 %x, 0"),
              ("lit", "  br i1 %negative, label %then, label %else"),
              ("lit", "then:"), result("then"), ("lit", "else:"), result("else"))
    branch = resolve("x", 0, branch)
    for name, expected in (("comparison", ("tuple", ("lit", "LT"))), ("edge", ("lit", "BRANCH"))):
        branch = ("if", ("eq", ("arg", name), expected), branch, ("tuple",))
    expected_condition = ("tuple", ("lit", "EVAL"), ("arg", "target"))
    branch = ("if", ("eq", ("arg", "condition"), expected_condition), branch, ("tuple",))
    branch = ("if", ("eq", ("arg", "target"), ("lit", "")), ("tuple",), branch)
    guards = ("lhs_guard", "rhs_guard")

    def guarded(operation, tokens):
        expected = ("tuple", ("lit", "INT"), ("lit", operation))
        for name in guards:
            tokens = ("if", ("eq", ("arg", name), expected), tokens, ("tuple",))
        return tokens

    return prepare(make_state({
        ENDS: Function(("tails",), ("eq", ("arg", "tails"),
                                    ("tuple", *(("tuple", ("lit", "END")),) * 10))),
        EMIT: Function((*guards, "opcode", "lhs", "rhs", "first", "left", "second", "right"), guarded("add", body)),
        PLAN: Function(("instruction", "then", "else", "dependency", "argument",
                        "first", "left", "second", "right"), plan),
        CONDITIONAL: Function((*guards, "comparison", "lhs", "rhs", "first", "left",
                               "second", "right", "edge", "then", "else",
                               "condition", "target"), guarded("lt", branch)),
    }))


def translate(session, version, emitter):
    state = version.state
    target = session._bound()
    if version is not session.target_runtime.active or target.compiler_generation != 1:
        raise AdmissionRejected("wrong active version or generation")
    constants = {graph(n).id: n for n in (7, 9)}
    if state.id not in constants:
        raise ValueError("outside the frozen graph subset")
    admitted = session.admitted(version)
    records = {}

    tails = []

    def read(owner, index, *instructions):
        node = ID(f"{owner.value}/0.{index}")
        key = node, state.values[node].version_id
        chunk = target._resolver.for_version(version, node, owner)
        artifact = admitted[key]
        artifact.verify()
        if (artifact.chunk is not chunk or artifact.domain != TARGET
                or artifact.state_id != state.id or artifact.owner != owner
                or (artifact.entity, artifact.version) != key
                or artifact.produced_by != 1 or artifact.generation is not None
                or artifact.reused_from is not None):
            raise AdmissionRejected("unexpected target provenance")
        expected = (*instructions, ("END",))
        if canonical_serialize(canonicalize(chunk)) != canonical_serialize(canonicalize(expected)):
            raise ValueError(f"unsupported chunk at {node.value}")
        tails.append(chunk[-1])
        records[node.value] = [key[1].value, artifact.artifact_id]
        return chunk

    # Fixed topology makes all edges explicit, including the untaken arm.
    def binary(owner, index, op):
        left = ID(f"{owner.value}/0.{index + 1}")
        right = ID(f"{owner.value}/0.{index + 2}")
        chunk = read(owner, index, ("EVAL", left), ("INT", op),
                     ("EVAL", right), ("INT", op), (op.upper(),))
        return chunk

    root = read(ENTRY, 0, ("EVAL", ID("entry/0.1")),
         ("BRANCH", ID("entry/0.4"), ID("entry/0.6")))
    comparison = binary(ENTRY, 1, "lt")
    variable = read(ENTRY, 2, ("ARG", "x"))
    argument = read(ENTRY, 5, ("ARG", "x"))
    threshold = read(ENTRY, 3, ("LIT", 0))
    identity = read(ENTRY, 6, ("ARG", "x"))
    call = read(ENTRY, 4, ("EVAL", ID("entry/0.5")), ("CALL", OFFSET, 1))
    arithmetic = binary(OFFSET, 0, "add")
    parameter = read(OFFSET, 1, ("ARG", "y"))
    literal = read(OFFSET, 2, ("LIT", constants[state.id]))
    if len(records) != len(admitted):
        raise AdmissionRejected("unexpected artifacts")

    if emitter.run(ENDS, tuple(tails)) is not True:
        raise ValueError("unsupported chunk terminators")

    def instructions(chunk):
        return tuple(tuple(item.value if isinstance(item, ID) else item for item in instruction)
                     for instruction in chunk[:-1])

    def describe(node, chunk):
        instruction, = instructions(chunk)
        return node.value, instruction

    def evaluation(instruction):
        opcode, operand = instruction
        return opcode, operand.value

    tokens = emitter.run(EMIT, arithmetic[1], arithmetic[3],
                         arithmetic[4], evaluation(arithmetic[0]), evaluation(arithmetic[2]),
                         *describe(ID("offset/0.1"), parameter),
                         *describe(ID("offset/0.2"), literal))
    if tokens != ("  %sum = add i64 %y, ", str(constants[state.id])):
        raise ValueError("unsupported offset expression")
    expression = "".join(tokens)
    edge = instructions(root)[1]
    successors = emitter.run(PLAN, edge, ID("entry/0.4").value, ID("entry/0.6").value,
                             ID("entry/0.5").value, instructions(argument),
                             ID("entry/0.6").value, instructions(identity),
                             ID("entry/0.4").value, instructions(call))
    if successors != ("call", "identity"):
        raise ValueError("unsupported successor plan")
    branch = emitter.run(CONDITIONAL, comparison[1], comparison[3],
                         comparison[4], evaluation(comparison[0]),
                         evaluation(comparison[2]), *describe(ID("entry/0.2"), variable),
                         *describe(ID("entry/0.3"), threshold), edge[0], *successors,
                         evaluation(root[0]), ID("entry/0.1").value)
    if branch != ("  %negative = icmp slt i64 %x, 0",
                  "  br i1 %negative, label %then, label %else",
                  "then:", "  %result = call i64 @offset(i64 %x)\n  ret i64 %result",
                  "else:", "  ret i64 %x"):
        raise ValueError("unsupported entry conditional")
    conditional = "\n".join(branch)
    source = f"""declare void @wrong_kind() noreturn

define internal i64 @offset(i64 %y) {{
{expression}
  ret i64 %sum
}}

define i64 @entry(i64 %boolean, i64 %x) {{
  %invalid = icmp ne i64 %boolean, 0
  br i1 %invalid, label %error, label %compare
error:
  call void @wrong_kind()
  unreachable
compare:
{conditional}
}}
"""
    return source, dict(compiler=session.compiler_source_state.id.value,
                        emitter=emitter.target_runtime.active.state.id.value,
                        generation=1, state=state.id.value, nodes=records)
