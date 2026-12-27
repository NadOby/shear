"""GH-188 offline lowering of authenticated, bounded control trees."""
from shear.canonical import canonicalize, canonical_serialize
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import TARGET
from shear.lang import Function, function_at
from shear.relations import relation_of
from tests.test_lang import make_state

from .native import EMIT, prepare


def subset(function):
    if not isinstance(function, Function) or not 1 <= len(function.params) <= 3:
        raise ValueError("expected one to three parameters")

    def check(expr, role, depth):
        match expr:
            case ("arg", name) if name in function.params and role != "condition":
                return
            case ("lit", n) if type(n) is int and n == 0 and role != "condition":
                return
            case (op, left, right) if (op, role) in (("sub", "tail"), ("lt", "condition")):
                check(left, "atom", depth)
                check(right, "atom", depth)
            case ("if", cond, yes, no) if role == "tail" and depth < 2:
                check(cond, "condition", depth)
                check(yes, "tail", depth + 1)
                check(no, "tail", depth + 1)
            case _:
                raise ValueError(f"unsupported {role} expression")

    check(function.body, "tail", 0)


def prepare_emitter(unsigned=False, reverse_sub=False):
    def arg(name):
        return ("arg", name)

    def tokens(*parts):
        return ("tuple", *(("lit", p) if isinstance(p, str) else p for p in parts))

    def select(instruction, yes, no):
        return ("if", ("eq", arg("opcode"), instruction), yes, no)

    atom = select(tokens("LIT", ("lit", 0)), ("lit", "0"), ("tuple",))
    for slot in "abc":
        atom = select(tokens("ARG", arg(slot)), ("lit", "%" + slot), atom)
    result = ("if", arg("tail"), tokens("  ret i64 ", atom, "\n"), atom)
    x, y, z = map(arg, ("first", "second", "third"))
    lhs, rhs = (y, x) if reverse_sub else (x, y)
    name = arg("fresh")
    result = select(tokens("SUB"), tokens(
        "  %v", name, " = sub i64 ", lhs, ", ", rhs, "\n  ret i64 %v", name, "\n"), result)
    predicate = "ult" if unsigned else "slt"
    result = select(tokens("LT"), tokens("icmp ", predicate, " i64 ", x, ", ", y), result)
    result = select(tokens("BRANCH", arg("yes"), arg("no")), tokens(
        "  %v", name, " = ", x, "\n  br i1 %v", name,
        ", label %t", name, ", label %f", name, "\nt", name, ":\n", y,
        "f", name, ":\n", z), result)
    params = ("opcode", "tail", "a", "b", "c", "fresh", "yes", "no", "first", "second", "third")
    return prepare(make_state({EMIT: Function(params, result)}))


def _serialize(tokens):
    if isinstance(tokens, str):
        return tokens
    if not isinstance(tokens, tuple) or not tokens:
        raise ValueError("unsupported emitter output")
    return "".join(map(_serialize, tokens))


def translate(session, version, emitter):
    state = version.state
    target = session._bound()
    if version is not session.target_runtime.active or target.compiler_generation != 1:
        raise AdmissionRejected("wrong active version or generation")
    owner, = [key for key, value in state.values.items()
              if (rel := relation_of(value)) and rel.kind == "definition"]
    function = function_at(state, owner)
    subset(function)
    if make_state({owner: function}).id != state.id:
        raise ValueError("expected a single loaded function tree")
    params = function.params + (False,) * (3 - len(function.params))
    admitted = session.admitted(version)
    records = {}

    def read(node):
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
        rel = relation_of(state.values[node])
        edges = rel.roles
        if rel.kind == "if":
            expected = (("EVAL", edges["cond"]), ("BRANCH", edges["then"], edges["else"]))
        elif rel.kind in ("lt", "sub"):
            guard = ("INT", rel.kind)
            expected = (("EVAL", edges["left"]), guard, ("EVAL", edges["right"]), guard,
                        (rel.kind.upper(),))
        else:
            expected = ((rel.kind.upper(), rel.payload),)
        if canonical_serialize(canonicalize(chunk)) != canonical_serialize(
                canonicalize((*expected, ("END",)))):
            raise ValueError(f"unsupported chunk at {node.value}")
        records[node.value] = [key[1].value, artifact.artifact_id]
        return chunk

    # Authenticate the whole tree, including untaken arms, before emitting.
    chunks = {key: read(key) for key in state.values if key != owner}
    if len(records) != len(admitted):
        raise AdmissionRejected("unexpected artifacts")
    names = {node: str(i) for i, node in enumerate(sorted(chunks))}

    def visit(node, tail):
        chunk = chunks[node]
        opcode = chunk[-2]
        operands = [visit(ins[1], False) for ins in chunk if ins[0] == "EVAL"]
        yes = no = ""
        if opcode[0] == "BRANCH":
            yes, no = (child.value for child in opcode[1:])
            operands.extend(visit(child, True) for child in opcode[1:])
            opcode = (opcode[0], yes, no)
        operands.extend([False] * (3 - len(operands)))
        return _serialize(emitter.run(EMIT, opcode, tail, *params, names[node], yes, no, *operands))

    root = relation_of(state.values[owner]).roles["body"]
    body = visit(root, True)
    source = "define i64 @control(i64 %a, i64 %b, i64 %c) {\n" + body + "}\n"
    return source, dict(compiler=session.compiler_source_state.id.value,
                        emitter=emitter.target_runtime.active.state.id.value,
                        generation=1, state=state.id.value, nodes=records)
