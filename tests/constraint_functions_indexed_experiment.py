"""Warm-only diagnostic of indexed checks for one prepared deployment."""

from contextlib import contextmanager
from unittest.mock import patch

from shear.hosted_bootstrap import restricted
from shear.hosted_bootstrap.errors import AdmissionRejected
from tests.constraint_functions_snapshot_experiment import run, snapshots


@contextmanager
def indexed(deployment):
    original_check = restricted.RestrictedExecutor._check_deployment
    original_open = restricted._PinnedResolver.for_version
    indexed_executor = None
    indexed_artifacts = None
    indexed_bindings = None
    records = ()
    pinned_proof = None
    scope = None
    nodes = {}
    fallbacks = []

    def check(executor, candidate):
        nonlocal indexed_executor, indexed_artifacts, indexed_bindings
        nonlocal records, pinned_proof, scope, nodes
        if candidate is not deployment or (
            indexed_executor is not None and executor is not indexed_executor
        ):
            fallbacks.append("deployment")
            return original_check(executor, candidate)

        issued = executor._check_lifetime(deployment)
        if indexed_executor is None:
            original_check(executor, deployment)
            proofs = tuple(executor._proofs.get(deployment, {}).values())
            if len(proofs) != 1:
                raise RuntimeError("expected exactly one prepared execution proof")
            pinned_proof = proofs[0]
            scope = pinned_proof.permitted, pinned_proof.artifacts, pinned_proof.chunks
            nodes = {
                key[0]: (key, pinned_proof.artifacts[key], pinned_proof.chunks[key])
                for key in pinned_proof.permitted
            }
            if len(nodes) != len(pinned_proof.permitted):
                raise RuntimeError("expected one permitted version per entity")
            indexed_executor = executor
            indexed_artifacts = issued.artifacts
            indexed_bindings = issued.bindings
            records = tuple(
                (key, artifact, *indexed_bindings[key])
                for key, artifact in issued.artifacts.items()
            )
            return
        if issued.artifacts is not indexed_artifacts or issued.bindings is not indexed_bindings:
            fallbacks.append("deployment")
            return original_check(executor, deployment)

        current = deployment._artifact_set.artifacts()
        if len(current) != len(records):
            raise AdmissionRejected("restricted artifact set changed")
        for key, artifact, artifact_id, chunk in records:
            if (
                current.get(key) is not artifact
                or artifact.artifact_id != artifact_id
                or artifact.chunk is not chunk
            ):
                raise AdmissionRejected("restricted admitted artifact was replaced")
            artifact.verify()

    def open_node(resolver, version, entity, owner):
        if (
            pinned_proof is None
            or resolver._proof is not pinned_proof
            or resolver._deployment is not deployment
            or resolver._executor is not indexed_executor
            or pinned_proof.permitted is not scope[0]
            or pinned_proof.artifacts is not scope[1]
            or pinned_proof.chunks is not scope[2]
        ):
            fallbacks.append("opening")
            return original_open(resolver, version, entity, owner)

        proof, admission = resolver._live(version)
        if admission.bindings is not indexed_bindings:
            fallbacks.append("opening")
            return original_open(resolver, version, entity, owner)
        value = version.state.values.get(entity)
        if value is None:
            raise AdmissionRejected("restricted code node is absent")

        record = nodes.get(entity)
        if record is None or value.version_id != record[0][1] or record[0] not in proof.permitted:
            raise AdmissionRejected("restricted call graph was not preflighted")
        key, expected, expected_chunk = record
        if expected.owner != owner:
            raise AdmissionRejected("restricted artifact owner mismatch")

        actual = deployment._artifact_set.get(entity, value.version_id)
        if (
            actual is not expected
            or actual.chunk is not expected_chunk
            or actual.artifact_id != admission.bindings[key][0]
        ):
            raise AdmissionRejected("restricted artifact admission was replaced")

        actual.verify()
        if any(not restricted._permit_instruction(i[0], proof.policy) for i in actual.chunk):
            raise AdmissionRejected("restricted instruction is not permitted")
        chunk = resolver._resolver(version.state, entity, owner)
        if chunk is not expected_chunk:
            raise AdmissionRejected("resolver returned an unproved chunk")
        return chunk

    with (
        snapshots(deployment) as snapshot_records,
        patch.object(restricted.RestrictedExecutor, "_check_deployment", check),
        patch.object(restricted._PinnedResolver, "for_version", open_node),
    ):
        yield snapshot_records
        if fallbacks or not nodes:
            raise RuntimeError(f"unindexed execution: {len(fallbacks)} fallbacks")


if __name__ == "__main__":
    run(indexed)
