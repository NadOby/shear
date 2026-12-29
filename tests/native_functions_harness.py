"""GH-274 native harness, owned by the acceptance; the implementer never edits it.

It encodes values, builds and audits images, runs native calls in a child
process on a small guarded stack and measures every write itself. The
interface it drives is described in tests/native_functions_acceptance.py.
"""
import ctypes
import inspect
import mmap
import os
import pickle
import re
import signal
import struct
import subprocess
import sys
import traceback
from dataclasses import dataclass
from hashlib import sha256
from importlib import import_module, util
from pathlib import Path

from shear import EntityID, Runtime, machine
from shear.canonical import CanonicalNode, canonical_serialize, canonicalize
from shear.hosted_bootstrap import HostedSession
from shear.lang import _definition_of

ROOT = Path(__file__).resolve().parents[1]
LLVM = "23.1.7"
NONE, BOOL, INT, STR, ENTITY, TUPLE, OTHER = range(1, 8)
OK, LANGUAGE, UNSUPPORTED, UNTRANSLATED, CAPACITY, STALE = range(6)
IMPORTS = {"memcmp", "bcmp", "memcpy", "memmove", "memset"}
ERROR_BYTES, OUT_BYTES = 200, 224  # error record; then root cell; then size
STACK, GUARD, SPARE, PAGE = 16 << 10, 8 << 20, 64, mmap.PAGESIZE
FILLS = 0x55, 0xAA
FLAGS = (
    ("llvm-as", "image.ll", "-o", "image.bc"),
    ("opt", "-passes=verify", "-disable-output", "image.bc"),
    ("llc", "-O2", "-relocation-model=pic", "-filetype=obj",
     "--stack-usage-file=image.su", "image.bc", "-o", "image.o"),
    ("clang", "-shared", "-Wl,-z,now", "image.o", "-o", "image.so"),
)


class Inconclusive(Exception):
    """The pinned native tools are missing."""


class Refused(Exception):
    """The translator refused; ``function`` and ``node`` are hosted names."""

    def __init__(self, function, node, message):
        super().__init__(message)
        self.function, self.node = function, node


def tool(*command, cwd=None):
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(f"{' '.join(command)}\n{done.stderr[:2000]}")
    return done.stdout + done.stderr


def require_tools():
    for name in ("llvm-as", "opt", "llc", "clang", "llvm-nm", "llvm-dis", "llvm-link"):
        try:
            version = tool(name, "--version")
        except (OSError, AssertionError) as error:
            raise Inconclusive(f"cannot run {name}: {error}") from error
        if LLVM not in version:
            raise Inconclusive(f"{name} is not LLVM {LLVM}")


# -- admitted code and hosted results ------------------------------------------

def hidden(name):
    return "x" + sha256(name.encode()).hexdigest()[:16]


class Program:
    """Admitted chunks of ``names``, and the same chunks under opaque names."""

    def __init__(self, state, names):
        session = HostedSession(Runtime(state))
        session.prepare()
        self.runtime, self.functions = Runtime(state), {}
        artifacts = session.admitted(session.target_runtime.active).values()
        for owner in map(EntityID, names):
            definition = _definition_of(state.values[owner])
            chunks = {}
            for artifact in artifacts:
                if artifact.owner == owner:
                    artifact.verify()
                    chunks[artifact.entity] = artifact.chunk
            assert set(chunks) == state.owned_subtree(owner) - {owner}, owner
            self.functions[owner] = tuple(definition.params), definition.body, chunks
        self.names = {}
        self.opaque = dict(sorted(
            (self._hide(owner), (tuple(map(hidden, params)), self._hide(body), dict(sorted(
                (self._hide(node), tuple(map(self._instruction, chunk)))
                for node, chunk in chunks.items()))))
            for owner, (params, body, chunks) in self.functions.items()))

    def _hide(self, value):
        if isinstance(value, EntityID):
            result = EntityID(hidden(value.value))
            self.names[result] = value
            return result
        return tuple(map(self._hide, value)) if type(value) is tuple else value

    def _instruction(self, instruction):
        op, *data = instruction
        if op == "LIT":
            return instruction
        if op in ("ARG", "LETCHECK", "LETBIND"):
            data[0] = hidden(data[0])
        return op, *map(self._hide, data)

    def hosted(self, name, args):
        """The hosted outcome on the admitted chunks, and the nodes it opened."""
        opened = set()

        class Untranslated(Exception):
            pass

        def resolve(_state, node, owner):
            if owner not in self.functions:
                raise Untranslated
            opened.add(node)
            return self.functions[owner][2][node]

        try:
            value = machine.run(self.runtime, EntityID(name), *args, resolver=resolve)
        except Untranslated:
            return ("untranslated",), opened
        except Exception as error:
            if not hasattr(error, "error"):
                raise
            origin, kind, detail, (function, node) = error.error
            return ("error", exact((origin, kind, detail, function, node))), opened
        return (("ok", exact(value)) if supported(value) else ("unsupported",)), opened

    def digest(self):
        """SHA-256 the image must embed, over exactly what the translator saw."""
        return sha256(canonical_serialize(canonicalize(tuple(
            (function, params, body, tuple(sorted(chunks.items())))
            for function, (params, body, chunks) in sorted(self.opaque.items()))))).digest()


