"""Authenticated metadata for an issued restricted-execution proof.

Proofs describe admitted code; they do not grant authority independently.
The issuing executor must validate live deployment, version, generation and
backing bindings before use. The VM must still open original admitted chunks.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Callable, Mapping
from weakref import ReferenceType, ref

from ..identity import EntityID, StateID, VersionID
from ..lang import LanguageError, _Definition, _definition_of
from ..relations import relation_of
from ..runtime import Version
from ..state import State
from ..values import Value
from .artifacts import Artifact, TARGET
from .errors import AdmissionRejected
from .restricted_policy import RestrictionPolicy


ArtifactKey = tuple[EntityID, VersionID]


@dataclass(frozen=True, eq=False)
class ExecutionProof:
    """One issuer-, deployment- and Version-scoped authorization record.

    The executor owns the deployment-to-proof association. A proof holds no
    reference to its deployment or executor, so a weak-key cache value cannot
    keep its own deployment key alive.
    """

    issuer: object
    verifier: ReferenceType[Callable]
    version: Version
    source_state_id: StateID
    compiler_generation: int
    producing_generation: object
    entry: EntityID
    policy: RestrictionPolicy
    permitted: frozenset[ArtifactKey]
    definitions: Mapping[EntityID, _Definition]
    artifacts: Mapping[ArtifactKey, Artifact]
    chunks: Mapping[ArtifactKey, tuple]
    root: EntityID
    root_artifact: Artifact
    root_version: VersionID
    root_artifact_id: str


def _authenticated_definitions(state: State) -> Mapping[EntityID, _Definition]:
    """Compare all decoded metadata to independently decoded source content.

    ``Value._definition`` and ``Value._relation`` are mutable Python memos.
    Reading a fresh Value made from canonical content prevents either memo
    from manufacturing proof authority, including for transitive callees.
    """
    definitions: dict[EntityID, _Definition] = {}

    for entity, value in state.values.items():
        try:
            independent = Value.create(value.entity, value.content)
            actual_relation = relation_of(value)
            source_relation = relation_of(independent)
            if actual_relation != source_relation:
                raise AdmissionRejected(
                    f"{entity.value}: decoded relation differs from source"
                )
            if source_relation is None or source_relation.kind != "definition":
                continue

            actual_definition = _definition_of(value)
            source_definition = _definition_of(independent)
            if actual_definition != source_definition or source_definition is None:
                raise AdmissionRejected(
                    f"{entity.value}: decoded definition differs from source"
                )
            definitions[entity] = replace(
                source_definition,
                links=MappingProxyType(dict(source_definition.links)),
                labels=MappingProxyType(dict(source_definition.labels)),
            )
        except (AttributeError, KeyError, LanguageError, TypeError, ValueError) as exc:
            raise AdmissionRejected(
                f"{entity.value}: invalid authenticated source metadata"
            ) from exc

    return MappingProxyType(definitions)


def issue_execution_proof(
    *,
    issuer: object,
    verifier: Callable,
    version: Version,
    compiler_generation: int,
    producing_generation: object,
    entry: EntityID,
    policy: RestrictionPolicy,
    permitted: frozenset[ArtifactKey],
    artifacts: Mapping[ArtifactKey, Artifact],
) -> ExecutionProof:
    """Build an immutable reference after genuine admission and preflight.

    The caller proves producer/admitter authority and obtains ``permitted``
    from full source-and-bytecode preflight. The caller must revalidate the
    live deployment before publishing this reference in its private cache.
    """
    if not isinstance(version, Version):
        raise AdmissionRejected("execution proof requires an evaluator Version")
    if not isinstance(entry, EntityID):
        raise AdmissionRejected("execution proof requires an entry EntityID")
    if not isinstance(policy, RestrictionPolicy):
        raise TypeError("execution proof requires a restriction policy")
    if type(compiler_generation) is not int or compiler_generation < 1:
        raise AdmissionRejected("invalid proof compiler generation")
    if not isinstance(permitted, frozenset):
        raise AdmissionRejected("execution proof requires preflight evidence")

    source = version.state
    definitions = _authenticated_definitions(source)
    definition = definitions.get(entry)
    if definition is None:
        raise AdmissionRejected("execution-proof entry is not authenticated")

    root = definition.body
    root_value = source.values.get(root)
    if root_value is None:
        raise AdmissionRejected("authenticated entry body is absent")
    root_key = (root, root_value.version_id)
    if root_key not in permitted:
        raise AdmissionRejected("entry body was not preflighted")

    authenticated: dict[ArtifactKey, Artifact] = {}
    original_chunks: dict[ArtifactKey, tuple] = {}
    for key, artifact in artifacts.items():
        node, version_id = key
        value = source.values.get(node)
        if (
            value is None
            or not isinstance(artifact, Artifact)
            or value.version_id != version_id
            or artifact.domain != TARGET
            or artifact.state_id != source.id
            or artifact.entity != node
            or artifact.version != version_id
            or artifact.produced_by != compiler_generation
            or artifact.generation is not None
        ):
            raise AdmissionRejected("proof artifact binding differs from admission")
        artifact.verify()
        authenticated[key] = artifact
        original_chunks[key] = artifact.chunk

    if not permitted <= authenticated.keys():
        raise AdmissionRejected("preflight references an unadmitted artifact")
    root_artifact = authenticated.get(root_key)
    if root_artifact is None or root_artifact.owner != entry:
        raise AdmissionRejected("entry root has no authenticated artifact")

    return ExecutionProof(
        issuer=issuer,
        # A verifier closure may capture a deployment. Never keep it alive.
        verifier=ref(verifier),
        version=version,
        source_state_id=StateID(source.id.value),
        compiler_generation=compiler_generation,
        producing_generation=producing_generation,
        entry=EntityID(entry.value),
        policy=policy,
        permitted=permitted,
        definitions=definitions,
        artifacts=MappingProxyType(authenticated),
        chunks=MappingProxyType(original_chunks),
        root=root,
        root_artifact=root_artifact,
        # Never read mutable live bindings to attribute a completed VM call.
        root_version=VersionID(root_artifact.version.value),
        root_artifact_id=root_artifact.artifact_id,
    )
