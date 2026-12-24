"""Authenticated restricted invocation of ordinary hosted SHEAR functions.

Deployments are host metadata, separate from canonical External identity. The
SHEAR compiler and existing machine provide every executable instruction;
this module only verifies authority, checks restrictions and connects named
External evaluators to the generic runner.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import RLock
from types import MappingProxyType
from typing import Any, Iterator, Mapping
from weakref import WeakKeyDictionary

from .. import machine
from ..canonical import canonicalize
from ..constraints import ConstraintResult, EvaluationContext, Evaluator
from ..identity import EntityID, StateID, VersionID
from ..lang import _Definition, _definition_of
from ..relations import relation_of
from ..runtime import Runtime, Version
from ..state import State
from .artifacts import Artifact, ArtifactSet, TARGET
from .errors import AdmissionRejected
from .execution_proof import ExecutionProof, issue_execution_proof
from .session import HostedSession
from .target import HostedTarget
from .trace import (
    ADMIT, ADMITTED_HOST, EXECUTE, HOST_ADMISSION, PRODUCE,
    SHEAR_COMPILER, Trace, TraceEvent,
)
from .restricted_policy import (
    RestrictionPolicy, _permit_instruction, preflight,
)
from .validation import validate_chunk


RESTRICTED_FAILURE = "restricted-failure"


@dataclass(frozen=True, eq=False)
class RestrictedDeployment:
    """One separately compiled source with authenticated admitted artifacts."""

    source_state_id: StateID
    compiler_generation: int
    artifacts: Mapping[tuple[EntityID, VersionID], Artifact]
    _session: HostedSession = field(repr=False)
    _target: HostedTarget = field(repr=False)
    _artifact_set: ArtifactSet = field(repr=False)
    _owner: object = field(repr=False)


def _identifier_payload(identifier: EntityID | StateID | VersionID) -> str:
    payload = getattr(identifier, "value", None)
    if type(payload) is not str:
        raise AdmissionRejected("restricted artifact identifier is malformed")
    return payload


def _check_artifact_key(key: tuple[EntityID, VersionID]) -> None:
    _identifier_payload(key[0])
    _identifier_payload(key[1])


def _capture_identifiers(
    value: object,
    identifiers: list[tuple[EntityID | StateID | VersionID, type, str]],
) -> bool:
    kind = type(value)
    if kind is tuple:
        return all(_capture_identifiers(item, identifiers) for item in value)
    if kind is EntityID or kind is StateID or kind is VersionID:
        identifiers.append((value, kind, _identifier_payload(value)))
        return True
    return value is None or kind is str or kind is int or kind is bool or kind is bytes


@dataclass(frozen=True, slots=True)
class _ArtifactSnapshot:
    artifact: Artifact
    fields: tuple[object, ...]
    identifiers: tuple[tuple[EntityID | StateID | VersionID, type, str], ...]

    @classmethod
    def capture(cls, artifact: Artifact) -> _ArtifactSnapshot | None:
        if type(artifact) is not Artifact:
            return None
        fields = (
            artifact.domain, artifact.state_id, artifact.entity,
            artifact.version, artifact.owner, artifact.chunk,
            artifact.generation, artifact.produced_by, artifact.artifact_id,
            artifact.reused_from,
        )
        identifiers = []
        if not _capture_identifiers(fields, identifiers):
            return None
        snapshot = cls(artifact, fields, tuple(identifiers))
        # Verify the authentic bytes before publishing the identity evidence.
        artifact.verify()
        snapshot.verify(artifact)
        return snapshot

    def verify(self, artifact: Artifact) -> None:
        fields = self.fields
        try:
            if (
                artifact is not self.artifact or type(artifact) is not Artifact
                or artifact.domain is not fields[0]
                or artifact.state_id is not fields[1]
                or artifact.entity is not fields[2]
                or artifact.version is not fields[3]
                or artifact.owner is not fields[4]
                or artifact.chunk is not fields[5]
                or artifact.generation is not fields[6]
                or artifact.produced_by is not fields[7]
                or artifact.artifact_id is not fields[8]
                or artifact.reused_from is not fields[9]
            ):
                raise AdmissionRejected("restricted artifact field changed")
            for identifier, kind, payload in self.identifiers:
                if type(identifier) is not kind or identifier.value is not payload:
                    raise AdmissionRejected("restricted artifact identifier changed")
        except AttributeError as exc:
            raise AdmissionRejected("restricted artifact field missing") from exc


@dataclass(frozen=True)
class _Admission:
    """Independent bindings retained from genuine production and admission."""

    session: HostedSession
    target: HostedTarget
    store: ArtifactSet
    artifacts: Mapping[tuple[EntityID, VersionID], Artifact]
    version: Version
    runtime: Runtime
    generation: ArtifactSet
    compiler_generation: int
    bindings: Mapping[tuple[EntityID, VersionID], tuple[str, tuple]]
    snapshots: Mapping[int, _ArtifactSnapshot] | None

    def verify_live(self, artifact: Artifact) -> None:
        snapshot = None if self.snapshots is None else self.snapshots.get(id(artifact))
        if snapshot is None:
            try:
                artifact.verify()
            except (TypeError, AttributeError) as exc:
                if self.snapshots is None:
                    raise
                raise AdmissionRejected("restricted artifact is malformed") from exc
        else:
            snapshot.verify(artifact)

    def check_bindings(self, *, publishing: bool = False) -> None:
        current = self.store.artifacts()
        chunks = self.store.chunks() if publishing else None
        if len(current) != len(self.artifacts) or (
            chunks is not None and len(chunks) != len(self.artifacts)
        ):
            raise AdmissionRejected("restricted artifact set changed")

        for key, artifact in self.artifacts.items():
            if self.snapshots is not None:
                _check_artifact_key(key)
            binding = self.bindings.get(key)
            if (
                binding is None
                or current.get(key) is not artifact
                or getattr(artifact, "artifact_id", None) != binding[0]
                or (publishing and artifact.artifact_id is not binding[0])
                or getattr(artifact, "chunk", None) is not binding[1]
                or (chunks is not None and chunks.get(key) is not binding[1])
            ):
                raise AdmissionRejected("restricted admitted artifact was replaced")
            self.verify_live(artifact)


@dataclass
class _Invocation:
    """One registry call, scoped across the public runner, including errors."""

    deployment: RestrictedDeployment
    entry: EntityID
    proof: ExecutionProof | None = None


_INVOCATION: ContextVar[_Invocation | None] = ContextVar(
    "restricted_registry_invocation", default=None,
)


@contextmanager
def _failure_trace(primary: BaseException) -> Iterator[None]:
    """Failure reporting cannot replace the original host exception."""
    try:
        yield
    except BaseException as secondary:
        primary.add_note(f"Restricted trace failed: {type(secondary).__name__}")


class _PinnedResolver:
    """Resolve original admitted chunks under the current restriction policy."""

    def __init__(
        self,
        deployment: RestrictedDeployment,
        permitted: frozenset[tuple[EntityID, VersionID]],
        policy: RestrictionPolicy,
        *,
        executor: RestrictedExecutor | None = None,
        proof: ExecutionProof | None = None,
    ) -> None:
        self._executor = executor
        self._proof = proof
        self._deployment = deployment
        if proof is not None and (
            proof.permitted != permitted or proof.policy != policy
        ):
            raise AdmissionRejected("resolver differs from proof scope")
        self._resolver = deployment._artifact_set.resolver()

    def __call__(self, state: State, entity: EntityID, owner: EntityID) -> tuple:
        raise AdmissionRejected("restricted execution requires a pinned version")

    def _live(self, version: object) -> tuple[ExecutionProof, _Admission]:
        proof = self._proof
        executor = self._executor
        if proof is None or executor is None or version is not proof.version:
            raise AdmissionRejected("restricted opening lacks a pinned proof")
        admission = executor._check_lifetime(self._deployment)
        if (
            proof.issuer is not executor._identity
            or version is not self._deployment._target.runtime.active
            or self._deployment._session._chain._sets.get(
                proof.compiler_generation
            ) is not proof.producing_generation
        ):
            raise AdmissionRejected("restricted opening lost proof authority")
        return proof, admission

    def for_definition(self, version: Version, entity: EntityID) -> _Definition:
        proof, admission = self._live(version)
        if admission.snapshots is not None:
            _identifier_payload(entity)
        definition = proof.definitions.get(entity)
        if definition is None:
            raise AdmissionRejected("function has no authenticated definition")
        root = definition.body
        if admission.snapshots is not None:
            _identifier_payload(root)
        key = (root, version.state.values[root].version_id)
        if admission.snapshots is not None:
            _check_artifact_key(key)
        if key not in proof.permitted or proof.artifacts[key].owner != entity:
            raise AdmissionRejected("function outside restricted call graph")
        return definition

    def for_version(
        self, version: Version, entity: EntityID, owner: EntityID,
    ) -> tuple:
        proof, admission = self._live(version)
        deployment = self._deployment
        if admission.snapshots is not None:
            _identifier_payload(entity)
            _identifier_payload(owner)
        value = version.state.values.get(entity)
        if value is None:
            raise AdmissionRejected("restricted code node is absent")

        key = (entity, value.version_id)
        if admission.snapshots is not None:
            _check_artifact_key(key)
        if key not in proof.permitted:
            raise AdmissionRejected("restricted call graph was not preflighted")

        expected = proof.artifacts.get(key)
        if expected is None or getattr(expected, "owner", None) != owner:
            raise AdmissionRejected("restricted artifact owner mismatch")

        actual = deployment._artifact_set.get(*key)
        binding = admission.bindings.get(key)
        if (
            binding is None
            or actual is not expected
            or getattr(actual, "chunk", None) is not proof.chunks[key]
            or getattr(actual, "artifact_id", None) != binding[0]
        ):
            raise AdmissionRejected("restricted artifact admission was replaced")

        # Admission and preflight validated structure against source. Verify
        # the same admitted bytes without reopening mutable decoded memos.
        admission.verify_live(actual)
        if any(
            not _permit_instruction(i[0], proof.policy)
            for i in actual.chunk
        ):
            raise AdmissionRejected("restricted instruction is not permitted")

        chunk = self._resolver(version.state, entity, owner)
        if chunk is not proof.chunks[key]:
            raise AdmissionRejected("resolver returned an unproved chunk")
        return chunk


class RestrictedExecutor:
    """Prepare, authenticate and execute restricted hosted functions."""

    def __init__(self, *, exact_artifact_snapshots: bool = False) -> None:
        self._exact_artifact_snapshots = exact_artifact_snapshots
        self._identity = object()
        self._trace = Trace()
        self._proof_lock = RLock()

        # The issuance record is authoritative. Its stored value must not
        # refer back to the deployment key.
        self._issued: WeakKeyDictionary[
            RestrictedDeployment, _Admission,
        ] = WeakKeyDictionary()

        # Proofs are private to this executor and exact deployment.
        # Neither the proof nor its bucket contains the deployment object.
        # The complete graph is preflighted once per authorization.
        # All backing bindings are checked on every invocation.
        self._proofs: WeakKeyDictionary[
            RestrictedDeployment,
            dict[tuple[Version, EntityID, RestrictionPolicy], ExecutionProof],
        ] = WeakKeyDictionary()

    @staticmethod
    def _validate_source(state: State) -> None:
        """Do not let graph normalization hide malformed link roles."""
        for entity, value in state.values.items():
            relation = relation_of(value)
            if relation is None:
                continue
            if relation.kind == "links":
                if not isinstance(relation.roles.get("function"), EntityID):
                    raise AdmissionRejected("malformed function role in links")
            if relation.kind == "definition":
                try:
                    definition = _definition_of(value)
                except (TypeError, ValueError, KeyError) as exc:
                    raise AdmissionRejected(
                        f"{entity.value}: malformed function definition"
                    ) from exc
                if (
                    definition is None
                    or not isinstance(definition.body, EntityID)
                ):
                    raise AdmissionRejected("malformed definition body")
                if any(
                    not isinstance(target, EntityID)
                    for target in definition.links.values()
                ):
                    raise AdmissionRejected("malformed definition link role")

    @staticmethod
    def _authenticate(
        session: HostedSession,
        state: State,
        target: HostedTarget,
        generation: int,
        *,
        bindings: dict[tuple[EntityID, VersionID], tuple[str, tuple]] | None = None,
    ) -> Mapping[tuple[EntityID, VersionID], Artifact]:
        """Require matching genuine compiler-production and host admission."""
        produced = set()
        admitted = set()

        for event in session.trace():
            if event.target_state_id != state.id:
                continue
            if event.compiler_generation != generation:
                continue

            identity = (event.entity, event.version, event.artifact_id)
            if event.kind == PRODUCE and event.route == SHEAR_COMPILER:
                if bindings is not None:
                    _identifier_payload(event.entity)
                    _identifier_payload(event.version)
                produced.add(identity)
            if event.kind == ADMIT and event.route == HOST_ADMISSION:
                if bindings is not None:
                    _identifier_payload(event.entity)
                    _identifier_payload(event.version)
                admitted.add(identity)

        artifacts = {}
        for key, artifact in target.admitted(target.runtime.active).items():
            node, version = key
            if bindings is not None:
                _check_artifact_key(key)
            if (
                artifact.domain != TARGET
                or artifact.state_id != state.id
                or artifact.entity != node
                or artifact.version != version
                or artifact.generation is not None
                or artifact.produced_by != generation
            ):
                raise AdmissionRejected(
                    "restricted artifact has wrong provenance"
                )
            if state.values[node].version_id != version:
                raise AdmissionRejected(
                    "restricted artifact node version changed"
                )

            artifact_id, chunk = artifact.artifact_id, artifact.chunk
            if bindings is not None and type(artifact_id) is not str:
                raise AdmissionRejected("restricted artifact ID is malformed")
            identity = (node, version, artifact_id)
            if identity not in produced or identity not in admitted:
                raise AdmissionRejected(
                    "artifact lacks producer/admission evidence"
                )

            artifact.verify()
            validate_chunk(state, node, artifact.owner, chunk)
            if state.owner_of(node) != artifact.owner:
                raise AdmissionRejected("restricted artifact owner differs")
            if artifact.reused_from is not None:
                raise AdmissionRejected(
                    "deployment cannot invent a reuse parent"
                )

            if bindings is not None:
                _check_artifact_key(key)
                if artifact.artifact_id is not artifact_id or artifact.chunk is not chunk:
                    raise AdmissionRejected("restricted artifact changed during authentication")
                bindings[key] = artifact_id, chunk
            artifacts[key] = artifact

        return MappingProxyType(artifacts)

    def deploy(
        self, source: State, *, compiler_generation: int = 1,
    ) -> RestrictedDeployment:
        """Produce admitted evaluator code before constructing target state."""
        if not isinstance(source, State):
            raise TypeError("restricted deployment needs loaded State")
        if (
            type(compiler_generation) is not int
            or compiler_generation < 1
        ):
            raise ValueError("compiler generation must be positive")

        self._validate_source(source)
        runtime = Runtime(source)
        session = HostedSession(runtime)
        session.rebuild_through(compiler_generation)
        target = HostedTarget(
            runtime, session._chain, session._trace, compiler_generation,
        )

        try:
            target.prepare()
            bindings = {}
            snapshots = None
            if self._exact_artifact_snapshots:
                authenticated = self._authenticate(
                    session, source, target, compiler_generation, bindings=bindings,
                )
                captured = {}
                for key, artifact in authenticated.items():
                    _check_artifact_key(key)
                    binding = bindings.get(key)
                    if binding is None:
                        raise AdmissionRejected("restricted binding missing before capture")
                    artifact_id, chunk = binding
                    if artifact.artifact_id is not artifact_id or artifact.chunk is not chunk:
                        raise AdmissionRejected("restricted artifact changed before capture")
                    snapshot = _ArtifactSnapshot.capture(artifact)
                    if snapshot is not None:
                        captured[id(artifact)] = snapshot
                snapshots = MappingProxyType(captured)
            else:
                authenticated = self._authenticate(
                    session, source, target, compiler_generation,
                )
                bindings = {
                    key: (artifact.artifact_id, artifact.chunk)
                    for key, artifact in authenticated.items()
                }
            version = target.runtime.active
            deployment = RestrictedDeployment(
                source.id, compiler_generation, authenticated, session,
                target, target._artifacts, self._identity,
            )

            with self._proof_lock:
                issued = _Admission(
                    session, target, target._artifacts, authenticated,
                    version, runtime, session._chain._sets[compiler_generation],
                    compiler_generation, MappingProxyType(bindings), snapshots,
                )
                if snapshots is not None:
                    issued.check_bindings(publishing=True)
                self._issued[deployment] = issued

            for event in session.trace():
                self._trace._events.append(event)
            return deployment
        except BaseException:
            for artifact_set in target._sets.values():
                artifact_set.invalidate()
            raise

    def _check_lifetime(
        self, deployment: RestrictedDeployment,
    ) -> _Admission:
        if not isinstance(deployment, RestrictedDeployment):
            raise AdmissionRejected("unknown restricted deployment")

        issued = self._issued.get(deployment)
        if issued is None or deployment._owner is not self._identity:
            raise AdmissionRejected(
                "restricted deployment was not issued here"
            )

        session, target = issued.session, issued.target
        artifact_set, version = issued.store, issued.version
        if (
            deployment._session is not session
            or deployment._target is not target
            or deployment._artifact_set is not artifact_set
            or deployment.artifacts is not issued.artifacts
            or session.target_runtime is not issued.runtime
            or target.runtime is not issued.runtime
            or target.state is not version.state
            or target._chain is not session._chain
            or target._artifacts is not artifact_set
            or target.runtime.active is not version
            or target._sets.get(version) is not artifact_set
        ):
            raise AdmissionRejected(
                "restricted deployment bindings were altered"
            )

        if issued.snapshots is not None:
            _identifier_payload(deployment.source_state_id)
            _identifier_payload(target.state.id)
            _identifier_payload(version.state.id)
        if deployment.source_state_id != target.state.id:
            raise AdmissionRejected("restricted source identity changed")
        if (
            type(deployment.compiler_generation) is not int
            or type(target.compiler_generation) is not int
            or deployment.compiler_generation != issued.compiler_generation
            or target.compiler_generation != issued.compiler_generation
        ):
            raise AdmissionRejected(
                "restricted compiler generation changed"
            )
        if version.state.id != deployment.source_state_id:
            raise AdmissionRejected("restricted runtime changed state")
        if not artifact_set.valid:
            raise AdmissionRejected("restricted deployment was invalidated")

        chain = session._chain
        source_generation = chain._sets.get(deployment.compiler_generation)
        if source_generation is not issued.generation or not source_generation.valid:
            raise AdmissionRejected(
                "producing compiler generation is invalid"
            )

        return issued

    def _check_deployment(self, deployment: RestrictedDeployment) -> None:
        issued = self._check_lifetime(deployment)
        if issued.snapshots is not None:
            issued.check_bindings()
            return
        authenticated = deployment.artifacts
        current = deployment._artifact_set.artifacts()
        if len(current) != len(authenticated):
            raise AdmissionRejected("restricted artifact set changed")

        for key, expected in authenticated.items():
            artifact_id, chunk = issued.bindings[key]
            if (
                current.get(key) is not expected
                or expected.artifact_id != artifact_id
                or expected.chunk is not chunk
            ):
                raise AdmissionRejected(
                    "restricted admitted artifact was replaced"
                )
            expected.verify()

    def _execution_proof(
        self,
        deployment: RestrictedDeployment,
        entry: EntityID,
        policy: RestrictionPolicy,
    ) -> ExecutionProof:
        """Called under _proof_lock after full live binding validation."""
        if not isinstance(policy, RestrictionPolicy):
            raise TypeError("expected RestrictionPolicy")
        if not isinstance(entry, EntityID):
            raise AdmissionRejected("restricted entry must be an EntityID")
        version = deployment._target.runtime.active
        key = (version, entry, policy)
        bucket = self._proofs.get(deployment)
        existing = None if bucket is None else bucket.get(key)

        # A replacement verifier can impose new restrictions. Its decision
        # must precede any VM entry, even for an otherwise identical key.
        verifier = preflight
        if existing is not None and existing.verifier() is verifier:
            if (
                existing.issuer is not self._identity
                or existing.version is not version
                or existing.entry != entry
                or existing.policy != policy
                or existing.producing_generation is not self._issued[deployment].generation
            ):
                raise AdmissionRejected(
                    "execution proof differs from current authorization"
                )
            return existing

        generation = deployment._session._chain._sets.get(
            deployment.compiler_generation
        )
        if generation is None or not generation.valid:
            raise AdmissionRejected(
                "producing compiler generation is invalid"
            )

        allowed = verifier(version.state, deployment.artifacts, entry, policy)
        proof = issue_execution_proof(
            verifier=verifier,
            issuer=self._identity,
            version=version,
            compiler_generation=deployment.compiler_generation,
            producing_generation=generation,
            entry=entry,
            policy=policy,
            permitted=allowed,
            artifacts=deployment.artifacts,
        )

        # Publication must observe the same live issuer, Version,
        # compiler generation and original backing bindings.
        self._check_deployment(deployment)
        if (
            preflight is not verifier
            or deployment._target.runtime.active is not version
            or deployment._session._chain._sets.get(
                deployment.compiler_generation
            ) is not generation
        ):
            raise AdmissionRejected(
                "execution-proof authority changed during issuance"
            )

        if bucket is None:
            bucket = {}
            self._proofs[deployment] = bucket
        bucket[key] = proof
        return proof

    def run(
        self,
        deployment: RestrictedDeployment,
        entry: EntityID,
        *args: Any,
        policy: RestrictionPolicy | None = None,
    ) -> Any:
        """Run normal SHEAR bytecode over a proven, pinned admitted view."""
        selected = policy if policy is not None else RestrictionPolicy()
        proof = None
        authenticated = False

        try:
            # Serialize authentication through publication with invalidate().
            # A fresh proof still revalidates after construction.
            with self._proof_lock:
                self._check_deployment(deployment)
                source = StateID(deployment.source_state_id.value)
                generation = deployment.compiler_generation
                authenticated = True
                proof = self._execution_proof(deployment, entry, selected)

            invocation = _INVOCATION.get()
            if (
                invocation is not None
                and invocation.deployment is deployment
                and invocation.entry == entry
                and invocation.proof is None
            ):
                invocation.proof = proof
            resolver = _PinnedResolver(
                deployment, proof.permitted, selected, executor=self, proof=proof,
            )
            result = machine.run(
                deployment._target.runtime,
                entry,
                *(canonicalize(arg) for arg in args),
                resolver=resolver,
                may_activate=False,
            )
        except BaseException as exc:
            if not authenticated:
                raise  # Never trace untrusted deployment metadata.
            with _failure_trace(exc):
                self._trace.emit(
                    RESTRICTED_FAILURE,
                    ADMITTED_HOST,
                    entity=proof.entry if proof else (entry if isinstance(entry, EntityID) else None),
                    version=proof.root_version if proof else None,
                    artifact_id=proof.root_artifact_id if proof else None,
                    compiler_generation=generation,
                    target_state_id=source,
                    detail=(
                        "restricted invocation failed or was refused; "
                        f"evaluator_source={source.value}; "
                        f"failure={type(exc).__name__}"
                    ),
                )
            raise

        self._trace.emit(
            EXECUTE,
            ADMITTED_HOST,
            entity=proof.entry,
            version=proof.root_version,
            artifact_id=proof.root_artifact_id,
            compiler_generation=proof.compiler_generation,
            target_state_id=proof.source_state_id,
            detail="restricted invocation",
        )
        return result

    def invalidate(
        self, deployment: RestrictedDeployment,
    ) -> None:
        with self._proof_lock:
            self._check_deployment(deployment)
            deployment._artifact_set.invalidate()
            self._proofs.pop(deployment, None)

    def registry(
        self,
        bindings: Mapping[str, tuple[RestrictedDeployment, EntityID]],
        *,
        budget: int | None = None,
    ) -> RestrictedRegistry:
        return RestrictedRegistry(self, bindings, budget)

    def trace(self) -> tuple[TraceEvent, ...]:
        return self._trace.snapshot()


@dataclass(frozen=True)
class _OperationSelection:
    """Pinned host deployment selections for one target admission operation."""

    target_state_id: StateID
    operation: str
    bindings: Mapping[str, tuple[RestrictedDeployment, EntityID]]


class _RestrictedContext(EvaluationContext):
    """EvaluationContext with an optional runtime operation hook."""

    def __init__(
        self,
        registry: RestrictedRegistry,
        externals: Mapping[str, Evaluator],
        budget: int | None,
    ) -> None:
        super().__init__(externals, budget=budget)
        object.__setattr__(self, "_registry", registry)

    def operation_scope(self, target_state_id: StateID, operation: str):
        return self._registry.operation_scope(target_state_id, operation)


class RestrictedRegistry:
    """Select named, independently deployed SHEAR evaluators.

    Replacement is atomic between operations. The active operation keeps
    its selected bindings even when the registry changes.
    """

    def __init__(
        self,
        executor: RestrictedExecutor,
        bindings: Mapping[str, tuple[RestrictedDeployment, EntityID]],
        budget: int | None,
    ) -> None:
        self._executor = executor
        self._bindings: dict[
            str, tuple[RestrictedDeployment, EntityID]
        ] = {}
        self._operation: ContextVar[
            _OperationSelection | None
        ] = ContextVar(
            "shear_restricted_evaluator_operation",
            default=None,
        )

        for name, binding in bindings.items():
            self._set(name, binding)

        evaluators = {
            name: Evaluator(
                lambda subject, name=name: self._evaluate(name, subject)
            )
            for name in self._bindings
        }
        self.context = _RestrictedContext(
            self, evaluators, budget=budget,
        )

    def _set(
        self,
        name: str,
        binding: tuple[RestrictedDeployment, EntityID],
    ) -> None:
        if not isinstance(name, str) or not name:
            raise TypeError("external evaluator name must be non-empty")
        if not isinstance(binding, tuple) or len(binding) != 2:
            raise TypeError(
                "evaluator selection requires deployment and entry"
            )

        deployment, entry = binding
        self._executor._check_deployment(deployment)
        if not isinstance(entry, EntityID):
            raise TypeError("evaluator entry must be an EntityID")

        state = deployment._target.state
        value = state.values.get(entry)
        if value is None or _definition_of(value) is None:
            raise AdmissionRejected(
                "evaluator entry is not a loaded function"
            )
        self._bindings[name] = (deployment, entry)

    def replace(
        self,
        name: str,
        binding: tuple[RestrictedDeployment, EntityID],
    ) -> None:
        if name not in self._bindings:
            raise KeyError("cannot replace an unknown named evaluator")
        self._set(name, binding)

    @contextmanager
    def operation_scope(
        self, target_state_id: StateID, operation: str,
    ) -> Iterator[None]:
        """Pin all selected deployments before constraint evaluation."""
        if not isinstance(target_state_id, StateID):
            raise TypeError("operation target must be a StateID")
        if operation not in {"load", "write", "activate", "trial"}:
            raise ValueError("unknown restricted admission operation")

        snapshot = _OperationSelection(
            target_state_id,
            operation,
            MappingProxyType(dict(self._bindings)),
        )
        token = self._operation.set(snapshot)
        try:
            yield
        finally:
            self._operation.reset(token)

    def _record_operation(
        self,
        name: str,
        invocation: _Invocation,
        operation: _OperationSelection,
        outcome: str,
    ) -> None:
        """Only attribute an artifact when this invocation obtained a proof."""
        proof = invocation.proof
        if proof is None and outcome == "success":
            raise AdmissionRejected("missing registry execution provenance")
        source = proof.source_state_id.value if proof else "unverified"
        self._executor._trace.emit(
            EXECUTE if outcome == "success" else RESTRICTED_FAILURE,
            ADMITTED_HOST,
            entity=proof.entry if proof else invocation.entry,
            version=proof.root_version if proof else None,
            artifact_id=proof.root_artifact_id if proof else None,
            compiler_generation=proof.compiler_generation if proof else None,
            target_state_id=operation.target_state_id,
            detail=(
                f"{operation.operation}: External({name}); "
                f"evaluator_source={source}; outcome={outcome}"
            ),
        )

    def _evaluate(self, name: str, subject: Any) -> ConstraintResult:
        operation = self._operation.get()
        selected = (
            self._bindings
            if operation is None
            else operation.bindings
        )
        deployment, entry = selected[name]
        invocation = _Invocation(deployment, entry)
        token = _INVOCATION.set(invocation)

        try:
            result = self._executor.run(
                deployment,
                entry,
                canonicalize(subject),
                policy=RestrictionPolicy(),
            )
            if type(result) is not str or result not in (
                "satisfied", "violated", "unknown",
            ):
                raise TypeError("invalid named constraint result")
            converted = ConstraintResult(result)
        except BaseException as exc:
            if operation is not None:
                with _failure_trace(exc):
                    self._record_operation(
                        name, invocation, operation, f"failure:{type(exc).__name__}",
                    )
            raise
        finally:
            _INVOCATION.reset(token)

        if operation is not None:
            self._record_operation(name, invocation, operation, "success")
        return converted
