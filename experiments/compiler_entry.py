"""GH-239 native production through the existing hosted admission boundary."""
from contextlib import ExitStack
import ctypes as C
from dataclasses import dataclass
from hashlib import sha256
import json
import multiprocessing
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from unittest.mock import patch

from shear import EntityID, machine
from shear.canonical import CanonicalNode
from shear.examples.compiler_source import CHILD
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.descriptors import _plain, decode_chunk, describe
from shear.hosted_bootstrap.trace import HOST_LOWER
from shear.lang import LanguageError, _definition_of
from tests.live_support import no_host_lowering
from tests.test_hosted_pipeline import body_node

from . import a3
from .compiler_call_llvm import (
    EMPTY_TUPLE_PAYLOAD, EXTENDED_RESULT_CAPACITY, NONE_PAYLOAD, OPERAND_SLOTS,
    EIGHT_OPERAND_SLOTS, SIX_OPERAND_SLOTS, STRUCTURED_HEADER, STRUCTURED_MARKER,
)
from .compiler_entry_llvm import CAPACITY, WIDTH, translate

NODE = EntityID("gh66_target/0.6")
OWNER = EntityID("gh66_target")
VERSION = "cf8214067fc47e8b549f2ed44a664e2738b597f7344090742e0b5cab496d192b"
LOWER = EntityID("lower_op/0.0")
SERVICE = C.CFUNCTYPE(C.c_int, C.c_int, C.c_void_p, C.c_int, C.c_void_p)
EVENTS = ("compile_node", "lower_op", "op", "upper", "child")
ENVELOPE_LIMIT = 8192
ORDERED_ENVELOPE_LIMIT = 65536


class StaleBinding(AdmissionRejected):
    """The executable's owning admission no longer supplies its binding."""


class ProducerFailure(RuntimeError):
    """The producer failed at the process or native execution boundary."""


class ProducerLanguageFailure(ProducerFailure):
    """An admitted hosted helper raised a SHEAR language error."""


class ResultExtent(a3.TransportError):
    """The successful producer frame has an invalid result extent."""

    def __init__(self, expected, measured, capacity):
        self.expected_bytes = expected
        self.measured_bytes = measured
        super().__init__(
            f"receiver transport result extent has {measured} bytes available, "
            f"declared {expected}, capacity {capacity}; restore a complete producer frame and retry"
        )


class SemanticMismatch(ValueError):
    """The test oracle found a semantic difference before admission."""

    def __init__(self, differences, *, descriptor=None, recovery=None):
        target = "" if descriptor is None else f" for {descriptor}"
        action = "" if recovery is None else f"; {recovery}"
        super().__init__(f"native result differs from hosted oracle{target}: {differences}{action}")
        self.differences = differences


@dataclass(frozen=True)
class Invocation:
    chunk: tuple
    events: tuple
    bindings: tuple

    @property
    def path(self):
        return tuple(event[0] for event in self.events)


@dataclass(frozen=True)
class Admission:
    chunk: tuple
    path: tuple
    children: tuple
    artifact_id: str


@dataclass(frozen=True)
class Evidence:
    oracle: tuple
    first: Admission
    retry: Admission
    mutant_differences: tuple


def build(root, ir):
    root.mkdir()
    (root / "entry.ll").write_text(ir, encoding="ascii")
    for command in (
        ("llvm-as", "entry.ll", "-o", "entry.bc"),
        ("opt", "-passes=verify", "-disable-output", "entry.bc"),
        ("llc", "-O0", "-relocation-model=pic", "-filetype=obj", "entry.bc", "-o", "entry.o"),
        ("clang", "-shared", "entry.o", "-o", "entry.so"),
    ):
        a3.tool(root, *command)
    library_path = root / "entry.so"
    library = C.CDLL(str(library_path))
    function = library.compile_node
    function.argtypes = (C.c_void_p, C.c_void_p, SERVICE)
    function.restype = C.c_int
    return function, sha256(library_path.read_bytes()).hexdigest()


