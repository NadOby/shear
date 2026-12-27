"""Compare the GH-190 build with the existing direct LLVM route."""
from hashlib import sha256
import json

from . import llvm
from .llvm_campaign import observe
from .llvm_inputs import cases, check_language


def compare(root, session, emitter, n, seed, manifest, binary):
    """Check provenance and both executables against the GH-189 cases."""
    reference = llvm.build(session, session.target_runtime.active, root, emitter)
    baseline = json.loads((root / "manifest.json").read_text())
    del baseline["commands"]
    candidate = json.loads(json.dumps(manifest))
    if candidate != baseline:
        fields = sorted(key for key in baseline.keys() | candidate.keys()
                        if key not in baseline or key not in candidate
                        or baseline[key] != candidate[key])
        raise AssertionError(f"LLVM manifest mismatch in {fields}")
    if sha256(binary.read_bytes()).hexdigest() != baseline["hashes"]["program"]:
        raise AssertionError("candidate executable differs from reference")

    count = 0
    for args, expected, value in cases(seed, n):
        check_language(session, value, expected)
        for path in (reference, binary):
            actual = observe(path, args)
            if actual != expected:
                raise AssertionError(f"{path} {args!r}: {actual!r} != {expected!r}")
        count += 1
    return count
