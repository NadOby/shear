"""GH-268 checked result extent in ordinary retained LLVM staging."""
import argparse

from experiments import a3, compiler_rebuild
from experiments.compiler_call_llvm import SIX_OPERAND_SLOTS
from shear import EntityID

ORDINAL = 173
NODE = "lower_op/0.220"
VERSION = "411d755c5bc7b269c18b715640ff72832e222a0290241c0da092380af284b9ac"
CHUNK = (
    ("EVAL", EntityID("lower_op/0.221")),
    ("EVAL", EntityID("lower_op/0.228")),
    ("EVAL", EntityID("lower_op/0.231")),
    ("EVAL", EntityID("lower_op/0.238")),
    ("EVAL", EntityID("lower_op/0.241")),
    ("MKTUPLE", 5),
    ("END",),
)


def main(*, report=False):
    result = compiler_rebuild.replay_calls(
        report=report, operand_slots=SIX_OPERAND_SLOTS,
        checked_none=True, checked_structured=True, checked_empty_tuple=True,
        checked_result_transport=True,
    )
    assert len(result.admitted) == result.next_ordinal > ORDINAL
    artifact = result.admitted[ORDINAL]
    assert (artifact.entity.value, artifact.owner.value, artifact.version.value,
            artifact.generation, artifact.produced_by) == (
                NODE, "lower_op", VERSION, 2, 1,
            )
    node, kind, chunk, openings = result.native_observations[ORDINAL - 4]
    assert (node, kind, len(openings)) == (NODE, "tuple", 213)
    assert a3.exact(chunk, CHUNK) and chunk is artifact.chunk

    fault = result.result_extent_failure
    assert (fault.ordinal, fault.origin) == (ORDINAL, "receiver")
    assert fault.expected_bytes > 0 and fault.measured_bytes != fault.expected_bytes
    assert all(value in fault.diagnostic for value in (
        f"ordinal {ORDINAL}", NODE, VERSION, "transport",
        str(fault.measured_bytes), str(fault.expected_bytes), "retry",
    ))
    assert len(fault.prefix) == ORDINAL
    assert a3.exact(fault.openings, result.native_observations[:ORDINAL - 4])
    assert len(fault.events) == 2 * ORDINAL
    assert fault.events == result.staging_events[:2 * ORDINAL]
    for original, prior in zip(result.admitted[:ORDINAL], fault.prefix, strict=True):
        assert original.artifact_id == prior.artifact_id
        assert a3.exact(original.chunk, prior.chunk)

    fresh, = result.retries
    for original, retry in zip(result.admitted, fresh, strict=True):
        assert original.artifact_id == retry.artifact_id
        assert a3.exact(original.chunk, retry.chunk)
        assert original is not retry and original.chunk is not retry.chunk
    if result.next_ordinal < 948:
        assert result.refusal and f"ordinal {result.next_ordinal}" in result.refusal
    print("GH-268 checked result transport acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    main(report=parser.parse_args().report)