def encode_descriptor(descriptor):
    operands, identity = descriptor.value
    op, *children = operands
    if op == "arg" and len(children) == 1 and type(children[0]) is str:
        fields = operands
    elif op == "lit" and len(children) == 1 and type(children[0]) is int:
        value = children[0]
        if not -10 ** (WIDTH - 2) < value < 10 ** (WIDTH - 1):
            raise AdmissionRejected("descriptor outside native transport bounds")
        fields = op, str(value)
    elif (op, len(children)) in (("add", 2), ("if", 3), ("eq", 2)):
        fields = (op, *(item.value for item in children))
    else:
        raise AdmissionRejected("unsupported native descriptor operands")
    try:
        encoded = tuple(field.encode("ascii") for field in
                        (*fields, *(item.value for item in identity)))
    except UnicodeEncodeError as error:
        raise AdmissionRejected("descriptor outside native transport bounds") from error
    if any(not field or len(field) >= WIDTH or b"\0" in field for field in encoded):
        raise AdmissionRejected("descriptor outside native transport bounds")
    operand_count = len(operands)
    padding = b"\0" * ((4 - operand_count) * WIDTH)
    slots = tuple(field.ljust(WIDTH, b"\0") for field in encoded)
    return b"".join((*slots[:operand_count], padding, *slots[operand_count:]))


def check_operand_capacity(descriptor, operand_slots):
    if (operand_slots not in (OPERAND_SLOTS, SIX_OPERAND_SLOTS, EIGHT_OPERAND_SLOTS)
            or not 1 <= len(descriptor.value[0]) <= operand_slots):
        raise AdmissionRejected("descriptor outside native operand capacity")


def structured_element(value, *, checked_empty_tuple=False):
    """Return element bytes, or empty bytes for an enabled canonical empty tuple."""
    if type(value) is not CanonicalNode or len(value) != 3:
        return None
    marker, kind, payload = value
    if (type(marker) is not str or marker != "__type__"
            or type(kind) is not str or kind != "tuple"
            or type(payload) is not tuple):
        return None
    if checked_empty_tuple and not payload:
        return b""
    if len(payload) != 1:
        return None
    element, = payload
    if (type(element) is str and 0 < len(element) <= WIDTH - 4
            and element.isascii() and "\0" not in element):
        return element.encode("ascii")
    return None


def encode_ordered_descriptor(descriptor, *, operand_slots=OPERAND_SLOTS,
                              checked_none=False, checked_structured=False,
                              checked_empty_tuple=False):
    check_operand_capacity(descriptor, operand_slots)
    operands, identity = descriptor.value
    fields = (*operands, *identity)
    encoded = []
    for index, field in enumerate(fields):
        if (checked_none and descriptor.kind == "lit" and len(operands) == 2
                and index == 1 and field is None):
            encoded.append(NONE_PAYLOAD)
            continue
        if (checked_structured
                and operand_slots in (SIX_OPERAND_SLOTS, EIGHT_OPERAND_SLOTS)
                and descriptor.kind == operands[0] == "lit" and len(operands) == 2
                and index == 1):
            element = structured_element(
                field, checked_empty_tuple=checked_empty_tuple and checked_none)
            if element is not None:
                raw = (STRUCTURED_HEADER + bytes((len(element),)) + element
                       if element else EMPTY_TUPLE_PAYLOAD)
                encoded.append(raw.ljust(WIDTH, b"\0"))
                continue
        if hasattr(field, "value"):
            field = field.value
        if type(field) is int:
            field = str(field)
        if type(field) is not str:
            raise AdmissionRejected("unsupported native descriptor field type")
        try:
            data = field.encode("ascii")
        except UnicodeEncodeError as error:
            raise AdmissionRejected("descriptor outside native transport bounds") from error
        if not 0 < len(data) < WIDTH or b"\0" in data:
            raise AdmissionRejected("descriptor outside native transport bounds")
        encoded.append(data.ljust(WIDTH, b"\0"))
    encoded[len(operands):len(operands)] = [bytes(WIDTH)] * (operand_slots - len(operands))
    return b"".join(encoded)