def exact(value):
    """An injective, type-exact key; canonical_serialize refuses lone surrogates."""
    return repr(canonicalize(value))


# -- the implementer's module, always in a fresh process -----------------------

def worker():
    """Run one request; the module sees opaque chunks and no case or seed."""
    module, action, output, *rest = sys.argv[1:]
    functions = pickle.load(sys.stdin.buffer)
    candidate = import_module(module)
    if action == "translate":
        assert [*inspect.signature(candidate.translate).parameters] == ["functions"], (
            "translate must take exactly one parameter named functions")
        try:
            image = candidate.translate(functions)
            result = "image", str(image.ir), dict(image.symbols)
        except candidate.Refused as error:
            result = "refused", error.function, error.node, str(error)
    else:
        assert [*inspect.signature(candidate.check).parameters] == ["library", "functions"]
        result = candidate.check(Path(rest[0]), functions)
    Path(output).write_bytes(pickle.dumps(result))


def request(module, action, program, directory, *rest):
    directory.mkdir(exist_ok=True)
    output = directory / "answer.pickle"
    done = subprocess.run(
        [sys.executable, "-B", "-c", "from tests.native_functions_harness import worker; worker()",
         module, action, str(output), *map(str, rest)],
        cwd=ROOT, input=pickle.dumps(program.opaque), capture_output=True, timeout=120)
    assert not done.returncode, f"{action} failed:\n{done.stderr.decode()[-3000:]}"
    return pickle.loads(output.read_bytes())


def require_module(module):
    if util.find_spec(module) is None:
        raise SystemExit(f"FAIL: missing module {module}: the GH-274 translator is not implemented")
    return sha256(Path(util.find_spec(module).origin).read_bytes()).hexdigest()


# -- images --------------------------------------------------------------------

FAULTS = """
#include <stdint.h>
typedef struct { uint64_t tag, payload; } cell;
extern uint32_t SIZE(const cell *, uint64_t *, void *);
extern uint32_t CALL(const cell *, void *, uint64_t, cell *, void *);
static uint64_t down(uint64_t n) { return n ? down(n - 1) + 1 : 0; }
uint32_t fault_size(const cell *args, uint64_t *bytes, void *error) {
    uint32_t status = SIZE(args, bytes, error);
    if (FAULT == 4 && !status) *bytes += 16;
    return status;
}
uint32_t fault_call(cell *args, void *storage, uint64_t capacity, cell *root, void *error) {
    cell changed[4] = {args[0], args[1], args[2], args[3]};
    uint64_t need = 0, *acc = (uint64_t *)args[2].payload, words = 1;
    if (FAULT == 2 && args[2].tag == 6) words += 2 * *acc;
    if (FAULT == 5) down(4);
    if (FAULT == 2) {
        uint64_t copy[words];
        if (args[2].tag == 6) {
            for (uint64_t i = 0; i < words; i++) copy[i] = acc[i];
            changed[2].payload = (uint64_t)copy;
        }
        return CALL(changed, storage, capacity, root, error);
    }
    uint32_t status = CALL(args, storage, capacity, root, error);
    if (FAULT == 1 && !status && !SIZE(args, &need, error) && capacity >= need + 16) {
        cell *extra = (cell *)((char *)storage + need);
        extra->tag = 1; extra->payload = 0;
    }
    if (FAULT == 3 && !status) args[1].payload++;
    return status;
}
"""


