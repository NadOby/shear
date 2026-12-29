"""GH-261 checked literal transport and ordinary G2 staging acceptance."""
import argparse

from tests.compiler_call_acceptance import check_witnesses
from tests.compiler_entry_acceptance import exact


def main(*, report=False):
    from experiments import compiler_entry as entry
    from experiments.compiler_call_llvm import SIX_OPERAND_SLOTS
    from experiments.compiler_rebuild import replay_calls

    corrupt = bytes((1, 2)) + b"S" + b"LIT".ljust(80, b"\0") + b"N" + b"N".ljust(79, b"\0") + b"x"
    try:
        entry.decode(corrupt)
    except entry.a3.TransportError as error:
        assert "None payload" in str(error)
    else:
        raise AssertionError("noncanonical None payload decoded")

    result = replay_calls(report=report, operand_slots=SIX_OPERAND_SLOTS, checked_none=True)
    assert len(result.admitted) == result.next_ordinal >= 40
    check_witnesses(result.native_observations[:26])
    node, kind, chunk, openings = result.native_observations[39 - 4]
    exact((node, kind, chunk, len(openings)),
          ("lower_op/0.10", "lit", (("LIT", None), ("END",)), 46))
    exact(result.wrong_literal, (("$[0][1]", None, 0),))
    fresh, = result.retries
    for original, retry in zip(result.admitted, fresh, strict=True):
        assert original.artifact_id == retry.artifact_id
        exact(original.chunk, retry.chunk)
        assert original is not retry and original.chunk is not retry.chunk
    assert f"ordinal {result.next_ordinal}" in result.refusal
    print("GH-261 checked literal compiler acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    main(report=parser.parse_args().report)