def decode(payload, *, checked_empty_tuple=False, result_capacity=CAPACITY):
    """Decode bounded row arities and field types supplied by the producer."""
    if not payload or len(payload) > result_capacity or not 1 <= payload[0] <= 16:
        raise a3.TransportError("invalid native chunk size or arity")
    offset = 1
    rows = []
    for _ in range(payload[0]):
        if offset == len(payload) or not 1 <= payload[offset] <= 8:
            raise a3.TransportError("invalid native instruction arity")
        count = payload[offset]
        offset += 1
        row = []
        for _ in range(count):
            if offset + 1 + WIDTH > len(payload):
                raise a3.TransportError("truncated native field")
            tag = payload[offset]
            raw = payload[offset + 1:offset + 1 + WIDTH]
            offset += 1 + WIDTH
            if tag == ord("N"):
                if raw != NONE_PAYLOAD:
                    raise a3.TransportError("invalid native None payload")
                row.append(None)
                continue
            if tag == ord(STRUCTURED_MARKER):
                if count != 2 or row != ["LIT"] or type(row[0]) is not str:
                    raise a3.TransportError("invalid native structured literal field")
                if checked_empty_tuple and raw == EMPTY_TUPLE_PAYLOAD:
                    row.append(CanonicalNode(("__type__", "tuple", ())))
                    continue
                size = raw[3]
                element = raw[4:4 + size]
                if (raw[:3] != STRUCTURED_HEADER
                        or not 1 <= size <= WIDTH - 4
                        or any(not 1 <= byte <= 127 for byte in element)
                        or any(raw[4 + size:])):
                    raise a3.TransportError("invalid native structured literal field")
                row.append(CanonicalNode(("__type__", "tuple", (element.decode("ascii"),))))
                continue
            text, terminator, padding = raw.partition(b"\0")
            if tag not in b"SEI" or not text or not terminator or any(padding):
                raise a3.TransportError("invalid native field tag or padding")
            try:
                value = text.decode("ascii")
            except UnicodeDecodeError as error:
                raise a3.TransportError("invalid native field encoding") from error
            if tag == ord("I"):
                try:
                    integer = int(value)
                except ValueError as error:
                    raise a3.TransportError("invalid native integer encoding") from error
                if str(integer) != value:
                    raise a3.TransportError("invalid native integer encoding")
                value = integer
            elif tag == ord("E"):
                value = EntityID(value)
            row.append(value)
        rows.append(tuple(row))
    if offset != len(payload):
        raise a3.TransportError("trailing native payload bytes")
    return decode_chunk(tuple(rows))


def binding_record(artifact):
    return (artifact.entity.value, artifact.version.value, artifact.owner.value,
            artifact.artifact_id, repr(artifact.chunk))


def invoke(function, descriptor, compiler, suppliers=(), *, operand_slots=OPERAND_SLOTS,
           checked_none=False, checked_structured=False, checked_empty_tuple=False,
           result_capacity=CAPACITY):
    """Run inside the producer only. Return copied bytes and observed events."""
    encoded = (encode_ordered_descriptor(
                   descriptor, operand_slots=operand_slots, checked_none=checked_none,
                   checked_structured=checked_structured, checked_empty_tuple=checked_empty_tuple)
               if suppliers else encode_descriptor(descriptor))
    source = C.create_string_buffer(encoded)
    output = C.create_string_buffer(result_capacity)
    events = []
    bindings = []
    errors = []
    baseline = a3.snapshot((compiler,))
    version = compiler.version
    resolver = compiler.admission.resolver()

    def resolve(state, node, owner):
        if state is not version.state or compiler.runtime.active is not version:
            raise AdmissionRejected("hosted child lost its owning compiler version")
        chunk = resolver(state, node, owner)
        artifact = compiler.admission.get(node, state.values[node].version_id)
        if chunk is not artifact.chunk or artifact.owner != owner:
            raise AdmissionRejected("hosted child lost its admitted chunk binding")
        bindings.append(binding_record(artifact))
        return chunk

    @SERVICE
    def service(code, incoming, mode, outgoing):
        try:
            if 6 <= code < 6 + len(suppliers):
                artifact = suppliers[code - 6]
                if resolve(version.state, artifact.entity, artifact.owner) is not artifact.chunk:
                    raise AdmissionRejected("native supplier lost its admitted chunk binding")
                return 0
            if not 1 <= code <= len(EVENTS):
                raise ProducerFailure("unexpected native service code")
            field = C.string_at(incoming, WIDTH).split(b"\0", 1)[0].decode("ascii") if incoming else None
            event = EVENTS[code - 1]
            events.append((event, field, mode))
            if event == "child":
                operand = EntityID(field)
                result = _plain(machine.run(compiler.runtime, CHILD, operand, mode,
                                            resolver=resolve))
                if type(result) is not EntityID:
                    raise ProducerFailure("admitted child returned an unsupported transport type")
                data = result.value.encode("ascii")
                if not 0 < len(data) < WIDTH:
                    raise ProducerFailure("admitted child result exceeded transport bounds")
                C.memset(outgoing, 0, WIDTH)
                C.memmove(outgoing, data, len(data))
            return 0
        except Exception as error:
            errors.append(error)
            return 1

    try:
        size = function(source, output, service)
        if errors:
            raise errors[0]
        if not 0 < size <= result_capacity:
            raise ProducerFailure("LLVM entry refused the checked native path")
        if a3.snapshot((compiler,)) != baseline:
            raise ProducerFailure("compiler runtime state changed during native production")
        return output.raw[:size], tuple(events), tuple(bindings)
    finally:
        C.memset(source, ord("!"), C.sizeof(source))
        C.memset(output, 0, C.sizeof(output))


