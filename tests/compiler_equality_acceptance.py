"""Frozen GH-248 rebuild acceptance."""
import hashlib
import sys

from shear import EntityID
from tests.compiler_entry_acceptance import exact
from tests.compiler_rebuild_acceptance import ARTIFACT, EXPECTED, STATE


def equality(left, right):
    return (("EVAL", EntityID(left)), ("EVAL", EntityID(right)), ("EQ",), ("END",))


def main(*, report=False):
    from experiments.compiler_rebuild import replay

    result = replay(report=report, equality=True)
    expected = equality("child/0.2", "child/0.3")
    exact(result.descriptor, (
        STATE, "child/0.1",
        "713b9023a4718b1661a59353a4079d11234a007a58ed450fa09e04fea92559da",
        "child", "eq",
    ))
    exact(result.oracle, expected)
    for first, second in (result.admitted, result.restored):
        exact(first.chunk, EXPECTED)
        assert first.artifact_id == ARTIFACT
        exact(second.chunk, expected)
    for first, retry in zip(result.admitted, result.restored, strict=True):
        assert first.artifact_id == retry.artifact_id
        assert first is not retry and first.chunk is not retry.chunk
    exact(result.mutant, (
        ("$[0][1]", EntityID("child/0.2"), EntityID("child/0.3")),
        ("$[1][1]", EntityID("child/0.3"), EntityID("child/0.2")),
    ))
    stale = result.stale
    assert stale.startswith("pre-native-binding: lower_op/0.58, owner lower_op, version ")
    assert stale.endswith("restore artifact and chunk binding, then retry")
    version, expected_id, observed_id = result.stale_identity
    assert f"version {version}: expected {expected_id}, observed {observed_id};" in stale
    assert expected_id != observed_id
    exact(result.next_descriptor, (
        "child/0.2", "24d22a382b414cd71426e574b0d1883138cceccbb4c720c2445dcdc15b70fa13", "arg",
    ))
    exact(result.next_chunk, (("ARG", "mode"), ("END",)))
    assert result.refusal == "no admitted LLVM translation for arg"
    assert result.next_openings
    assert result.counts == (948, 50, 49)
    assert result.openings == (75, 65, 10)
    assert hashlib.sha256(repr(result.ordered).encode()).hexdigest() == (
        "2649cb89baad353bb1af36ae04dbdfdc5611e9b5aabcfb975a79022413a71d86"
    )
    assert result.reuse_descriptor[1] == "lower_op/0.62"
    exact(result.reuse_chunk, equality("lower_op/0.63", "lower_op/0.64"))
    print("GH-248 compiler equality acceptance passed")


if __name__ == "__main__":
    main(report="--report" in sys.argv[1:])
