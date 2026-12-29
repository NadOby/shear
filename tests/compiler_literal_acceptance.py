"""Frozen GH-252 ordinary G2 staging acceptance."""
import sys

from shear import EntityID
from tests.compiler_argument_acceptance import EQ_ARTIFACT, digest
from tests.compiler_entry_acceptance import exact
from tests.compiler_equality_acceptance import equality
from tests.compiler_rebuild_acceptance import ARTIFACT, EXPECTED, STATE

SUPPLIERS = "6929a0d9a1a226d5c88cd5152109f188d9450d8cf555154462a5c038a68233a4"
CALL_SUPPLIERS = "ac0bb3e3e9578ddb0b60c65dff868b32121604878baa78d4f3b187db89bdeec1"
VERSION = "dc182bd7eefdd0237c4bcef432dd41ee460d4179beb6318da12c6dcf936afea9"


def main(*, report=False):
    from experiments.compiler_rebuild import replay

    result = replay(report=report, literal=True)
    literal = (("LIT", 0), ("END",))
    exact(result.descriptor, (STATE, "child/0.3", VERSION, "child", "lit"))
    exact(result.oracle, literal)
    exact(result.operands, ("lit", 0))
    assert len(result.admitted) == 4
    first, second, third, fourth = result.admitted
    assert (first.artifact_id, second.artifact_id) == (ARTIFACT, EQ_ARTIFACT)
    exact(first.chunk, EXPECTED)
    exact(second.chunk, equality("child/0.2", "child/0.3"))
    exact(third.chunk, (("ARG", "mode"), ("END",)))
    exact(fourth.chunk, literal)
    for retry in (result.mutant_retry, result.restored):
        for clean, fresh in zip(result.admitted, retry, strict=True):
            assert clean.artifact_id == fresh.artifact_id
            exact(clean.chunk, fresh.chunk)
            assert clean is not fresh and clean.chunk is not fresh.chunk
    exact(result.mutant, (("$[0][1]", 0, 1),))
    version, expected, observed = result.stale_identity
    assert expected != observed
    assert result.stale == (
        f"pre-native-binding: lower_op/0.23, owner lower_op, version {version}: "
        f"expected {expected}, observed {observed}; restore artifact and chunk binding, then retry"
    )
    assert result.openings == (46, 46, 0)
    assert digest(result.ordered) == SUPPLIERS
    exact(result.reuse_descriptor, result.descriptor)
    exact(result.reuse_chunk, (("LIT", 1), ("END",)))
    exact(result.reuse_openings, result.ordered)
    assert result.next_ordinal == 4
    exact(result.next_descriptor, (
        STATE, "child/0.4", "739ada5911ed45c62676d742ed93a6cea89907c06f9e9d5f491d24daf0e8e0a6",
        "child", "call",
    ))
    target, child = EntityID("lower"), EntityID("child/0.5")
    exact(result.next_operands, ("call", target, child))
    exact(result.next_chunk, (("EVAL", child), ("CALL", target, 1), ("END",)))
    assert len(result.next_openings) == 108
    assert digest(result.next_openings) == CALL_SUPPLIERS
    assert result.refusal == "no admitted LLVM translation for call"
    print("GH-252 compiler literal acceptance passed")


if __name__ == "__main__":
    main(report="--report" in sys.argv[1:])
