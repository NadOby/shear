"""Warm-only diagnostic of exact bindings for restricted artifact verification."""

from contextlib import contextmanager
from dataclasses import replace
import json
import random
from unittest.mock import patch

from shear import machine
from shear.hosted_bootstrap.artifacts import Artifact
from shear.hosted_bootstrap.restricted import _PinnedResolver
from shear.hosted_bootstrap.errors import AdmissionRejected
from shear.identity import EntityID, StateID, VersionID
from tests.constraint_functions_specialization_cases import prepare
from tests.constraint_functions_specialization_benchmark import _time_batch


def _capture(value, identifiers):
    kind = type(value)
    if kind is tuple:
        return all(_capture(item, identifiers) for item in value)
    if kind is EntityID or kind is StateID or kind is VersionID:
        if type(value.value) is not str:
            return False
        identifiers.append((value, kind, value.value))
        return True
    return value is None or kind is str or kind is int or kind is bool or kind is bytes


@contextmanager
def snapshots(deployment):
    original = Artifact.verify
    records = {}
    for a in deployment.artifacts.values():
        original(a)
        fields = (a.domain, a.state_id, a.entity, a.version, a.owner, a.chunk,
                  a.generation, a.produced_by, a.artifact_id, a.reused_from)
        identifiers = []
        if type(a) is Artifact and _capture(fields, identifiers):
            records[id(a)] = (a, fields, tuple(identifiers))

    def verify(a):
        record = records.get(id(a))
        if record is None:
            return original(a)
        expected, fields, identifiers = record
        if (a is not expected or type(a) is not Artifact
                or a.domain is not fields[0] or a.state_id is not fields[1]
                or a.entity is not fields[2] or a.version is not fields[3]
                or a.owner is not fields[4] or a.chunk is not fields[5]
                or a.generation is not fields[6] or a.produced_by is not fields[7]
                or a.artifact_id is not fields[8] or a.reused_from is not fields[9]):
            raise AdmissionRejected("changed artifact field")
        for identifier, kind, payload in identifiers:
            if type(identifier) is not kind or identifier.value is not payload:
                raise AdmissionRejected("changed artifact identifier")

    with patch.object(Artifact, "verify", verify):
        yield records


def _witnesses(row, deployment, records):
    call = row["calls"]["generic"]

    def reject():
        try:
            call()
        except AdmissionRejected:
            return
        raise RuntimeError("mutation accepted")

    def recover():
        if call() != row["expected"]:
            raise RuntimeError("restored call failed")

    key, artifact = next(iter(deployment.artifacts.items()))
    nested = next(ids[4][0] for _, _, ids in records.values() if len(ids) > 4)
    for target, name, changed in (
        (nested, "value", "changed"),
        (artifact, "produced_by", True),
        (artifact, "chunk", tuple(list(artifact.chunk))),
    ):
        old = getattr(target, name)
        if old is changed:
            raise RuntimeError("vacuous mutation")
        try:
            object.__setattr__(target, name, changed)
            with patch.object(machine, "run") as vm:
                reject()
                vm.assert_not_called()
        finally:
            object.__setattr__(target, name, old)
        recover()

    backing = deployment._artifact_set._artifacts
    try:
        backing[key] = replace(artifact)
        with patch.object(machine, "run") as vm:
            reject()
            vm.assert_not_called()
    finally:
        backing[key] = artifact
    recover()

    original = _PinnedResolver.for_version
    opened = []

    def changed_opening(resolver, version, entity, owner):
        current = backing[entity, version.state.values[entity].version_id]
        old = current.produced_by
        opened.append(entity)
        try:
            object.__setattr__(current, "produced_by", True)
            return original(resolver, version, entity, owner)
        finally:
            object.__setattr__(current, "produced_by", old)

    with patch.object(_PinnedResolver, "for_version", changed_opening):
        reject()
    if not opened:
        raise RuntimeError("no node opening")
    recover()


def run(context=snapshots):
    rows, _ = prepare()
    deployment = rows[0]["calls"]["generic"].args[0]
    rng = random.Random(123)
    with context(deployment) as records:
        if len(records) != len(deployment.artifacts):
            raise RuntimeError("unsupported artifact")
        for row in rows:
            call = row["calls"]["generic"]
            if call.args[0] is not deployment or call() != row["expected"]:
                raise RuntimeError(row["name"])
        _witnesses(rows[0], deployment, records)
        for block in range(40):
            rng.shuffle(rows)
            for row in rows:
                sample = dict(block=block, workload=row["name"])
                paths = ["incumbent", "generic"]
                if block % 2:
                    paths.reverse()
                for path in paths:
                    call = row["calls"][path]
                    count = 2048 if path == "incumbent" else 1
                    elapsed, _ = _time_batch(call, count, row["expected"])
                    sample[path] = elapsed / count
                print(json.dumps(sample))


def main():
    run()


if __name__ == "__main__":
    main()
