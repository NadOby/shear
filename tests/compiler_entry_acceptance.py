"""Frozen GH-239 acceptance for the linked entry process replay."""
from shear import EntityID


EXPECTED = (
    ("EVAL", EntityID("gh66_target/0.7")),
    ("INT", "add"),
    ("EVAL", EntityID("gh66_target/0.8")),
    ("INT", "add"),
    ("ADD",),
    ("END",),
)
ARTIFACT = "dd68e91ad9d350851b4045d5441629ec3d3c31bb493bbcb976f57d4d35f1b935"
PATH = ("compile_node", "lower_op", "op", "upper", "child", "child")


def exact(actual, expected):
    assert type(actual) is type(expected), (actual, expected)
    if type(expected) is tuple:
        assert len(actual) == len(expected), (actual, expected)
        for left, right in zip(actual, expected, strict=True):
            exact(left, right)
    else:
        assert actual == expected, (actual, expected)


def main():
    if not __debug__:
        raise RuntimeError("Run acceptance with assertions enabled")
    from experiments.compiler_entry import replay

    result = replay()
    exact(result.oracle, EXPECTED)
    for attempt in (result.first, result.retry):
        exact(attempt.chunk, EXPECTED)
        exact(attempt.path, PATH)
        exact(attempt.children, (EXPECTED[0][1], EXPECTED[2][1]))
        assert attempt.artifact_id == ARTIFACT
    exact(result.mutant_differences, (
        ("$[0][1]", EXPECTED[0][1], EXPECTED[2][1]),
        ("$[2][1]", EXPECTED[2][1], EXPECTED[0][1]),
    ))
    print("GH-239 linked compiler entry acceptance passed")


if __name__ == "__main__":
    main()
