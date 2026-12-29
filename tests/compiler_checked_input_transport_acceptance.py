"""GH-269 checked input capacity in ordinary retained LLVM staging."""
import argparse

from experiments import a3, compiler_rebuild
from shear import EntityID

ORDINAL = 206
NODE = "lower_op/0.250"
VERSION = "cf29425a61ff261a029e9a044ef3b1894b8d6e547969469790e8c754576cc5ad"
CHUNK = (
    ("EVAL", EntityID("lower_op/0.251")),
    ("EVAL", EntityID("lower_op/0.258")),
    ("EVAL", EntityID("lower_op/0.261")),
    ("EVAL", EntityID("lower_op/0.268")),
    ("EVAL", EntityID("lower_op/0.271")),
    ("EVAL", EntityID("lower_op/0.278")),
    ("EVAL", EntityID("lower_op/0.281")),
    ("MKTUPLE", 7),
    ("END",),
)
SWAP = (
    ("$[5][1]", CHUNK[5][1], CHUNK[6][1]),
    ("$[6][1]", CHUNK[6][1], CHUNK[5][1]),
)


def compare(original, fresh):
    for first, second in zip(original, fresh, strict=True):
        assert first.artifact_id == second.artifact_id
        assert first is not second and first.chunk is not second.chunk
        assert a3.exact(first.chunk, second.chunk)


def main(*, report=False):
    clean, short, recovered_short, swapped, recovered_swap = (
        compiler_rebuild.replay_checked_input(report=report)
    )
    count = len(clean.admitted)
    assert ORDINAL < count == clean.next_ordinal <= 948
    assert clean.counts == (count, count, count, count, count)
    assert len(clean.events) == 2 * count
    if count < 948:
        assert clean.diagnostic and f"ordinal {count}" in clean.diagnostic
    else:
        assert not clean.diagnostic

    artifact = clean.admitted[ORDINAL]
    assert (artifact.entity.value, artifact.owner.value, artifact.version.value,
            artifact.generation, artifact.produced_by) == (NODE, "lower_op", VERSION, 2, 1)
    node, kind, chunk, openings = clean.observations[ORDINAL]
    assert (node, kind, len(openings)) == (NODE, "tuple", 265)
    assert a3.exact(chunk, CHUNK) and chunk is artifact.chunk

    assert short.counts == (206, 206, 206, 206, 206)
    assert all(value in short.diagnostic for value in (
        f"ordinal {ORDINAL}", NODE, VERSION, "operand capacity 6", "required 8", "retry",
    ))
    assert not short.differences
    assert swapped.counts == (207, 207, 207, 206, 206)
    assert a3.exact(swapped.differences, SWAP)
    assert NODE in swapped.diagnostic and VERSION in swapped.diagnostic
    assert a3.exact(swapped.rejected_openings, openings)

    for failure in (short, swapped):
        assert failure.next_ordinal == len(failure.admitted) == ORDINAL
        compare(clean.admitted[:ORDINAL], failure.admitted)
        assert a3.exact(failure.observations, clean.observations[:ORDINAL])
        assert len(failure.events) == 412 and failure.events == clean.events[:412]
    for fresh in (recovered_short, recovered_swap):
        compare(clean.admitted, fresh.admitted)
        assert fresh.counts == clean.counts
        assert a3.exact(fresh.observations, clean.observations)
        assert fresh.events == clean.events
        assert (fresh.next_ordinal, fresh.diagnostic) == (count, clean.diagnostic)
    compare(recovered_short.admitted, recovered_swap.admitted)
    print("GH-269 checked input transport acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="store_true")
    main(report=parser.parse_args().report)
