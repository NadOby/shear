"""Repository status and read-only GitHub scope checks."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


def command(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          text=True, timeout=45).stdout.strip()


def digest(issue, number):
    if (number <= 0 or issue["number"] != number or "pull_request" in issue
            or issue["state"] != "open"):
        raise ValueError("Expected the selected open issue")
    fields = [number, issue["title"], issue["body"] or ""]
    return hashlib.sha256(json.dumps(fields, separators=(",", ":")).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    tasks = parser.add_subparsers(dest="action", required=True)
    tasks.add_parser("status", help="local only, usable in a source archive")
    tasks.add_parser("queue", help="list live PRs and issues")
    pin = tasks.add_parser("pin", help="fingerprint issue number, title and body")
    pin.add_argument("number", type=int)
    pin.add_argument("--expect")
    args = parser.parse_args()
    if args.action == "status":
        print("Python", sys.version.split()[0], "· reference requires 3.14")
        print("Available:", *[x for x in ("git", "gh", "llvm-as", "opt", "llc", "clang")
                              if shutil.which(x)])
        if Path(".git").exists() and shutil.which("git"):
            print(command("git", "status", "-sb"))
            print(command("git", "log", "-1", "--oneline"))
            print(command("git", "worktree", "list"))
        else:
            print("Source snapshot. Revision and live queue unverified.")
        print("Resume from handoff.md and docs/roadmap_active.md")
    elif args.action == "queue":
        for kind in ("pr", "issue"):
            print(command("gh", kind, "list", "--repo", "NadOby/shear", "--limit", "40"))
    else:
        issue = json.loads(command("gh", "api", f"repos/NadOby/shear/issues/{args.number}"))
        observed = digest(issue, args.number)
        if args.expect is not None and observed != args.expect:
            raise ValueError("Scope changed. Review the live issue again.")
        print(observed)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, KeyError, ValueError) as error:
        sys.exit(str(error))