@dataclass(frozen=True)
class Built:
    library: Path
    hash: str
    symbols: dict
    frames: dict
    problems: tuple
    ir: str


def translate(module, program, directory):
    kind, *data = request(module, "translate", program, directory)
    if kind == "refused":
        function, node, message = data
        raise Refused(program.names[function], program.names[node], message)
    ir, symbols = data
    assert set(symbols) == set(program.opaque), "symbols must name every supplied function"
    return build(ir, {program.names[f]: tuple(s) for f, s in symbols.items()}, directory)


def build(ir, symbols, directory, fault=None):
    """Compile with pinned flags and audit; ``fault`` = (number, function) wraps it."""
    directory.mkdir(exist_ok=True)
    (directory / "image.ll").write_text(ir)
    for command in FLAGS:
        tool(*command, cwd=directory)
        if fault and command is FLAGS[0]:
            number, function = fault
            size, call = symbols[function]
            (directory / "fault.c").write_text(FAULTS)
            tool("clang", "-O0", "-fno-stack-protector", "-emit-llvm", "-c", f"-DFAULT={number}", f"-DSIZE={size}",
                 f"-DCALL={call}", "-fPIC", "fault.c", "-o", "fault.bc", cwd=directory)
            tool("llvm-link", "image.bc", "fault.bc", "-o", "image.bc", cwd=directory)
            symbols = symbols | {function: ("fault_size", "fault_call")}
    library, frames = directory / "image.so", {}
    problems = [f"import {name}" for line in
                tool("llvm-nm", "--undefined-only", "--format=just-symbols", "image.o",
                     cwd=directory).splitlines() if (name := line.strip()) not in IMPORTS]
    for line in (directory / "image.su").read_text().splitlines():
        where, size, kind = line.rsplit("\t", 2)
        frames[where.split(":", 1)[1]] = int(size)
        if kind != "static":
            problems.append(f"{kind} frame in {where}")
    listing = tool("llvm-dis", "image.bc", "-o", "-", cwd=directory)
    unquoted = re.sub(r'"[^"]*"', "Q", listing)
    problems += [f"mutable global: {line[:80]}" for line in unquoted.splitlines()
                 if re.match(r"@\S+ = .*\bglobal\b", line)]
    if re.search(r"\basm\b", unquoted):
        problems.append("inline assembly")
    defined = set(re.findall(r'^define [^@]*@"?([^"(]+)', listing, re.M))
    if defined != set(frames):
        problems.append(f"no frame report for {defined ^ set(frames)}")
    problems += cycles(tool("opt", "-passes=print-callgraph", "-disable-output", "image.bc",
                            cwd=directory))
    exported = {name for pair in symbols.values() for name in pair}
    problems += [f"missing symbol {name}" for name in exported - defined]
    return Built(library, sha256(library.read_bytes()).hexdigest(), symbols, frames,
                 tuple(problems), ir)


def cycles(text):
    graph, node = {}, None
    problems = []
    for line in text.splitlines():
        if line.startswith("Call graph node"):
            found = re.search(r"for function: '([^']*)'", line)
            node = found and found[1]
            graph[node] = set()
        elif node and (found := re.search(r"calls function '([^']*)'", line)):
            graph[node].add(found[1])
        elif node and re.search(r"CS<0x\w+> calls external node", line):
            problems.append(f"indirect call in {node}")
    while leaves := {n for n, out in graph.items() if not out & set(graph)}:
        graph = {n: out for n, out in graph.items() if n not in leaves}
    return problems + ([f"call cycle through {sorted(map(str, graph))}"] if graph else [])


# -- values in memory ----------------------------------------------------------

