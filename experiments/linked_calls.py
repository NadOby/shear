"""Observe the admitted resolver and actual frame openings for two productions."""
from unittest import TestCase
from unittest.mock import patch

from shear import Runtime, bytecode, machine
from shear.examples.compiler_source import CHILD, COMPILE_NODE, LOWER_OP, SEQ_CODE, UPPER
from shear.hosted_bootstrap import AdmissionRejected, HostedSession, generations
from shear.relations import relation_of
from tests.live_support import H, image_state, no_host_lowering
from tests.test_hosted_pipeline import body_node


def calls():
    check = TestCase()
    state = image_state()
    owner = H("handle")
    seq = body_node(state, owner)
    add = relation_of(state.values[seq]).roles["items"][-1]
    session = HostedSession(Runtime(state))
    session.prepare()
    chain = session._chain
    admitted = chain._sets[1]
    compiler = chain._runtime.active
    source = compiler.state
    resolve = admitted.resolver()
    opening = machine._open
    print("G1", source.id, "target", state.id)

    def key(node):
        return node, source.values[node].version_id

    def observe(frame, args, where=None, operation="call"):
        check.assertIs(frame.hold.version, compiler)
        result = opening(frame, args, where, operation)
        if where:
            caller, site = where
            artifact = reads[site]
            check.assertEqual(artifact.owner, caller)
            check.assertIn(("CALL", frame.entity, len(args)), artifact.chunk)
            edges.append((caller, frame.entity))
        return result

    def traced(graph, node, owner):
        check.assertIs(graph, source)
        chunk = resolve(graph, node, owner)
        artifact = admitted.get(*key(node))
        artifact.verify()
        check.assertEqual((artifact.entity, artifact.version, artifact.owner,
                           artifact.state_id, artifact.generation),
                          (*key(node), owner, graph.id, 1))
        check.assertIs(chunk, artifact.chunk)
        reads[node] = artifact
        return chunk

    upper = body_node(source, UPPER)
    reads, edges = {}, []
    with (patch.object(machine, "_open", observe),
          patch.object(admitted, "_resolve", traced), no_host_lowering(),
          patch.dict(admitted._artifacts, {key(upper): admitted.get(*key(body_node(source, CHILD)))})):
        with check.assertRaisesRegex(AdmissionRejected, "no admitted artifact for " + upper.value):
            session.produce(add)
        check.assertNotIn(upper, reads)
        check.assertEqual(edges, [(COMPILE_NODE, LOWER_OP)])

    for kind, node in (("add", add), ("seq", seq)):
        version = state.values[node].version_id
        reads, edges, raw = {}, [], []

        def decode(value):
            raw.append(value)
            return original(value)

        original = generations.decode_chunk
        with (patch.object(machine, "_open", observe),
              patch.object(admitted, "_resolve", traced),
              patch.object(generations, "decode_chunk", decode), no_host_lowering()):
            chunk, proof = session.produce(node)
            target = session.admit(node, version, chunk, proof)
        expected = [(COMPILE_NODE, LOWER_OP), (LOWER_OP, UPPER)]
        if kind == "add":
            expected += [(LOWER_OP, CHILD)] * 2
        else:
            expected += [(LOWER_OP, SEQ_CODE), (SEQ_CODE, CHILD),
                         (SEQ_CODE, SEQ_CODE), (SEQ_CODE, CHILD)]
        check.assertEqual(edges, expected)
        check.assertEqual(len(reads), 52 if kind == "add" else 102)
        relation = relation_of(state.values[node])
        check.assertEqual(relation.kind, kind)
        check.assertEqual(chunk, bytecode.lower(relation))
        check.assertIsNot(chunk, raw[0])
        check.assertIs(target.chunk, chunk)
        check.assertEqual((target.owner, target.state_id, target.produced_by),
                          (owner, state.id, 1))
        refs = [i[1] for i in chunk if i[0] in ("EVAL", "GOTO")]
        roles = list(relation.roles.values())
        check.assertCountEqual(refs, roles if kind == "add" else roles[0])
        print(kind, len(edges), edges, len(reads), "compiler artifacts")
        for a in reads.values():
            print(a.owner.value, a.entity.value, a.version.value, a.artifact_id)
        print(owner, node, version, target.artifact_id, chunk)
        for ref in refs:
            child = session.admitted(session.target_runtime.active)[ref, state.values[ref].version_id]
            check.assertEqual(child.owner, owner)
            check.assertIsNot(ref, child.entity)
            print(ref, child.version, child.artifact_id,
                  "same ID object", ref is child.entity)