def produce_bytes(stream, function, descriptor, compiler, suppliers=(), *,
                  operand_slots=OPERAND_SLOTS, checked_none=False,
                  checked_structured=False, checked_empty_tuple=False, result_capacity=CAPACITY):
    """Producer process entry. The receiver decodes only after a successful join."""
    try:
        payload, events, bindings = invoke(
            function, descriptor, compiler, suppliers, operand_slots=operand_slots,
            checked_none=checked_none, checked_structured=checked_structured,
            checked_empty_tuple=checked_empty_tuple, result_capacity=result_capacity)
    except LanguageError:
        stream.write(b"L")
    except AdmissionRejected:
        stream.write(b"A")
    except ProducerFailure:
        stream.write(b"N")
    else:
        metadata = json.dumps((events, bindings), separators=(",", ":")).encode("ascii")
        packet = b"S" + len(payload).to_bytes(2, "little") + payload + metadata
        limit = ORDERED_ENVELOPE_LIMIT if suppliers else ENVELOPE_LIMIT
        if len(packet) > limit:
            stream.write(b"T")
        else:
            stream.write(packet)
    stream.flush()


def checked_result_extent(packet, capacity):
    size = int.from_bytes(packet[1:3], "little")
    available = len(packet) - 3
    if not 0 < size <= capacity or size >= available:
        raise ResultExtent(size, available, capacity)
    return size


def subprocess_invocation(function, descriptor, compiler, suppliers=(), *,
                          operand_slots=OPERAND_SLOTS, checked_none=False,
                          checked_structured=False, checked_empty_tuple=False,
                          checked_result_transport=False):
    result_capacity = EXTENDED_RESULT_CAPACITY if checked_result_transport else CAPACITY
    if suppliers:
        check_operand_capacity(descriptor, operand_slots)
    # This single-threaded experiment forks the prepared compiler and loaded
    # image so the admitted child helper executes inside the producer.
    context = multiprocessing.get_context("fork")
    with TemporaryFile() as stream:
        process = context.Process(target=produce_bytes,
                                  args=(stream, function, descriptor, compiler, suppliers),
                                  kwargs={"operand_slots": operand_slots, "checked_none": checked_none,
                                          "checked_structured": checked_structured,
                                          "checked_empty_tuple": checked_empty_tuple,
                                          "result_capacity": result_capacity})
        process.start()
        try:
            process.join(20)
            if process.is_alive():
                raise ProducerFailure("native producer timed out")
            if process.exitcode != 0:
                raise ProducerFailure(f"native producer process exited with {process.exitcode}")
        finally:
            if process.is_alive():
                process.kill()
                process.join()
            process.close()
        stream.seek(0)
        limit = ORDERED_ENVELOPE_LIMIT if suppliers else ENVELOPE_LIMIT
        packet = stream.read(limit + 1)
    if packet == b"L":
        raise ProducerLanguageFailure("admitted child raised a SHEAR language error")
    if packet == b"A":
        raise AdmissionRejected("admitted child refused its compiler binding")
    if packet == b"N":
        raise ProducerFailure("native compiler or hosted child service failed")
    if not 3 < len(packet) <= limit or packet[:1] != b"S":
        raise a3.TransportError("invalid native producer envelope")
    if checked_result_transport:
        size = checked_result_extent(packet, result_capacity)
    else:
        size = int.from_bytes(packet[1:3], "little")
        if not 0 < size <= CAPACITY or 3 + size >= len(packet):
            raise a3.TransportError("invalid native producer payload size")
    payload = packet[3:3 + size]
    if checked_result_transport:
        chunk = decode(payload, checked_empty_tuple=checked_empty_tuple,
                       result_capacity=result_capacity)
    elif (checked_empty_tuple and checked_structured and checked_none
            and operand_slots == SIX_OPERAND_SLOTS):
        chunk = decode(payload, checked_empty_tuple=True)
    else:
        chunk = decode(payload)
    try:
        trace = json.loads(packet[3 + size:])
    except (UnicodeDecodeError, ValueError) as error:
        raise a3.TransportError("invalid native producer trace") from error
    match trace:
        case [list() as events, list() as bindings]:
            if (all(isinstance(event, list) and len(event) == 3 for event in events)
                    and all(isinstance(binding, list) and len(binding) == 5
                            for binding in bindings)):
                return Invocation(chunk, tuple(map(tuple, events)), tuple(map(tuple, bindings)))
    raise a3.TransportError("malformed native producer trace records")


