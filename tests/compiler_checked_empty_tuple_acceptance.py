"""GH-266 checked canonical empty tuple in ordinary retained LLVM staging."""
import argparse

from experiments import a3, compiler_rebuild
from experiments.compiler_call_llvm import SIX_OPERAND_SLOTS
from shear.canonical import CanonicalNode


def main(*, report=False):
    result = compiler_rebuild.replay_calls(
        report=report, operand_slots=SIX_OPERAND_SLOTS,
        checked_none=True, checked_structured=True, checked_empty_tuple=True,
    )
    assert len(result.admitted) == result.next_ordinal >= 63
    artifact = result.admitted[62]
    assert artifact.entity.value == "lower_op/0.120"
    assert artifact.owner.value == "lower_op"
    assert artifact.version.value == (
        "7b4df5444dc65200d52305769f336448a469d8fba8dcfd2a74e853a8c5ae0d61"
    )
    node, kind, chunk, openings = result.native_observations[62 - 4]
    literal = CanonicalNode(("__type__", "tuple", ()))
    assert a3.exact((node, kind, chunk, len(openings)),
                    ("lower_op/0.120", "lit", (("LIT", literal), ("END",)), 46))
    assert chunk is artifact.chunk
    assert a3.exact(result.wrong_literal, (("$[0][1][2]", (), ("END",)),))
    fresh, = result.retries
    for original, retry in zip(result.admitted, fresh, strict=True):
        assert original.artifact_id == retry.artifact_id
        assert a3.exact(original.chunk, retry.chunk)
        assert original is not retry and original.chunk is not retry.chunk
    assert fresh[62].chunk[0][1] is not chunk[0][1]
    assert f"ordinal {result.next_ordinal}" in result.refusal
    print("GH-266 checked canonical empty tuple compiler acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    main(report=parser.parse_args().report)
