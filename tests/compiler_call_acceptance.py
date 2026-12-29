"""Frozen GH-257 ordinary G2 acceptance and independent hosted preflight."""
import argparse

from shear import EntityID
from tests.compiler_argument_acceptance import digest
from tests.compiler_entry_acceptance import exact


# Each digest covers the typed chunk and every ordered supplier record.
WITNESSES = (
    ('child/0.4', 'call', 108, '11bac643eb035f3d35112a86b9ccbbce9bfcbb5efbb34bd694fa8bd9b92d97ca'),
    ('child/0.5', 'arg', 50, '0ba5e25eb5c46eb9de1540fa5fdfb1e0425f300b1a3e86abd90a22f380eb9718'),
    ('child/0.6', 'arg', 50, '0ba5e25eb5c46eb9de1540fa5fdfb1e0425f300b1a3e86abd90a22f380eb9718'),
    ('compile_node/0.0', 'call', 134, '46fd83bb6f6e0a6c462eacd4af35bca307559354176617777511572d10a7ded5'),
    ('compile_node/0.1', 'item', 113, '0b3ce337064943705874680c5a0b38c39b6467a827ee144bbbf5be253cff1a7f'),
    ('compile_node/0.2', 'arg', 50, 'bac0e42d69bd356928cf005927e8e3979ecca190b1b277fbfda6e4c28bc567bb'),
    ('compile_node/0.3', 'lit', 46, 'e053797b7248d17dedb66818917023ba7327865c3982552e59adcb0e6ac225c2'),
    ('compile_node/0.4', 'lit', 46, '06237d5883464676f4329b500551a1d301d66689cea64cf447c5cbe9a9f6a24c'),
    ('evals/0.0', 'if', 87, 'a41fa98dcf1047e4fd8849622da51358e2866d1d349afb2b1d879b2028ddf920'),
    ('evals/0.1', 'lt', 69, '9a1df5a57d1476d5d5dd3a2531c3dfb9ef55f8c8cab48d8d20cfaeeaa9e271ba'),
    ('evals/0.10', 'concat', 121, 'c77df2f972273d81b69e8378304bed53aa5d315e9549c9230a9e4e45b17edbac'),
    ('evals/0.11', 'arg', 50, '8e6bf990b6a8f38a939270767eb37148cf1f43c0d8df6292f81d918514fd93d1'),
    ('evals/0.12', 'tuple', 109, '575fdbc533d47dfc63ac0ff7e8fd71247d60053f600e695e2df533830d2347a0'),
    ('evals/0.13', 'tuple', 135, '8e68d31adfb698b615b4d1b9fe8dd3e9e8acf256b1141b8973e8097b75f8e813'),
    ('evals/0.14', 'lit', 46, 'cccbd04caf5623459da8bad0a8422bedaf62336e034aaa8d8dc7fda8d0c11438'),
    ('evals/0.15', 'call', 134, '73bf2eb6553c36666de1dcd56235fdea10e01e0beba7793d4c3f582d2b06099a'),
    ('evals/0.16', 'item', 113, '42d12bffa9a00e67fa9fb5ba5084b87ba52ba741fd3b3e90d0e5c4d9bb28d76e'),
    ('evals/0.17', 'arg', 50, 'baceadaf4146421c5626e3eb8cae6342f29049a55aa962b311001e62ff97d2d7'),
    ('evals/0.18', 'arg', 50, 'aa1b9aa3d660badade7f4953188d1a3184797f3e2295d552c25949b6bdb58c06'),
    ('evals/0.19', 'arg', 50, 'f9083271dd3fd35aea09bb134ee6df3a4468bed5c8dcc15b2b74c45d4e81a770'),
    ('evals/0.2', 'arg', 50, 'aa1b9aa3d660badade7f4953188d1a3184797f3e2295d552c25949b6bdb58c06'),
    ('evals/0.20', 'arg', 50, 'f9083271dd3fd35aea09bb134ee6df3a4468bed5c8dcc15b2b74c45d4e81a770'),
    ('evals/0.21', 'arg', 50, '8e6bf990b6a8f38a939270767eb37148cf1f43c0d8df6292f81d918514fd93d1'),
    ('evals/0.3', 'len', 94, '186b0f35616dcff6ad7ae0dde0968d8180e6d6dbe7467ebdf7ae60ad0d7764b7'),
    ('evals/0.4', 'arg', 50, 'baceadaf4146421c5626e3eb8cae6342f29049a55aa962b311001e62ff97d2d7'),
    ('evals/0.5', 'call', 186, '3751c913eed11a58590c74b024cb4e59352d32687416cd76ac78ac6c625547c8'),
)


def check_witnesses(observations):
    for (entity, kind, chunk, openings), expected in zip(
        observations, WITNESSES, strict=True
    ):
        exact((entity, kind, len(openings), digest((chunk, openings))), expected)

    exact(observations[0][2], (
        ("EVAL", EntityID("child/0.5")), ("CALL", EntityID("lower"), 1), ("END",),
    ))
    exact(observations[3][2], (
        ("EVAL", EntityID("compile_node/0.1")), ("EVAL", EntityID("compile_node/0.4")),
        ("CALL", EntityID("lower_op"), 2), ("END",),
    ))


def hosted_preflight():
    from experiments import a3
    from experiments.compiler_rebuild import hosted_compile
    from shear.hosted_bootstrap.descriptors import describe

    session = a3.fresh()
    chain = session._chain
    compiler = a3.inventory(session, compiler=True)
    assert len(chain.manifest.code_nodes) == 948
    observations = []
    for node in chain.manifest.code_nodes[4:30]:
        descriptor = describe(chain.state, node.entity, node.owner)
        chunk, openings = hosted_compile(chain, compiler, descriptor)
        observations.append((node.entity.value, descriptor.kind, chunk, openings))
    assert len(descriptor.value[0]) == 6
    check_witnesses(observations)


def main(*, report=False):
    from experiments.compiler_rebuild import replay_calls

    result = replay_calls(report=report)
    assert len(result.admitted) == 29
    assert result.next_ordinal == 29
    assert len(result.next_operands) == 6
    assert "capacity" in result.refusal
    check_witnesses((*result.native_observations, result.next_hosted_observation))
    assert len(result.retries) == 3
    for retry in result.retries:
        for original, fresh in zip(result.admitted, retry, strict=True):
            assert original.artifact_id == fresh.artifact_id
            exact(original.chunk, fresh.chunk)
            assert original is not fresh and original.chunk is not fresh.chunk
    exact(result.wrong_target, (("$[1][1]", EntityID("lower"), EntityID("lower_op")),))
    exact(result.wrong_arity, (("$[1][2]", 1, 2),))
    assert "pre-native-binding" in result.stale and "retry" in result.stale
    print("GH-257 compiler call acceptance passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hosted", action="store_true")
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.hosted:
        hosted_preflight()
        print("GH-257 hosted preflight passed")
    else:
        main(report=args.report)
