"""GH-260 six-slot transport and ordinary G2 staging acceptance."""
import argparse

from shear import EntityID
from tests.compiler_call_acceptance import check_witnesses
from tests.compiler_entry_acceptance import exact


def main(*, report=False):
    from experiments.compiler_call_llvm import SIX_OPERAND_SLOTS
    from experiments.compiler_rebuild import replay_calls

    result = replay_calls(report=report, operand_slots=SIX_OPERAND_SLOTS)
    assert len(result.admitted) == result.next_ordinal == 39
    check_witnesses(result.native_observations[:26])
    node, kind, chunk, openings = result.native_observations[25]
    exact((node, kind, chunk, len(openings)), ("evals/0.5", "call", (
        ("EVAL", EntityID("evals/0.6")),
        ("EVAL", EntityID("evals/0.7")),
        ("EVAL", EntityID("evals/0.10")),
        ("EVAL", EntityID("evals/0.20")),
        ("CALL", EntityID("evals"), 4),
        ("END",),
    ), 186))
    exact(result.wrong_arity, (("$[4][2]", 4, 5),))
    assert len(result.retries) == 1
    for original, fresh in zip(result.admitted, result.retries[0], strict=True):
        assert original.artifact_id == fresh.artifact_id
        exact(original.chunk, fresh.chunk)
        assert original is not fresh and original.chunk is not fresh.chunk
    exact(result.next_operands, ("lit", None))
    node, kind, chunk, openings = result.next_hosted_observation
    exact((node, kind, chunk, len(openings)),
          ("lower_op/0.10", "lit", (("LIT", None), ("END",)), 46))
    assert "ordinal 39" in result.refusal and "unsupported type NoneType" in result.refusal
    print("GH-260 six-slot compiler acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    main(report=parser.parse_args().report)
