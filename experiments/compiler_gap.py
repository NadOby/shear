"""GH-203. Run python3 -m experiments.compiler_gap under Python 3.14."""
from collections import Counter

from shear.examples import control
from shear.hosted_bootstrap.seed import compiler_source_state, verified_manifest
from shear.lang import function_at, load
from shear.relations import relation_of
from tests.live_support import no_host_lowering

from . import control_emitter, llvm_emitter
from .native import graph, prepare


def main():
    state = compiler_source_state()
    seed = verified_manifest()
    kinds = {key: relation_of(value).kind for key, value in state.values.items()}
    print(state.id.value, Counter(kinds.values()))
    print("seed", len(seed.code_nodes), Counter(kinds[n.entity] for n in seed.code_nodes))
    for owner, kind in kinds.items():
        if kind == "definition":
            function = function_at(state, owner)
            try:
                control_emitter.subset(function)
            except ValueError as error:
                print(owner.value, owner in seed.functions, function.params,
                      function.body[0], error)
            else:
                raise AssertionError(owner)

    compiler = prepare(state)
    for route, supported, reason in (
        (llvm_emitter, graph(7), "outside the frozen graph subset"),
        (control_emitter, load(control.EXAMPLES[0].program),
         "too many values to unpack (expected 1, got 9)"),
    ):
        emitter = route.prepare_emitter()
        session = prepare(supported)
        with no_host_lowering():
            before = route.translate(session, session.target_runtime.active, emitter)
            try:
                route.translate(compiler, compiler.target_runtime.active, emitter)
            except ValueError as error:
                if str(error) != reason:
                    raise
                print(route.__name__, reason)
            else:
                raise AssertionError("compiler unexpectedly translated")
            after = route.translate(session, session.target_runtime.active, emitter)
            if not all(before) or before != after:
                raise AssertionError("control failed recovery")
            print(supported.id.value, "recovered")


if __name__ == "__main__":
    main()
