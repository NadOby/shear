"""Portable entry points for the repository's Agent Skills."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
SKILLS = ROOT / ".agents" / "skills"
COMMANDS = ("coordinate", "verify", "review", "operate")


def main(args):
    if not args or args[0] in ("-h", "--help"):
        print("python3 shear_dev.py {" + ",".join(COMMANDS) + "} --help")
        return 0
    if args[0] not in COMMANDS:
        print("Unknown task. See python3 shear_dev.py --help", file=sys.stderr)
        return 2
    script = SKILLS / ("shear-" + args[0]) / "scripts" / "run.py"
    return subprocess.call([sys.executable, "-B", str(script), *args[1:]], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
