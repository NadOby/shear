#!/usr/bin/env python3
"""Collect read-only SHEAR review evidence from Git and optionally GitHub."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit


def run(*command: str, capture: bool = False) -> str:
    result = subprocess.run(command, check=True, text=True, capture_output=capture)
    return result.stdout.strip() if capture else ""


def heading(label: str) -> None:
    print(f"\n{label}", flush=True)


def inspect_pr(number: int, head: str) -> None:
    fields = "url,headRefOid,reviewDecision,comments,reviews"
    pr = json.loads(run("gh", "pr", "view", str(number), "--json", fields, capture=True))
    heading("Hosted PR discussion and reviews")
    print(json.dumps(pr, indent=2), flush=True)
    if head != pr["headRefOid"]:
        raise ValueError(
            f"PR head {pr['headRefOid']} differs from local HEAD {head}. "
            "Hosted checks are unverified."
        )

    url = urlsplit(pr["url"])
    repository = "/".join(url.path.strip("/").split("/")[:2])
    endpoint = f"repos/{repository}"
    api = ("gh", "api", "--hostname", url.netloc, "--paginate")
    heading("Hosted inline review comments")
    run(*api, f"{endpoint}/pulls/{number}/comments")
    heading(f"Hosted check runs for {head} (no rows means no runs returned)")
    run(
        *api,
        f"{endpoint}/commits/{head}/check-runs?filter=latest",
        "--jq",
        ".check_runs[] | {name, status, conclusion, details_url}",
    )
    heading(f"Hosted commit statuses for {head} (no rows means no statuses returned)")
    run(
        *api,
        f"{endpoint}/commits/{head}/status",
        "--jq",
        ".statuses[] | {context, state, target_url}",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="task base commit or ref")
    parser.add_argument("--pr", type=int, help="GitHub pull request number")
    args = parser.parse_args()
    if args.pr is not None and args.pr < 1:
        parser.error("--pr must be a positive number")

    try:
        root = Path(run("git", "rev-parse", "--show-toplevel", capture=True))
        if root.resolve() != Path.cwd().resolve():
            raise ValueError("run this command from the repository root")
        base = run("git", "rev-parse", "--verify", "--end-of-options", f"{args.base}^{{commit}}", capture=True)
        head = run("git", "rev-parse", "--verify", "HEAD^{commit}", capture=True)
        heading(f"Local base {base}\nLocal HEAD {head}")
        run("git", "--no-optional-locks", "status", "--short", "--branch")
        heading("Committed diff from base to HEAD")
        run("git", "--no-pager", "diff", "--stat", base, head, "--")
        run("git", "--no-pager", "diff", "--check", base, head, "--")
        if args.pr is None:
            heading("Hosted evidence unavailable without --pr")
        else:
            inspect_pr(args.pr, head)
    except subprocess.CalledProcessError as error:
        print(error.stderr.strip() if error.stderr else str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
