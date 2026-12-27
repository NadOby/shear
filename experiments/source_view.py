"""GH-187. Run with python3 -m experiments.source_view NEW_DIRECTORY."""
from dataclasses import replace
from pathlib import Path
import sys
from unittest import TestCase

from shear import EntityID, Runtime, State
from shear.examples import EXAMPLES, play
from shear.examples._support import program
from shear.examples.compiler_source import LOWER_OP, SELF_LOWER, compiler_entities
from shear.hosted_bootstrap import AdmissionRejected
from shear.hosted_bootstrap.seed import SeedGate, verified_manifest
from shear.hosted_bootstrap.trace import Trace
from shear.lang import function_of, links as empty_links, load, run
from shear.reconcile import _graph_functions, _graph_links, reconcile
from shear.syntax import SourceError, parse, render_program

from .source_emission import check_emission, emitter_input

check = TestCase()


def compare(name, source, directory, example=None):
    original = load(source)
    text = render_program(original)
    (directory / f"{name}.shear").write_text(text)
    functions = _graph_functions(original)
    states = {"original": original}
    for mode, base in (("fresh", None), ("base", source)):
        parsed = parse(text, base=base)
        states[mode] = load(parsed)
        changed = sorted(k.value for k in source.values.keys() | parsed.values.keys()
                         if source.values.get(k) != parsed.values.get(k))
        if changed:
            print(name, mode, "input changes", changed)
    states["reconcile"] = reconcile(original, text).destination
    for mode, state in states.items():
        check.assertEqual(render_program(state), text)
        after = _graph_functions(state)
        check.assertEqual(functions.keys(), after.keys())
        bodies = sorted(k.value for k in functions if functions[k] != after[k])
        links = sorted(k.value for k in functions
                       if _graph_links(original, k) != _graph_links(state, k))
        if example:
            play(replace(example, program=state), run)
            if "self-modification" not in example.tags:
                check.assertNotIn("raw(", text)
        print(name, mode, "functions", bodies, "links", links, "same ID", state.id == original.id)
    return states


def isolate(source):
    """Explain every input difference without changing the parser or seed."""
    parsed = parse(render_program(load(source)))
    retained = dict(source.values)
    for name in ("upper", "named_tail"):
        relation = retained.pop(EntityID(name + ".links"))
        check.assertEqual(relation.content, empty_links(EntityID(name)).canonical_node())
    check.assertEqual(load(State.create(retained)).id, load(source).id)
    check.assertEqual(retained.keys(), parsed.values.keys())

    def constructed(expr):
        if not isinstance(expr, tuple):
            return expr
        if len(expr) == 2 and expr[0] == "lit" and isinstance(expr[1], tuple):
            check.assertIn(expr[1], ((), ("END",)))
            return ("tuple", *(("lit", item) for item in expr[1]))
        return tuple(map(constructed, expr))

    for key, value in retained.items():
        if key.value in ("lower_op", "named_tail"):
            before = function_of(value)
            after = function_of(parsed.values[key])
            check.assertNotEqual(before, after)
            check.assertEqual(replace(before, body=constructed(before.body)), after)
        else:
            check.assertEqual(value, parsed.values[key])


def lowering(states):
    manifest = verified_manifest()
    node = manifest.code_nodes[0].entity
    self_chunk = run(Runtime(states["original"]), SELF_LOWER)
    for mode, state in states.items():
        runtime = Runtime(state)
        check.assertEqual(run(runtime, SELF_LOWER), self_chunk)
        for op, instruction in ((("lit", 7), ("LIT", 7)),
                                (("bad",), ("RAISE", "unknown operation")),
                                (("lit", 7), ("LIT", 7))):
            check.assertEqual(run(runtime, LOWER_OP, op, 0), (instruction, ("END",)))
        gate = SeedGate(state, manifest, Trace())
        if mode == "original":
            gate.lower(node)
        else:
            with check.assertRaises(AdmissionRejected):
                gate.lower(node)

    original = states["original"]
    text = render_program(original)
    edit = text.replace('"LIT"', '"EDIT"', 1)
    edited = reconcile(original, edit).destination
    with check.assertRaises(SourceError):
        reconcile(edited, edit + "\nfn (")
    recovered = reconcile(edited, text).destination
    for state, tag in ((edited, "EDIT"), (recovered, "LIT"), (original, "LIT")):
        check.assertEqual(run(Runtime(state), LOWER_OP, ("lit", 7), 0), ((tag, 7), ("END",)))
    check.assertEqual(render_program(recovered), text)
    print("recovered original ID", recovered.id == original.id)


def main(directory):
    directory.mkdir()
    compiler = program(compiler_entities())
    isolate(compiler)
    lowering(compare("lowering", compiler, directory))
    for example in EXAMPLES:
        compare(example.name, example.program, directory, example)
    print(check_emission(compare("llvm-emitter", emitter_input(), directory)))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
