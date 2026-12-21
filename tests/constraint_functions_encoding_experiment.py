"""Diagnostic only. Compare fused encoding with the original live verifier."""

from functools import lru_cache
from hashlib import sha256
import json
import random
from time import perf_counter_ns
from unittest.mock import patch

from shear.canonical import canonical_serialize, canonicalize
from shear.hosted_bootstrap import artifacts
from shear.identity import EntityID, StateID, VersionID
from tests.constraint_functions_specialization_cases import prepare


@lru_cache(maxsize=1024)
def _text(value):
    data = value.encode("utf-8")
    return b"S" + len(data).to_bytes(8) + data


def _prefix(kind):
    return b"U" + (3).to_bytes(8) + _text("__type__") + _text(kind)


_TUPLE = _prefix("tuple") + b"U"
_IDS = {EntityID: _prefix("entity_id"), StateID: _prefix("state_id"),
        VersionID: _prefix("version_id")}


def _encode(value):
    kind = type(value)
    if kind is tuple:
        return _TUPLE + len(value).to_bytes(8) + b"".join(map(_encode, value))
    if kind is str:
        return _text(value)
    if kind is EntityID or kind is StateID or kind is VersionID:
        payload = value.value
        if type(payload) is str:
            return _IDS[kind] + _text(payload)
    return canonical_serialize(canonicalize(value))


def _identity(domain, generation, produced_by, state_id, entity, version,
              owner, chunk, reused_from):
    content = ("artifact", domain, generation, produced_by, state_id,
               entity, version, owner, chunk)
    if reused_from is not None:
        content += (reused_from,)
    return sha256(_encode(content)).hexdigest()


def check_encodings(cases):
    seen = set()
    for row, path in cases:
        deployment = row["calls"][path].args[0]
        if id(deployment) in seen:
            continue
        seen.add(id(deployment))
        for artifact in deployment.artifacts.values():
            fields = (artifact.domain, artifact.generation, artifact.produced_by,
                      artifact.state_id, artifact.entity, artifact.version,
                      artifact.owner, artifact.chunk)
            content = ("artifact", *fields)
            if artifact.reused_from is not None:
                content += (artifact.reused_from,)
            if _encode(content) != canonical_serialize(canonicalize(content)):
                raise RuntimeError("artifact encoding mismatch")
            if _identity(*fields, artifact.reused_from) != artifact.artifact_id:
                raise RuntimeError("artifact ID mismatch")

def fused_verifier(rows):
    check_encodings((row, path) for row in rows for path in
                    ("generic", "handwritten", "specialized"))
    return patch.object(artifacts, "artifact_id", _identity)


def main():
    rows, _ = prepare()
    reference = artifacts.artifact_id
    cases = [(row, path) for row in rows for path in ("generic", "specialized")]
    check_encodings(cases)
    rng = random.Random(123)
    for block in range(24):
        rng.shuffle(cases)
        for row, path in cases:
            record = dict(block=block, workload=row["name"], path=path)
            variants = [("original", reference), ("fused", _identity)]
            if block % 2:
                variants.reverse()
            for name, function in variants:
                with patch.object(artifacts, "artifact_id", function):
                    start = perf_counter_ns()
                    result = row["calls"][path]()
                    record[name] = perf_counter_ns() - start
                if result != row["expected"]:
                    raise RuntimeError(record)
            print(json.dumps(record), flush=True)


if __name__ == "__main__":
    main()
