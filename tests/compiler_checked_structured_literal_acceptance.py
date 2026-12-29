"""GH-263 checked structured literal transport and ordinary G2 staging."""
import argparse

from experiments import compiler_rebuild
from experiments.compiler_call_llvm import SIX_OPERAND_SLOTS
from shear.canonical import CanonicalNode
from tests.compiler_entry_acceptance import exact


def main(*, report=False):
    result = compiler_rebuild.replay_calls(
        report=report, operand_slots=SIX_OPERAND_SLOTS,
        checked_none=True, checked_structured=True,
    )
    assert len(result.admitted) == result.next_ordinal >= 44
    assert result.admitted[43].owner.value == "lower_op"
    assert result.admitted[43].version.value == (
        "42b1cb286aa138722e9ebdd1138967b24a1d099c8242a3649aece0c3b0d8864b"
    )
    literal = CanonicalNode(("__type__", "tuple", ("END",)))
    node, kind, chunk, openings = result.native_observations[43 - 4]
    exact((node, kind, chunk, len(openings)),
          ("lower_op/0.103", "lit", (("LIT", literal), ("END",)), 46))
    assert chunk is result.admitted[43].chunk
    exact(result.wrong_literal, (("$[0][1][2][0]", "END", "ENX"),))
    fresh, = result.retries
    for original, retry in zip(result.admitted, fresh, strict=True):
        assert original.artifact_id == retry.artifact_id
        exact(original.chunk, retry.chunk)
        assert original is not retry and original.chunk is not retry.chunk
    assert fresh[43].chunk[0][1] is not chunk[0][1]
    assert f"ordinal {result.next_ordinal}" in result.refusal
    print("GH-263 checked structured literal compiler acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    main(report=parser.parse_args().report)