def supported(value):
    if value is None or type(value) in (bool, str, EntityID):
        return True
    if type(value) is int:
        return -2**63 <= value < 2**63
    if isinstance(value, CanonicalNode) and value[1] == "entity_id":
        return True
    items = machine._items(value)
    return items is not None and all(map(supported, items))


def encode(args):
    """Cells, objects and pointer positions. Shared tuples stay shared. The
    argument cells come last, against the protected page."""
    blob, pointers, seen = bytearray(), [], {}

    def obj(value):
        if id(value) in seen:
            return seen[id(value)]
        at = seen[id(value)] = len(blob)
        if type(value) is tuple:
            blob.extend(struct.pack("<Q", len(value)) + bytes(16 * len(value)))
            for index, item in enumerate(value):
                cell(at + 8 + 16 * index, item)
        else:
            text = value if type(value) is str else value.value
            data = text.encode("utf-8", "surrogatepass")
            blob.extend(struct.pack("<Q", len(data)) + data + bytes(-len(data) % 8))
        return at

    def cell(at, value):
        tag, payload = {type(None): NONE, bool: BOOL, int: INT, str: STR, EntityID: ENTITY,
                        tuple: TUPLE}[type(value)], 0
        if tag in (BOOL, INT):
            payload = value % 2**64
        elif tag != NONE:
            payload = obj(value)
            pointers.append(at + 8)
        blob[at:at + 16] = struct.pack("<QQ", tag, payload)

    for value in args:
        if type(value) in (str, EntityID, tuple) and supported(value):
            obj(value)
    first = len(blob)
    blob.extend(struct.pack("<QQ", OTHER, 0) * len(args))
    for index, value in enumerate(args):
        if supported(value):
            cell(first + 16 * index, value)
    return blob, pointers, first


LIBC = ctypes.CDLL(None, use_errno=True)
LIBC.mmap.restype = ctypes.c_void_p
LIBC.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, *[ctypes.c_int] * 3, ctypes.c_long]
LIBC.mprotect.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
READ, WRITE = mmap.PROT_READ, mmap.PROT_READ | mmap.PROT_WRITE


