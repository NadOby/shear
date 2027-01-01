"""Run a check as its own process and report it in one line, with its output if it fails."""
import shlex
import subprocess
import sys
import time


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
