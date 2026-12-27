"""GH-205 offline experiment. Run python3 -m experiments.upper."""
from shear import EntityID, Runtime
from shear.examples.compiler_source import UPPER
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import TARGET
from shear.hosted_bootstrap.seed import compiler_source_state, verified_manifest
from shear.lang import Function
from shear.relations import relation_of
from tests.live_support import no_host_lowering
from tests.test_lang import make_state

from .control_emitter import _serialize
from .native import EMIT, prepare
from .upper_native import check_native


def prepare_emitter():
    def tokens(*parts):
        return ("tuple", *(("lit", p) if isinstance(p, str) else p for p in parts))

    op, value, name, x, y, z = args = [
        ("arg", key) for key in ("op", "value", "name", "x", "y", "z")]
    result = ("tuple",)
    for tag, fragment in (
        ("ARG", ("if", ("eq", value, ("lit", "op")), ("lit", "%input"), ("tuple",))),
        ("LIT", ("if", ("eq", value, ("lit", None)),
                 ("lit", "null"), tokens("@s_", value))),
        ("EQ", tokens("  %cmp", name, " = call i32 @strcmp(ptr ", x, ", ptr ", y,
                      ")\n  %same", name, " = icmp eq i32 %cmp", name, ", 0\n")),
        ("BRANCH", tokens(x, "  br i1 %same", name, ", label %yes", name,
                          ", label %no", name, "\nyes", name, ":\n", y,
                          "no", name, ":\n", z)),
    ):
        result = ("if", ("eq", op, ("lit", tag)), fragment, result)
    body = ("if", ("arg", "returns"), tokens("  ret ptr ", result, "\n"), result)
    params = tuple(a[1] for a in args) + ("returns",)
    return prepare(make_state({EMIT: Function(params, body)}))


def translate(session, version, owner, emitter):
    target = session._bound()
    if owner != UPPER or version is not session.target_runtime.active or (
            version.state.id != compiler_source_state().id or target.compiler_generation != 1):
        raise AdmissionRejected("wrong upper binding")
    state = version.state
    admitted = session.admitted(version)
    chunks = {}
    records = {}
    strings = set()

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
            raise AdmissionRejected("unexpected upper provenance")
        rel = relation_of(state.values[node])
        edges = rel.roles
        match rel.kind:
            case "if":
                expected = (("EVAL", edges["cond"]), ("BRANCH", edges["then"], edges["else"]))
            case "eq":
                expected = (("EVAL", edges["left"]), ("EVAL", edges["right"]), ("EQ",))
            case "arg" | "lit":
                expected = ((rel.kind.upper(), rel.payload),)
                if rel.kind == "lit" and rel.payload is not None:
                    if not (rel.payload.isascii() and rel.payload.isalpha()):
                        raise ValueError("unsupported string constant")
                    strings.add(rel.payload)
            case _:
                raise ValueError("outside upper grammar")
        if chunk != (*expected, ("END",)):
            raise AdmissionRejected("unexpected upper chunk")
        chunks[node] = chunk
        records[node.value] = (key[1].value, artifact.artifact_id)
        for child in edges.values():
            read(child)

    root = relation_of(state.values[owner]).roles["body"]
    read(root)

    def visit(node, tail=False):
        chunk = chunks[node]
        op, *data = chunk[-2]
        operands = [visit(ins[1]) for ins in chunk if ins[0] == "EVAL"]
        if op == "BRANCH":
            operands.extend(visit(child, True) for child in data)
        operands.extend([False] * (3 - len(operands)))
        condition = chunk[0][1] if op == "BRANCH" else node
        return _serialize(emitter.run(
            EMIT, op, data[0] if op in ("ARG", "LIT") else None,
            str(names[condition]), *operands, tail and op == "LIT"))

    names = {node: i for i, node in enumerate(sorted(chunks))}
    constants = "".join(
        f'@s_{s} = private constant [{len(s)+1} x i8] c"{s}\\00"\n' for s in sorted(strings))
    ir = (constants + "declare i32 @strcmp(ptr, ptr)\ndefine ptr @upper(ptr %input) {\n"
          + visit(root, True) + "}\n")
    return ir, dict(state=state.id.value, owner=owner.value, nodes=records,
                    compiler=session.compiler_source_state.id.value,
                    emitter=emitter.target_runtime.active.state.id.value)


def main():
    verified_manifest()
    session = prepare(compiler_source_state())
    emitter = prepare_emitter()
    version = session.target_runtime.active
    other = Runtime(version.state).active

    class Forbidden:
        def run(self, *args):
            raise AssertionError("emitted before checking binding")

    with no_host_lowering():
        before = translate(session, version, UPPER, emitter)
        for wrong, owner in ((version, EntityID("lower")), (other, UPPER)):
            try:
                translate(session, wrong, owner, Forbidden())
            except AdmissionRejected as error:
                if str(error) != "wrong upper binding":
                    raise
            else:
                raise AssertionError("accepted wrong binding")
            if translate(session, version, UPPER, emitter) != before:
                raise AssertionError("recovery changed IR or provenance")
            print("recovered after wrong", "owner" if wrong is version else "version")
        ir, records = before
        print(records, ir)
        check_native(ir, lambda value: session.run(UPPER, value))


if __name__ == "__main__":
    main()