class Region:
    """``size`` usable bytes ending at a protected page, after a filled slack."""

    def __init__(self, size, guard=PAGE):
        self.length = -(-size // PAGE) * PAGE or PAGE
        base = LIBC.mmap(None, guard + self.length + PAGE, 0,
                         mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS, -1, 0)
        assert base not in (None, 2**64 - 1), "mmap failed"
        self.base, self.end = base + guard, base + guard + self.length
        self.start = self.end - size
        self.protect(WRITE)

    def protect(self, mode):
        assert not LIBC.mprotect(self.base, self.length, mode)

    def fill(self, byte):
        ctypes.memset(self.base, byte, self.length)

    def bytes(self):
        return ctypes.string_at(self.base, self.length)


# -- one case, inside the child ------------------------------------------------

TRAMPOLINE = """
#include <stdint.h>
#include <ucontext.h>
typedef uint32_t function(void *, void *, void *, void *, void *);
static ucontext_t home, work;
static function *target;
static void *values[5];
static uint32_t status;
static void enter(void) { status = target(values[0], values[1], values[2], values[3], values[4]); }
uint32_t on_stack(void *stack, uint64_t size, function *f, void *a, void *b, void *c, void *d, void *e) {
    getcontext(&work);
    work.uc_stack.ss_sp = stack; work.uc_stack.ss_size = size; work.uc_link = &home;
    target = f; values[0] = a; values[1] = b; values[2] = c; values[3] = d; values[4] = e;
    makecontext(&work, enter, 0);
    swapcontext(&home, &work);
    return status;
}
"""


class Native:
    def __init__(self, built, program, trampoline):
        self.library = ctypes.CDLL(str(built.library), mode=os.RTLD_NOW | os.RTLD_LOCAL)
        self.symbols, self.program = built.symbols, program
        self.enter = ctypes.CDLL(str(trampoline)).on_stack
        self.enter.argtypes = [ctypes.c_void_p, ctypes.c_uint64, *[ctypes.c_void_p] * 6]
        self.enter.restype = ctypes.c_uint32
        self.stack, self.out = Region(STACK, GUARD), Region(OUT_BYTES)
        self.image = []
        for line in Path("/proc/self/maps").read_text().splitlines():
            if line.endswith(str(built.library)):
                self.image.append(tuple(int(x, 16) for x in line.split()[0].split("-")))

    def call(self, symbol, *args):
        address = ctypes.cast(getattr(self.library, symbol), ctypes.c_void_p).value
        self.out.fill(FILLS[0])
        args = (*args, *[0] * (5 - len(args)))
        status = self.enter(self.stack.start, STACK, address, *args)
        return status, ctypes.string_at(self.out.start, OUT_BYTES)

    def decode(self, cell, regions):
        """Read a cell; every pointer must stay in an input, storage or image constant."""
        def read(at, count):
            assert at % 8 == 0 and any(a <= at and at + count <= b for a, b in regions), (
                f"result pointer {at:#x} outside inputs, storage and image")
            return ctypes.string_at(at, count)

        def value(tag, payload):
            if tag == NONE and payload == 0:
                return None
            if tag == BOOL and payload < 2:
                return bool(payload)
            if tag == INT:
                return payload - (payload >> 63 << 64)
            assert tag in (STR, ENTITY, TUPLE), f"invalid cell {tag:#x} {payload:#x}"
            count, = struct.unpack("<Q", read(payload, 8))
            if tag == TUPLE:
                return tuple(value(*c) for c in struct.iter_unpack("<QQ", read(payload + 8, 16 * count)))
            text = read(payload + 8, count).decode("utf-8", "surrogatepass")
            return text if tag == STR else EntityID(text)

        return value(*struct.unpack("<QQ", cell))

    def error(self, out, regions):
        cells = [out[i:i + 16] for i in range(0, 64, 16)]
        origin, kind, function, node = (self.decode(c, regions) for c in cells)
        count, = struct.unpack("<Q", out[64:72])
        assert count <= 4, "bad error detail count"
        detail = tuple(tuple(self.decode(out[a:a + 16], regions) for a in (at, at + 16))
                       for at in range(72, 72 + 32 * count, 32))
        names = self.program.names
        return exact((origin, kind, detail, names.get(function), names.get(node)))

    def check(self, name, args, expected, extent):
        blob, pointers, at = encode(args)
        inputs = Region(len(blob))
        for p in pointers:
            struct.pack_into("<Q", blob, p, struct.unpack_from("<Q", blob, p)[0] + inputs.start)
        blob = bytes(blob)
        ctypes.memmove(inputs.start, blob, len(blob))
        args, (size, call) = inputs.start + at, self.symbols[EntityID(name)]
        store = Region(extent + SPARE)
        regions = [(inputs.start, inputs.end), (store.start, store.end), *self.image]
        error, root, count = (self.out.start + n for n in (0, ERROR_BYTES, ERROR_BYTES + 16))
        blank = bytes([FILLS[0]]) * 16

        def unchanged():
            assert ctypes.string_at(inputs.start, len(blob)) == blob, "input changed"

        def refusal(status, out, wanted):
            assert status == wanted, f"status {status}, expected {wanted}"
            assert out[ERROR_BYTES:ERROR_BYTES + 16] == blank, "refusal wrote the root cell"
            if wanted == LANGUAGE:
                assert self.error(out, regions) == expected[1], "different language error"
            if wanted == UNTRANSLATED:
                function, node = (self.program.names.get(self.decode(out[i:i + 16], regions))
                                  for i in (32, 48))
                chunk = self.program.functions[function][2][node]
                assert any(i[0] == "CALL" and i[1] not in self.program.functions
                           for i in chunk), "wrong untranslated call site"

        def attempt(address, capacity, fill):
            """Run the call; return offsets of changed bytes relative to address."""
            store.fill(fill)
            status, out = self.call(call, args, address, capacity, root, error)
            unchanged()
            data = store.bytes()
            if data.count(fill) == len(data):
                return status, out, set()
            return status, out, {i + store.base - address for i, b in enumerate(data) if b != fill}

        status, out = self.call(size, args, count, error)
        unchanged()
        wanted = {"ok": OK, "error": LANGUAGE, "unsupported": UNSUPPORTED,
                  "untranslated": UNTRANSLATED}[expected[0]]
        if wanted in (LANGUAGE, UNSUPPORTED):
            refusal(status, out, wanted)
            for fill in FILLS:
                status, out, changed = attempt(store.end, 0, fill)
                refusal(status, out, wanted)
                assert not changed, "refusal wrote storage"
            return
        if wanted == UNTRANSLATED and status == UNTRANSLATED:
            refusal(status, out, wanted)
        else:
            assert status == OK, f"size status {status}"
            answer, = struct.unpack("<Q", out[ERROR_BYTES + 16:])
            assert answer == extent, f"size {answer}, predicted {extent}"
        exact_fit, spare = store.end - extent, store.start
        if wanted == UNTRANSLATED:
            for fill in FILLS:
                status, out, changed = attempt(exact_fit, extent, fill)
                refusal(status, out, wanted)
                assert all(0 <= i < extent for i in changed), "wrote outside extent"
            return
        if extent:
            status, out, changed = attempt(exact_fit, extent - 1, FILLS[0])
            refusal(status, out, CAPACITY)
            assert not changed, "capacity refusal wrote storage"
        union = set()
        for address, capacity, fill in ((exact_fit, extent, FILLS[0]),
                                        (spare, extent + SPARE, FILLS[1])):
            if address == spare:
                inputs.protect(READ)
            status, out, changed = attempt(address, capacity, fill)
            assert status == OK, f"status {status}, expected success"
            assert all(0 <= i < extent for i in changed), "wrote outside extent"
            union |= changed
            value = self.decode(out[ERROR_BYTES:ERROR_BYTES + 16], regions)
            assert exact(value) == expected[1], f"different result {value!r:.200}"
        assert len(union) == extent, f"measured {len(union)} bytes, predicted {extent}"


def forged_count(native, name, count):
    """Size of a tuple that claims ``count`` items must not wrap around."""
    blob, pointers, at = encode(((None,) * 64, 0, (), 1))
    region = Region(len(blob))
    for p in pointers:
        struct.pack_into("<Q", blob, p, struct.unpack_from("<Q", blob, p)[0] + region.start)
    struct.pack_into("<Q", blob, struct.unpack_from("<Q", blob, at + 8)[0] - region.start, count)
    ctypes.memmove(region.start, bytes(blob), len(blob))
    status, _ = native.call(native.symbols[EntityID(name)][0], region.start + at,
                            native.out.start + ERROR_BYTES + 16, native.out.start)
    assert status == UNSUPPORTED, f"size overflow gave status {status}"


def run(built, program, checks, seconds=30):
    """Run thunks ``check(native)`` in children; return one message or None each."""
    trampoline = built.library.with_name("trampoline.so")
    trampoline.with_suffix(".c").write_text(TRAMPOLINE)
    tool("clang", "-O1", "-shared", "-fPIC", "trampoline.c", "-o", "trampoline.so",
         cwd=built.library.parent)
    results = []
    while len(results) < len(checks):
        source, sink = os.pipe()
        child = os.fork()
        if not child:
            try:
                signal.signal(signal.SIGALRM, signal.SIG_DFL)
                native = Native(built, program, trampoline)
                with os.fdopen(sink, "wb") as stream:
                    for check in checks[len(results):]:
                        signal.alarm(seconds)
                        try:
                            check(native)
                            answer = None
                        except Exception as error:
                            answer = f"{type(error).__name__}: {error}"
                        pickle.dump(answer, stream)
                        stream.flush()
            except BaseException:
                traceback.print_exc()
            finally:
                os._exit(0)
        os.close(sink)
        with os.fdopen(source, "rb") as stream:
            while True:
                try:
                    results.append(pickle.load(stream))
                except (EOFError, pickle.UnpicklingError):
                    break
        code = os.waitstatus_to_exitcode(os.waitpid(child, 0)[1])
        if len(results) < len(checks):
            results.append(f"crash: child ended with {code}")
    return results
