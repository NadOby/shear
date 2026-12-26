"""GH-184 direct LLVM rejection and recovery probes (rows D–K)."""
from dataclasses import replace
from functools import partial
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shear import Runtime
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.artifacts import artifact_id
from shear.lang import Function, links
from tests.live_support import admitted_run
from tests.test_lang import make_state
from .llvm import build
from .llvm_emitter import prepare_emitter
from .native import CONDITIONAL, EMIT, ENDS, ENTRY, ID, OFFSET, PLAN, graph, prepare
from . import verify


class Negative(unittest.TestCase):
    def setUp(self):
        self.emitter = prepare_emitter()
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.empty = self.root / "empty"
        self.empty.mkdir()

    check_cli = verify.Native.check_cli

    def test_terminators(self):
        session = prepare(graph(7))
        dest = self.root / "ends"
        run = self.emitter.run
        for index in range(10):
            for replacement in ((), ((),), (("STOP",),), (("END", 0),)):
                def corrupt(function, tails):
                    self.assertEqual(function, ENDS)
                    self.assertEqual(tails, (("END",),) * 10)
                    return run(function, tails[:index] + replacement + tails[index + 1:])

                with self.subTest(index=index, replacement=replacement), (
                    patch.object(type(self.emitter), "run", side_effect=corrupt)
                ) as calls, patch("subprocess.run") as cc:
                    with self.assertRaisesRegex(ValueError, "unsupported chunk terminators"):
                        build(session, session.target_runtime.active, dest, self.emitter)
                    calls.assert_called_once()
                    cc.assert_not_called()
                    self.assertFalse(dest.exists())
        binary = build(session, session.target_runtime.active, dest, self.emitter)
        self.check_cli(binary, ["-1"], 0, "6\n")
        self.check_cli(binary, ["1"], 0, "1\n")

    def test_invalid_successors(self):
        session = prepare(graph(7))
        version = session.target_runtime.active
        dest = self.root / "successors"
        registry = session._bound()._artifacts._artifacts
        key = next(k for k in session.admitted(version) if k[0] == ID("entry/0.0"))
        original = registry[key]
        start, (opcode, yes, no), end = original.chunk
        # Simulate a compiler error with intact artifact integrity.
        for targets in ((yes,), (no, yes), (yes, yes), (yes, ID("entry/0.99"))):
            with self.subTest(targets=targets):
                chunk = (start, (opcode, *targets), end)
                digest = artifact_id(original.domain, original.generation, original.produced_by,
                                     original.state_id, original.entity, original.version,
                                     original.owner, chunk, original.reused_from)
                invalid = replace(original, chunk=chunk, artifact_id=digest)
                with patch.dict(registry, {key: invalid}), patch("subprocess.run") as cc:
                    with self.assertRaisesRegex(ValueError, "unsupported chunk at entry/0[.]0"):
                        build(session, version, dest, self.emitter)
                    cc.assert_not_called()
                    self.assertFalse(dest.exists())
        self.check_cli(build(session, version, dest, self.emitter), ["-1"], 0, "6\n")

    def test_binary_instructions(self):
        session = prepare(graph(7))
        version = session.target_runtime.active
        dest = self.root / "guards"
        run = self.emitter.run
        for target, op, other, error in (
            (EMIT, "add", "lt", "unsupported offset expression"),
            (CONDITIONAL, "lt", "add", "unsupported entry conditional"),
        ):
            guards = ((), ("BOOL", op), ("INT", other))
            names = ("offset/0.1", "offset/0.2") if target == EMIT else ("entry/0.2", "entry/0.3")
            for index, name in ((0, None), (1, None), (2, None), (3, names[0]), (4, names[1])):
                evaluations = ((), ("EVAL",), (name,), ("ARG", name), ("EVAL", name, name))
                operations = ((), (other.upper(),), (op.upper(), 1), op.upper())
                cases = (guards, guards, operations, evaluations, evaluations)
                for invalid in cases[index]:
                    def corrupt(function, *args):
                        if function != target:
                            return run(function, *args)
                        self.assertEqual(args[:2], (("INT", op),) * 2)
                        if index == 2:
                            self.assertEqual(args[index], (op.upper(),))
                        if index >= 3:
                            self.assertEqual(args[index], ("EVAL", name))
                        altered = list(args)
                        altered[index] = invalid
                        tokens = run(function, *altered)
                        self.assertEqual(tokens, ())
                        return tokens

                    with self.subTest(op=op, index=index, invalid=invalid), (
                        patch.object(type(self.emitter), "run", side_effect=corrupt)
                    ), patch("subprocess.run") as cc:
                        with self.assertRaisesRegex(ValueError, error):
                            build(session, version, dest, self.emitter)
                        cc.assert_not_called()
                        self.assertFalse(dest.exists())
        self.check_cli(build(session, version, dest, self.emitter), ["-1"], 0, "6\n")

    def test_invalid_emission(self):
        session = prepare(graph(7))
        version = session.target_runtime.active
        dest = self.root / "invalid"
        arg, zero = ("ARG", "x"), ("LIT", 0)
        operands = (("EVAL", "a"), ("EVAL", "b"), "a", arg, "b", zero)
        conditional = partial(admitted_run, self.emitter, CONDITIONAL, ("INT", "lt"), ("INT", "lt"))
        for op, edge in (("LT", "JUMP"), ("GT", "BRANCH")):
            self.assertEqual(conditional((op,), *operands, edge, "call", "identity", ("EVAL", "c"), "c"), ())
        expected = (
            "  %negative = icmp slt i64 %x, 0",
            "  br i1 %negative, label %then, label %else",
            "then:",
            "  %result = call i64 @offset(i64 %x)\n  ret i64 %result",
            "else:",
            "  ret i64 %x",
        )
        for valid in (operands, (("EVAL", "x1"), ("EVAL", "x2"), "x2", zero, "x1", arg)):
            self.assertEqual(conditional(("LT",), *valid, "BRANCH", "call", "identity", ("EVAL", "renamed"), "renamed"), expected)
        run_emitter = self.emitter.run
        target = "entry/0.1"
        for condition, name in (
            ((), target), (("EVAL",), target), ((target,), target),
            (("ARG", target), target), (("EVAL", target, target), target),
            (("EVAL", "other"), target), (("EVAL", target), ""), (("EVAL", ""), ""),
        ):
            def corrupt_condition(function, *args):
                if function == CONDITIONAL:
                    self.assertEqual(args[-2:], (("EVAL", target), target))
                    return run_emitter(function, *args[:-2], condition, name)
                return run_emitter(function, *args)

            with patch.object(type(self.emitter), "run", side_effect=corrupt_condition), patch("subprocess.run") as cc:
                with self.assertRaisesRegex(ValueError, "unsupported entry conditional"):
                    build(session, version, dest, self.emitter)
                cc.assert_not_called()
                self.assertFalse(dest.exists())

        for invalid_pair in ((("EVAL", "b"), ("EVAL", "a"), "a", arg, "b", zero),
                             (("EVAL", "a"), ("EVAL", "b"), "c", arg, "b", zero),
                             (("EVAL", "a"), ("EVAL", "a"), "a", arg, "a", zero),
                             (("EVAL", "a"), ("EVAL", "b"), "a", ("ARG", "y"), "b", zero),
                             (("EVAL", "a"), ("EVAL", "b"), "a", arg, "b", ("LIT", 1))):
            def corrupt_pair(function, *args):
                if function == CONDITIONAL:
                    return run_emitter(function, *args[:3], *invalid_pair, *args[9:])
                return run_emitter(function, *args)

            with patch.object(type(self.emitter), "run", side_effect=corrupt_pair), patch("subprocess.run") as cc:
                with self.assertRaisesRegex(ValueError, "unsupported entry conditional"):
                    build(session, version, dest, self.emitter)
                cc.assert_not_called()
                self.assertFalse(dest.exists())

        arg = (arg,)
        dependency = "entry/0.5"
        call = (("EVAL", dependency), ("CALL", "offset", 1))
        edge = ("BRANCH", "a", "b")
        resolve = partial(admitted_run, self.emitter, PLAN, edge, "a", "b")
        plan = partial(resolve, dependency, arg)
        renamed = (("EVAL", "input"), call[1])
        self.assertEqual(resolve("input", arg, "a", renamed, "b", arg), ("call", "identity"))
        self.assertEqual(plan("b", call, "a", arg), ("identity", "call"))
        self.assertEqual(plan("a", arg, "b", call), ("identity", "call"))
        self.assertEqual(plan("a", call, "b", arg), ("call", "identity"))
        self.assertEqual(plan("a", call, "a", arg), (False, False))
        self.assertEqual(plan("a", arg, "c", call), ("identity", False))
        bad = (call[0], ("CALL", "unknown", 1))
        self.assertEqual(plan("a", bad, "b", arg), (False, "identity"))
        reversed_tokens = conditional(("LT",), *operands, "BRANCH", "identity", "call", ("EVAL", "c"), "c")
        self.assertEqual(reversed_tokens, (*expected[:3], expected[5], expected[4], expected[3]))
        invalid = [(dependency, arg, "a", call, "a", arg),
                   (dependency, arg, "a", arg, "c", call),
                   (dependency, arg, "a", bad, "b", arg)]
        for name, instructions in (("other", arg), (dependency, ()), (dependency, (("ARG", "y"),)),
                                   (dependency, (("LIT", 0),))):
            descriptions = (name, instructions, "a", call, "b", arg)
            self.assertEqual(resolve(*descriptions), (False, "identity"))
            invalid.append(descriptions)
        for malformed in (((*call[0], "CALL"), ("offset", 1)), call[:1], call[1:],
                          (*call, call[1]), (*call[0], *call[1])):
            descriptions = (dependency, arg, "a", malformed, "b", arg)
            self.assertEqual(resolve(*descriptions), (False, "identity"))
            invalid.append(descriptions)
        cases = [(edge, descriptions) for descriptions in invalid]
        valid_targets = (dependency, arg, "a", call, "b", arg)
        for malformed in (("JUMP", "a", "b"), edge[:-1], (*edge, "c"),
                          ("BRANCH", "b", "a"), ("BRANCH", "a", "c")):
            self.assertEqual(admitted_run(self.emitter, PLAN, malformed, "a", "b", *valid_targets), ())
            cases.append((malformed, valid_targets))
        for instruction, descriptions in cases:
            def corrupt(function, *args):
                if function == PLAN:
                    return run_emitter(PLAN, instruction, "a", "b", *descriptions)
                return run_emitter(function, *args)

            with patch.object(type(self.emitter), "run", side_effect=corrupt), patch("subprocess.run") as cc:
                with self.assertRaisesRegex(ValueError, "unsupported successor plan"):
                    build(session, version, dest, self.emitter)
                cc.assert_not_called()
                self.assertFalse(dest.exists())

        offset = ("  %sum = add i64 %y, ", "7")
        plans = [("call",), ("identity", "call"), ("call", "call"), ("call", "unknown")]
        for replies in [[("bad",)], [offset, ("call", "identity"), expected[:-1]],
                        *([offset, plan] for plan in plans)]:
            with patch.object(type(self.emitter), "run", side_effect=[True, *replies]) as calls, (
                patch("subprocess.run")
            ) as cc:
                with self.assertRaises(ValueError):
                    build(session, version, dest, self.emitter)
                self.assertEqual(calls.call_count, 1 + len(replies))
                cc.assert_not_called()
                self.assertFalse(dest.exists())
        self.check_cli(build(session, version, dest, self.emitter), ["-1"], 0, "6\n")

    def test_unsupported_operand(self):
        session = prepare(graph(8))
        dest = self.root / "operand"
        with patch("subprocess.run") as cc, self.assertRaises(ValueError):
            build(session, session.target_runtime.active, dest, self.emitter)
        cc.assert_not_called()
        self.assertFalse(dest.exists())
        arg, lit = ("ARG", "y"), ("LIT", 9)
        emit = partial(admitted_run, self.emitter, EMIT, ("INT", "add"), ("INT", "add"))
        self.assertEqual(emit(("ADD",), ("EVAL", "u"), ("EVAL", "v"), "v", lit, "u", arg), ("  %sum = add i64 %y, ", "9"))
        self.assertEqual(emit(("ADD",), ("EVAL", "a"), ("EVAL", "b"), "a", arg, "b", ("LIT", 7)), ("  %sum = add i64 %y, ", "7"))
        self.assertEqual(emit(("SUB",), ("EVAL", "a"), ("EVAL", "b"), "a", arg, "b", lit), ())
        clean = prepare(graph(9))
        run = self.emitter.run
        for pair in ((("EVAL", "b"), ("EVAL", "a"), "a", arg, "b", lit),
                     (("EVAL", "a"), ("EVAL", "b"), "c", arg, "b", lit),
                     (("EVAL", "a"), ("EVAL", "a"), "a", arg, "a", lit),
                     (("EVAL", "a"), ("EVAL", "b"), "a", ("ARG", "x"), "b", lit),
                     (("EVAL", "a"), ("EVAL", "b"), "a", arg, "b", ("LIT", 8))):
            self.assertEqual(emit(("ADD",), *pair), ())

            def corrupt(function, *args):
                return run(function, *args[:3], *pair) if function == EMIT else run(function, *args)

            with patch.object(type(self.emitter), "run", side_effect=corrupt), patch("subprocess.run") as cc:
                with self.assertRaisesRegex(ValueError, "unsupported offset expression"):
                    build(clean, clean.target_runtime.active, dest, self.emitter)
                cc.assert_not_called()
                self.assertFalse(dest.exists())
        binary = build(clean, clean.target_runtime.active, dest, self.emitter)
        self.check_cli(binary, ["-1"], 0, "8\n")

    def test_rejections(self):
        x = ("arg", "x")
        dead = make_state({
            ENTRY: Function(("x",), ("if", ("lit", False), ("mul", x, x), x)),
            OFFSET: Function(("y",), ("add", ("arg", "y"), ("lit", 7))),
            ID("entry.links"): links(ENTRY, offset=OFFSET),
        })
        for reason in ("missing", "invalidated", "forged", "stale", "dead", "cc"):
            with self.subTest(reason=reason):
                session = prepare(dead if reason == "dead" else graph(7))
                version = session.target_runtime.active
                registry = session._bound()._artifacts
                if reason in ("missing", "forged"):
                    key = next(k for k in session.admitted(version) if k[0] == ID("entry/0.6"))
                if reason == "missing":
                    del registry._artifacts[key]
                elif reason == "invalidated":
                    registry.invalidate()
                elif reason == "forged":
                    registry._artifacts[key] = replace(registry._artifacts[key], artifact_id="bad")
                elif reason == "stale":
                    version = Runtime(graph(9)).active
                dest = self.root / reason
                with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "cc")) as cc:
                    error = (subprocess.CalledProcessError if reason == "cc" else
                             ValueError if reason == "dead" else AdmissionRejected)
                    with self.assertRaises(error):
                        build(session, version, dest, self.emitter)
                    self.assertEqual(cc.call_count, int(reason == "cc"))
                self.assertFalse(dest.exists())
                clean = prepare(graph(7))
                self.check_cli(build(clean, clean.target_runtime.active, dest, self.emitter), ["-1"], 0, "6\n")
