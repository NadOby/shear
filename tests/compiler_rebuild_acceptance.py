"""Frozen GH-244 rebuild acceptance."""
import sys

from shear import EntityID
from tests.compiler_entry_acceptance import exact

FIRST = "child/0.0"
STATE = "f8af019d219572f3c2115e4524bb03bc81435924c46e77e1b7146add93bc7b6c"
VERSION = "0aab9dc76c78f5de9fd8d8bc309ea0575c270f509d260ac998cf0431fb7c9160"
ARTIFACT = "8d51b60bb6264e0af2e74387585da9ec9c3896bb5f2d8d5be142d7f88f2ec2ff"
CONDITION, YES, NO = map(EntityID, ("child/0.1", "child/0.4", "child/0.6"))
EXPECTED = (("EVAL", CONDITION), ("BRANCH", YES, NO), ("END",))
STALE = (
    "pre-native-binding: lower_op/0.75, owner lower_op, "
    "version 5818a06b77c17c57892715e68b610bea6dbc8b60b2c411d05354ad079b6c3ea1: "
    "expected b4aa59cfc1ab521b799487e5249903318719d1a2d8ca4e7ef1543176dab1c183, "
    "observed 222403201d6dbaf959b3b3dffc391f9006d933d70c8eee18359a44ea683f7a7e; "
    "restore artifact and chunk binding, then retry"
)


def main(*, report=False):
    from experiments.compiler_rebuild import replay

    result = replay(report=report)
    exact(result.descriptor, (STATE, FIRST, VERSION, "child", "if"))
    exact(result.oracle, EXPECTED)
    for artifact in (result.first, result.retry):
        exact(artifact.chunk, EXPECTED)
        assert artifact.artifact_id == ARTIFACT
    assert result.first is not result.retry and result.first.chunk is not result.retry.chunk
    exact(result.mutant, (("$[1][1]", YES, NO), ("$[1][2]", NO, YES)))
    assert result.stale == STALE
    exact(result.next_descriptor, (
        "child/0.1", "713b9023a4718b1661a59353a4079d11234a007a58ed450fa09e04fea92559da", "eq",
    ))
    assert result.counts == (948, 50, 49)
    assert result.openings == (87, 72, 15)
    print("GH-244 compiler rebuild acceptance passed")


if __name__ == "__main__":
    main(report="--report" in sys.argv[1:])
