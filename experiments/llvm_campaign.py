"""Bounded GH-189 replay. Run with python3 -m experiments.llvm_campaign."""
from collections import Counter
from dataclasses import replace
from functools import partial
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from types import ModuleType
from unittest.mock import patch

from shear.hosted_bootstrap.artifacts import artifact_id
from tests.generation import case_count, seeds
from . import llvm, llvm_emitter
from .llvm_inputs import cases, check_language
from .native import ID, graph, prepare

FAULTS = {
    "unsigned": ("icmp slt", "icmp ult", 2),
    "inverted": ("label %then, label %else", "label %else, label %then", 2),
    "return": ("ret i64 %sum", "ret i64 %y", 1),
    "tag": ("icmp ne i64 %boolean", "icmp ne i64 0", 1),
    "subset": ("graph(n).id: n for n in (7, 9)", "graph(n).id: n for n in (7, 8, 9)", 1),
}


def mutant(name):
    path = Path(llvm_emitter.__file__)
    source = path.read_text()
    old, new, count = FAULTS[name]
    if source.count(old) != count:
        raise RuntimeError(f"fault site drift: {name}")
    module = ModuleType(llvm_emitter.__name__)
    module.__package__ = __package__
    exec(compile(source.replace(old, new), str(path), "exec"), vars(module))
    return module


def build(root, name, session, emitter, direct):
    with patch.object(llvm, "llvm_emitter", emitter):
        return llvm.build(session, session.target_runtime.active, root / name,
                          emitter.prepare_emitter() if name in ("unsigned", "inverted") else direct)


def observe(binary, args):
    result = subprocess.run([binary, *args], capture_output=True, text=True)
    return result.returncode, result.stdout, result.stderr


def rejection(root, session, direct, translator):
    dest = root / "forbidden"
    with patch.object(llvm, "llvm_emitter", translator), patch(
        "subprocess.run", side_effect=AssertionError("tool reached")
    ) as tools:
        try:
            llvm.build(session, session.target_runtime.active, dest, direct)
        except ValueError as exc:
            tools.assert_not_called()
            if dest.exists():
                raise AssertionError("published rejected build")
            return str(exc)
    raise AssertionError("unexpected acceptance")


def reject_chunks(root, session, direct):
    registry = session._bound()._artifacts._artifacts
    key = next(k for k in session.admitted(session.target_runtime.active)
               if k[0] == ID("entry/0.0"))
    old = registry[key]
    start, (opcode, yes, no), end = old.chunk
    for targets in ((no, yes), (yes, yes)):
        chunk = (start, (opcode, *targets), end)
        digest = artifact_id(old.domain, old.generation, old.produced_by,
                             old.state_id, old.entity, old.version, old.owner,
                             chunk, old.reused_from)
        bad = replace(old, chunk=chunk, artifact_id=digest)
        with patch.dict(registry, {key: bad}):
            reason = rejection(root, session, direct, llvm_emitter)
            if reason != "unsupported chunk at entry/0.0":
                raise AssertionError((targets, reason))
        yield targets


