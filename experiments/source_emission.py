"""Direct LLVM translation evidence for readable compiler source (GH-187)."""
from hashlib import sha256
from unittest.mock import patch

from shear.examples._support import program

from . import llvm_emitter, native


def emitter_input():
    """Capture the real builder's function records in input-state form."""
    with patch.object(llvm_emitter, "make_state", side_effect=program) as build:
        with patch.object(llvm_emitter, "prepare", side_effect=lambda state: state):
            state = llvm_emitter.prepare_emitter()
    build.assert_called_once()
    return state


def check_emission(states):
    """Compare admitted translation and rejection/recovery for loaded graphs."""
    target = native.prepare(native.graph(7))
    version = target.target_runtime.active
    results = {}
    baseline = None

    for name in ("original", *(name for name in states if name != "original")):
        emitter = native.prepare(states[name])
        run = emitter.run

        def reject_plan(function, *args):
            if function == native.PLAN:
                # Supply an unsupported edge to the actual hosted SHEAR function.
                instruction, *rest = args
                result = run(function, ("JUMP", *instruction[1:]), *rest)
                if result != ():
                    raise AssertionError(f"{name}: malformed edge returned {result!r}")
                return result
            return run(function, *args)

        source, manifest = llvm_emitter.translate(target, version, emitter)
        with patch.object(type(emitter), "run", side_effect=reject_plan):
            try:
                llvm_emitter.translate(target, version, emitter)
            except ValueError as exc:
                if str(exc) != "unsupported successor plan":
                    raise
                rejection = str(exc)
            else:
                raise AssertionError(f"{name}: malformed edge was accepted")
        if llvm_emitter.translate(target, version, emitter) != (source, manifest):
            raise AssertionError(f"{name}: translation changed after rejection")

        identity = manifest["emitter"]
        if identity != states[name].id.value:
            raise AssertionError(f"{name}: translation used a different emitter graph")
        admitted = {key: value for key, value in manifest.items() if key != "emitter"}
        if baseline is None:
            baseline = source, admitted
        if (source, admitted) != baseline:
            raise AssertionError(f"{name}: LLVM text or target admission changed")
        results[name] = dict(emitter=identity, target=manifest["state"],
                             llvm_sha256=sha256(source.encode()).hexdigest(),
                             admitted_nodes=len(manifest["nodes"]),
                             rejection=rejection, recovered=True)
    return results
