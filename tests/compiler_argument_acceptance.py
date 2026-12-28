"""Frozen GH-249 rebuild acceptance."""
import hashlib
import sys

from tests.compiler_entry_acceptance import exact
from tests.compiler_equality_acceptance import equality
from tests.compiler_rebuild_acceptance import ARTIFACT, EXPECTED, STATE

SUPPLIERS = "95241f90b7c90add459e75b825e32c90f42f059315a5cb4cb20600b93be78486"
EQ_ARTIFACT = "618c3fd32dd285995ebc678354438cd3b42f626882f0573164d064818289b814"
STALE = (
    "pre-native-binding: lower_op/0.36, owner lower_op, "
    "version 2ee50e8b49ac79e6196a3d44b0134b32877e092ccf54440e8dfcb988c65d3a36: "
    "expected f5b7dcc80b43e5e6dd166de657ce07bb4815b74f5c71b5e9caa2a51da894e63e, "
    "observed 20f421c8857b7bb3a970121714237fd5b4953be999dbda1277d31c1ad9f6b7b0; "
    "restore artifact and chunk binding, then retry"
)


def digest(records):
    return hashlib.sha256(repr(records).encode()).hexdigest()


def main(*, report=False):
    from experiments.compiler_rebuild import replay

    result = replay(report=report, argument=True)
    expected = (("ARG", "mode"), ("END",))
    exact(result.descriptor, (
        STATE, "child/0.2",
        "24d22a382b414cd71426e574b0d1883138cceccbb4c720c2445dcdc15b70fa13",
        "child", "arg",
    ))
    exact(result.oracle, expected)
    assert len(result.admitted) >= 3
    for first, second, third, *_ in (result.admitted, result.restored):
        exact(first.chunk, EXPECTED)
        assert first.artifact_id == ARTIFACT
        exact(second.chunk, equality("child/0.2", "child/0.3"))
        assert second.artifact_id == EQ_ARTIFACT
        exact(third.chunk, expected)
    for first, retry in zip(result.admitted, result.restored, strict=True):
        assert first.artifact_id == retry.artifact_id
        exact(first.chunk, retry.chunk)
        assert first is not retry and first.chunk is not retry.chunk
    exact(result.mutant, (("$[0][1]", "mode", "arg"),))
    assert result.stale == STALE
    assert result.counts == (948, 50, 49, 195)
    assert result.openings == (50, 50, 0)
    assert digest(result.ordered) == SUPPLIERS
    exact(result.reuse_descriptor, (
        STATE, "child/0.5",
        "18b07ae6e52ec8a1b8c09024f99081ca3f03551be72cfe76fbf2f31896a3571e",
        "child", "arg",
    ))
    exact(result.reuse_chunk, (("ARG", "x"), ("END",)))
    assert digest(result.reuse_openings) == SUPPLIERS
    assert result.next_ordinal == len(result.admitted)
    assert result.next_descriptor[0] == STATE
    assert result.next_descriptor[-1] == result.next_operands[0]
    assert result.refusal == f"no admitted LLVM translation for {result.next_operands[0]}"
    assert result.next_chunk and result.next_openings
    print("GH-249 compiler argument acceptance passed")


if __name__ == "__main__":
    main(report="--report" in sys.argv[1:])
