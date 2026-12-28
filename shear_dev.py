"""Portable entry points for the repository's Agent Skills."""
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
SKILLS = ROOT / ".agents" / "skills"
COMMANDS = ("coordinate", "verify", "review", "operate")


def main(args):
    if not args or args[0] in ("-h", "--help"):
        print("python3 shear_dev.py {" + ",".join(COMMANDS) + "} --help")
        print("python3 shear_dev.py package OUTPUT_DIRECTORY")
        return 0
    if args[0] == "package":
        if len(args) != 2 or args[1] in ("-h", "--help"):
            print("python3 shear_dev.py package OUTPUT_DIRECTORY")
            return 0 if len(args) == 2 else 2
        target = Path(args[1])
        target.mkdir(parents=True, exist_ok=True)
        for task in COMMANDS:
            folder = SKILLS / ("shear-" + task)
            path = target / (folder.name + ".zip")
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                files = ["SKILL.md", "scripts/run.py"]
                if task == "operate":
                    files.append("roles.json")
                for relative in files:
                    archive.write(folder / relative, folder.name + "/" + relative)
            print(path)
        return 0
    if args[0] not in COMMANDS:
        print("Unknown task. See python3 shear_dev.py --help", file=sys.stderr)
        return 2
    script = SKILLS / ("shear-" + args[0]) / "scripts" / "run.py"
    return subprocess.call([sys.executable, "-B", str(script), *args[1:]], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
