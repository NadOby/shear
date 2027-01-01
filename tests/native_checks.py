"""Every native check in one command: python3 -B -m tests.native_checks [--seed N] [--jobs N]

Runs all acceptances, the tracked functions of independent reviewers and generated
programs, each in its own process with a seed drawn here, and prints the output of a
failure with the command that repeats it. Needs the LLVM tools that
tests/native_functions_harness.py names. CI runs this command.
"""
import argparse
import random
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from experiments import native_functions as translator
from shear.hosted_bootstrap.seed import compiler_source_state
from tests import native_functions_harness as native
from tests.native_compiler_acceptance import NAMES

COMPILER, FUNCTIONS = "tests.native_compiler_acceptance", "tests.native_functions_acceptance"
PROGRAMS, OPEN = "tests.native_programs_acceptance", "experiments.native_programs"
CONTRACTS = "tests.native_contracts_acceptance"
UNSEEN = ((COMPILER, "tests/native_compiler_unseen.py"), (FUNCTIONS, "tests/native_functions_unseen.py"),
          (FUNCTIONS, "tests/native_functions_counterexamples.py"))


def sizing():
    """The form of each compiler function's size routine. No result shows a lost one."""
    program = native.Program(compiler_source_state(), NAMES)
    forms = translator.translate(program.opaque).sizing
    return {program.names[name].value: form for name, form in forms.items()}


def run(arguments):
    begun = time.monotonic()
    done = subprocess.run([sys.executable, "-B", "-m", *arguments], text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    seconds = time.monotonic() - begun
    print(f"{'ok  ' if done.returncode == 0 else 'FAIL'} {seconds:5.0f}s  python3 -B -m {shlex.join(arguments)}",
          flush=True)
    if done.returncode:
        print(done.stdout, flush=True)
    return done.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--seed", type=int, default=random.randrange(2**32))
    parser.add_argument("--programs", type=int, default=480, help="how many programs to generate")
    parser.add_argument("--jobs", type=int, default=2, help="checks to run at a time")
    options = parser.parse_args()
    native.require_tools()
    seed, digest = str(options.seed), native.Translator(translator.__name__).hash
    print(f"seed {seed}, translator {digest}", flush=True)
    forms = sizing()
    print(f"size routines {forms}", flush=True)
    failed = forms["evals"] != "closed"
    if failed:
        print("FAIL: evals must compute its size in constant time")
    checks = [(COMPILER, "--seed", seed), (FUNCTIONS, "--seed", seed), (PROGRAMS, "--seed", seed),
              (CONTRACTS, "--seed", seed), *(
        (module, "--unseen", path, "--translator", digest, "--seed", seed) for module, path in UNSEEN)]
    with ThreadPoolExecutor(options.jobs) as pool:
        failed |= any(list(pool.map(run, checks)))
    failed |= bool(run(("tests.native_functions_fuzz", seed, str(options.programs))))
    failed |= bool(run(("tests.native_functions_fuzz", seed, str(options.programs // 2), "--module", OPEN)))
    if failed:
        raise SystemExit("native checks FAILED")
    print("native checks passed")


if __name__ == "__main__":
    sys.exit(main())