def differences(expected, observed, path="$"):
    if (type(expected) is type(observed) and type(expected) in (tuple, CanonicalNode)
            and len(expected) == len(observed)):
        return tuple(change for index, (left, right) in enumerate(zip(expected, observed, strict=True))
                     for change in differences(left, right, f"{path}[{index}]"))
    return () if a3.exact(observed, expected) else ((path, expected, observed),)


def binding_snapshot(inventories):
    """Object identities of each current admission and its two bindings."""
    return tuple(
        (id(admission), tuple((key, id(artifact))
                              for key, artifact in admission.artifacts().items()),
         tuple((key, id(chunk)) for key, chunk in admission.chunks().items()))
        for admission in (item.current_set() for item in inventories)
    )


def replay(*, report=False, execute=None):
    if not __debug__:
        raise RuntimeError("Run the witness with assertions enabled")
    session, hosted = a3.fresh(), a3.fresh()
    target, compiler = a3.inventory(session), a3.inventory(session, compiler=True)
    seed = a3.inventory(session, compiler=True, compiler_generation=0)
    bound = session._bound()
    assert compiler.runtime is not hosted._chain._runtime
    assert target.runtime is not hosted.target_runtime
    assert compiler.admission is not hosted._chain._sets[1]
    description = describe(target.version.state, NODE, OWNER)
    version = target.version.state.values[NODE].version_id
    assert version.value == VERSION
    assert description.value[0] == ("add", a3.node(7), a3.node(8))
    source = compiler.version.state
    for name, params in (("compile_node", ("d",)), ("lower_op", ("e", "mode")),
                         ("upper", ("op",))):
        owner = EntityID(name)
        definition = _definition_of(source.values[owner])
        if (definition is None or definition.params != params
                or body_node(source, owner) != EntityID(f"{name}/0.0")):
            raise AdmissionRejected(f"unsupported native entry or frame bindings for {name}")
    compiler_records = {artifact.entity: artifact for _, artifact in compiler.records}
    supplies = {}

    def read(name):
        entity = EntityID(name)
        artifact = compiler_records[entity]
        supplies[name] = artifact.artifact_id
        return artifact.chunk

    def snapshot():
        inventories = target, compiler, seed
        return (a3.snapshot(inventories), dict(bound._productions), tuple(
            (item.admission.valid, dict(item.admission.chunks())) for item in inventories))

    def bindings():
        return binding_snapshot((target, compiler, seed))

    clean_ir = translate(read)
    mutant_ir = translate(read, swap=True)
    assert clean_ir != mutant_ir
    with TemporaryDirectory(prefix="shear-239-") as directory, no_host_lowering():
        root = Path(directory)
        intact, intact_id = build(root / "intact", clean_ir)
        mutant, mutant_id = build(root / "mutant", mutant_ir)
        assert intact_id != mutant_id
        oracle, proof = hosted.produce(NODE)
        oracle_artifact = hosted.admit(NODE, version, oracle, proof)
        del hosted._bound()._productions[proof]
        if execute is not None:
            execute(hosted, oracle_artifact, oracle)
        launches = []
        observed = []

        def run(function, identity, requested, generation):
            if requested != description or generation != 1 or bound.compiler_generation != 1:
                raise AdmissionRejected("unexpected descriptor or compiler generation at native entry")
            current = compiler.current_set()
            expected = compiler_records[LOWER]
            actual = None if current is None else current.get(LOWER, expected.version)
            if actual is not expected:
                raise StaleBinding(
                    f"pre-native-binding: {LOWER.value}, owner {expected.owner.value}, "
                    f"version {expected.version.value}: admitted artifact replaced; "
                    f"expected {expected.artifact_id}, "
                    f"observed {getattr(actual, 'artifact_id', 'missing')}; restore binding")
            target.verify("pre-native-target")
            compiler.verify("pre-native-binding")
            seed.verify("pre-native-seed")
            with ExitStack() as stack:
                a3.retain(stack, (target, compiler))
                launches.append(identity)
                invocation = subprocess_invocation(function, requested, compiler)
            observed.append(invocation)
            change = differences(oracle, invocation.chunk)
            if change:
                raise SemanticMismatch(change)
            return invocation.chunk

        def produce(function, identity):
            def compile_entry(requested, generation):
                return run(function, identity, requested, generation)

            with patch.object(bound._chain, "compile", compile_entry):
                return session.produce(NODE)

        def admit():
            previous = target.admission.get(NODE, version)
            chunk, proof = produce(intact, intact_id)
            invocation = observed[-1]
            assert chunk is invocation.chunk and chunk is not previous.chunk
            try:
                artifact = session.admit(NODE, version, chunk, proof)
            finally:
                del bound._productions[proof]
            assert artifact.chunk is chunk and artifact.artifact_id == oracle_artifact.artifact_id
            resolve = bound._resolver.for_version
            assert resolve(target.version, NODE, OWNER) is chunk
            children = tuple(row[1] for row in chunk if row[0] == "EVAL")
            assert invocation.events == (
                ("compile_node", None, 0), ("lower_op", "add", 1),
                ("op", "add", 0), ("upper", "add", 0),
                ("child", children[0].value, 1), ("child", children[1].value, 1),
            )
            for child in children:
                key = child, target.version.state.values[child].version_id
                child_artifact = session.admitted(target.version)[key]
                assert resolve(target.version, child, OWNER) is child_artifact.chunk
            if execute is not None:
                execute(session, artifact, invocation.chunk)
            return Admission(chunk, invocation.path, children, artifact.artifact_id)

        first = admit()
        # Ordinary admission replaced the target record with its native production.
        target = a3.inventory(session)
        before = snapshot()
        before_bindings = bindings()
        try:
            produce(mutant, mutant_id)
        except SemanticMismatch as error:
            mutant_differences = error.differences
        else:
            raise AssertionError("semantic mutant was accepted for production")
        assert snapshot() == before and bindings() == before_bindings

        expected = compiler_records[LOWER]
        replacement = compiler_records[EntityID("child/0.0")]
        replacement.verify()
        key = LOWER, expected.version
        completed = len(observed)
        with (patch.dict(compiler.admission._artifacts, {key: replacement}),
              patch.dict(compiler.admission._chunks, {key: replacement.chunk})):
            injected = snapshot(), bindings()
            attempts = len(launches)
            try:
                produce(intact, intact_id)
            except StaleBinding as error:
                diagnostic = str(error)
            else:
                raise AssertionError("stale lower_op binding was accepted")
            assert len(launches) == attempts and len(observed) == completed
            assert (snapshot(), bindings()) == injected
        assert snapshot() == before and bindings() == before_bindings
        assert diagnostic == (
            f"pre-native-binding: {LOWER.value}, owner {expected.owner.value}, "
            f"version {expected.version.value}: admitted artifact replaced; "
            f"expected {expected.artifact_id}, observed {replacement.artifact_id}; "
            "restore binding"
        )
        retry = admit()
        assert launches == [intact_id, mutant_id, intact_id]
        assert observed[0] == observed[-1]
        child_path = ("child/0.0", "child/0.1", "child/0.2", "child/0.3", "child/0.6")
        assert observed[0].bindings == tuple(
            binding_record(compiler_records[EntityID(node)]) for node in child_path * 2
        )
        manifest = bound._chain.manifest
        lowerings = tuple(event.entity for event in session._trace.snapshot()
                          if event.kind == HOST_LOWER)
        assert lowerings == tuple(node.entity for node in manifest.code_nodes)
        assert len(lowerings) == len(seed.records) == len(compiler.records)
        assert not bound._productions
        assert snapshot() == before
        if report:
            print("seed host lowerings", len(lowerings))
            print("seed artifacts", len(seed.records), "G1 artifacts", len(compiler.records))
            print("native suppliers", tuple(supplies.items()))
            print("hosted helper bindings", tuple(
                (node, identity) for node, _, _, identity, _ in observed[0].bindings))
            print("native executable SHA-256", intact_id, "mutant", mutant_id)
            print(diagnostic)
            print("mutant", mutant_differences)
            print("admitted after producer exit", first, "exact retry", retry == first)
    assert not root.exists()
    return Evidence(oracle, first, retry, mutant_differences)


if __name__ == "__main__":
    replay(report=True)
