"""GH-209: replay a dropped lookup and a refused candidate on hosted G1."""

import unittest
from unittest.mock import patch

from shear import Runtime
from shear.hosted_bootstrap import AdmissionRejected
from tests.live_support import (
    H, admitted_run, assert_no_orphans, assert_observed, host, image_state,
    no_host_lowering, observation, observed_chunks,
)
from tests.test_live_artifacts import fresh, without_instruction


def dropped_lookup(test):
    runtime, session = fresh()
    old = runtime.active
    index = dict(session.admitted(old))
    activate = runtime.activate
    offsets = []

    def switch(*args, **kwargs):
        result = activate(*args, **kwargs)
        offsets.append(len(records))
        return result

    with observed_chunks(session) as records, patch.object(runtime, "activate", switch):
        test.assertEqual(admitted_run(session, H("migrate"), 5, may_activate=True),
                         (2, 7, "old tail"))
    assert_observed(test, records)
    offset, = offsets
    # Replay the actual demand stream with a separate version-indexed table.
    # Dropping the old index must fail even if chunk objects still exist.
    test.assertTrue(old.retired)
    table = {old: index, runtime.active: session.admitted(runtime.active)}
    del table[old]
    for version, node, chunk, artifact in records[offset:]:
        key = node, version.state.values[node].version_id
        if version is old:
            test.assertIs(index[key], artifact)
            test.assertEqual(artifact.owner, H("migrate"))
            with test.assertRaises(KeyError):
                table[version][key]
            print("lost old migrate frame lookup", version.state.id.value,
                  node.value, artifact.artifact_id)
            return
        test.assertIs(table[version][key], artifact)
    test.fail("missing old frame lookup after activation")


def retry(test):
    runtime, session = fresh()
    oracle = Runtime(image_state())
    old = runtime.active
    before = observation(runtime)
    artifacts = dict(session.admitted(old))
    start = len(session.trace())
    with no_host_lowering(), without_instruction("LEN"), test.assertRaises(AdmissionRejected):
        session.run(H("guarded"), 5, may_activate=True)
    test.assertTrue(any(e.kind == "produce" and e.target_state_id not in (None, old.state.id)
                        for e in session.trace()[start:]))
    test.assertIs(runtime.active, old)
    test.assertEqual(runtime.versions, (old,))
    test.assertEqual(observation(runtime), before)
    test.assertEqual(session.admitted(old), artifacts)
    del artifacts
    assert_no_orphans(test, session)
    for entry, arg, expected in (("guarded", 5, ("ok", None)), ("handle", 1, 3)):
        activate = entry == "guarded"
        test.assertEqual(host(oracle, H(entry), arg, may_activate=activate), expected)
        test.assertEqual(admitted_run(session, H(entry), arg, may_activate=activate), expected)
        test.assertEqual(observation(runtime), observation(oracle))
    test.assertTrue(old.retired)
    assert_no_orphans(test, session)
    print("LEN admission refused without switch; restored LEN and matched clean host")


if __name__ == "__main__":
    retry(unittest.TestCase())
    dropped_lookup(unittest.TestCase())