def campaign(root, selected, counts, context):
    seed = selected[0]
    direct = llvm_emitter.prepare_emitter()
    invalid = prepare(graph(8))
    context.update(site="subset", graph=8)
    gate = "outside the frozen graph subset"
    for module, expected in ((llvm_emitter, gate), (mutant("subset"), "unsupported offset expression"),
                             (llvm_emitter, gate)):
        reason = rejection(root, invalid, direct, module)
        if reason == gate and expected != gate:
            counts["survivor"] += 1
        if reason != expected:
            raise AssertionError((expected, reason))
        counts["pre-execution rejection"] += 1
    counts["validation kill"] += 1
    print("subset: escaped graph gate, rejected at offset, restored graph gate")

    for n in (7, 9):
        context.update(site="chunks", graph=n, seed=seed)
        session = prepare(graph(n))
        for targets in reject_chunks(root, session, direct):
            counts["pre-execution rejection"] += 1
        context.update(site="clean")
        binary = llvm.build(session, session.target_runtime.active, root / str(n), direct)
        counts["builds"] += 1
        for current in selected:
            for args, expected, value in cases(current, n):
                context.update(seed=current, args=args, expected=expected)
                actual = observe(binary, args)
                counts["clean CLI"] += 1
                if actual != expected:
                    raise AssertionError((expected, actual))
                check_language(session, value, expected)
                if value is not None:
                    counts["language"] += 2
        if n != 7:
            continue
        for name in ("unsigned", "inverted", "return", "tag"):
            args, expected, _ = next(row for row in cases(seed, n)
                                     if row[0] == (("true",) if name == "tag" else ("-1",)))
            context.update(site=name, seed=seed, args=args, expected=expected)
            changed = build(root, name, session, mutant(name), direct)
            counts["builds"] += 1
            if name != "tag":
                # Also kill with the generated negative, then reduce to -1.
                generated, wanted, x = list(cases(seed, n))[7]
                context.update(args=generated, expected=wanted)
                result = observe(changed, generated)
                counts["mutant CLI"] += 1
                if result == wanted:
                    counts["survivor"] += 1
                if result == wanted or result != (0, f"{x}\n", ""):
                    raise AssertionError((wanted, result))
                print(name, "generated", generated, wanted, result)
                context.update(args=args, expected=expected)
            actual = observe(changed, args)
            counts["mutant CLI"] += 1
            if actual == expected:
                counts["survivor"] += 1
            if actual != (0, "1\n" if name == "tag" else "-1\n", "") or actual == expected:
                raise AssertionError((expected, actual))
            counts["semantic kill"] += 1
            print(name, args, expected, actual)
            if observe(binary, args) != expected:
                raise AssertionError("clean retry failed")
            counts["clean CLI"] += 1


def bounded_run(run, command, **kwargs):
    # Only explicit diagnostics from assembly or verification count as invalid IR.
    if command in llvm.pipeline(False)[1:3]:
        kwargs["stderr"] = subprocess.PIPE
    try:
        return run(command, **{"timeout": 30, **kwargs})
    except subprocess.CalledProcessError as exc:
        if exc.stderr:
            print(exc.stderr)
        raise


def failure_kind(exc):
    diagnostic = exc.stderr or ""
    if (exc.cmd in llvm.pipeline(False)[1:3] and exc.returncode == 1
            and (re.search(r"program[.]ll:\d+:\d+: error:", diagnostic)
                 or "assembly parsed, but does not verify" in diagnostic
                 or "Broken module" in diagnostic)):
        return "invalid IR"
    return "infrastructure failure"


def main():
    if "SHEAR_SEED" not in os.environ and case_count(1) > 256:
        raise ValueError("maximum 256 seeds")
    selected = seeds(1)
    if len(selected) > 256:
        raise ValueError("maximum 256 seeds")
    start = monotonic()
    counts = Counter()
    context = dict(seed=selected[0], seeds=selected)
    try:
        with TemporaryDirectory() as root, patch("subprocess.run", partial(bounded_run, subprocess.run)):
            for tool in ("git", *llvm.TOOLS):
                command = ["git", "rev-parse", "HEAD"] if tool == "git" else [tool, "--version"]
                lines = subprocess.check_output(command, timeout=30, text=True).splitlines()
                context[tool] = next((line.strip() for line in lines if "version " in line), lines[0])
            print(json.dumps(context))
            campaign(Path(root), selected, counts, context)
    except subprocess.TimeoutExpired:
        counts["timeout"] += 1
        raise
    except subprocess.CalledProcessError as exc:
        counts[failure_kind(exc)] += 1
        raise
    except OSError:
        counts["infrastructure failure"] += 1
        raise
    finally:
        print(json.dumps(context), f"SHEAR_SEED={context['seed']} python3 -m experiments.llvm_campaign")
        print(dict(counts), round(monotonic() - start, 2), "seconds")


if __name__ == "__main__":
    main()
