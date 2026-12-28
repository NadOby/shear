"""Cheap read-only selection before launching a development worker."""
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys

from paths import DATA, ROOT


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def live_issue(number):
    result = subprocess.run(
        ["gh", "api", f"repos/NadOby/shear/issues/{number}"],
        check=True, capture_output=True, text=True, timeout=30)
    issue = json.loads(result.stdout)
    require("pull_request" not in issue and issue["number"] == number,
            "Expected an issue, not a PR")
    return issue


def scope_digest(issue):
    return hashlib.sha256((issue.get("body") or "").encode()).hexdigest()


def select(batch, lookup=live_issue, root=ROOT, branch="main"):
    for field in ("goal", "exclude", "stop"):
        require(isinstance(batch[field], str) and batch[field].strip(),
                f"Missing batch {field}")
    decisions = batch["decisions"]
    require(isinstance(decisions, list) and decisions, "Missing decision evidence")
    require(any(d["path"] == "docs/roadmap.md" for d in decisions),
            "Check the governing roadmap decision")
    for d in decisions:
        path = (root / d["path"]).resolve()
        require(path.is_relative_to(root / "docs") and path.suffix == ".md",
                "Decision evidence must be repository documentation")
        quote = " ".join(d["quote"].split())
        require(len(quote) >= 30 and quote in " ".join(path.read_text().split()),
                f"Reassess changed or missing decision in {path.name}")
    tickets = batch["tickets"]
    require(isinstance(tickets, list) and tickets, "No scheduled tickets")
    seen = set()
    for item in tickets:
        n = item["number"]
        require(type(n) is int and n > 0 and n not in seen, "Invalid ticket sequence")
        seen.add(n)
        require(item["title"].strip() and item["witness"].strip(), "Missing title or witness")
    require(branch, "Detached checkout. Verify the active worker and revision")
    current = re.match(r"^task/(\d+)(?:-|$)", branch)
    require(branch == "main" or (current and int(current[1]) in seen),
            f"Checkout {branch} is outside this batch")
    completed = set()
    for item in tickets:
        issue = lookup(item["number"])
        require(issue["title"] == item["title"], "Issue title changed, reassess scope")
        require(scope_digest(issue) == item["body_sha256"], "Issue scope changed, recheck the batch")
        if issue["state"] == "closed":
            require(issue.get("state_reason") == "completed",
                    "Closed without completion, reassess dependencies")
            completed.add(item["number"])
            continue
        require(issue["state"] == "open", "Unknown issue state")
        require(not current or int(current[1]) in completed | {item["number"]},
                "Checkout belongs to a later ticket")
        return {key: batch[key] for key in ("goal", "exclude", "stop", "decisions")} | {"current": item}
    raise ValueError("Batch complete. No automatic follow-ups.")


if __name__ == "__main__":
    try:
        batch = json.loads((DATA / "batch.json").read_text())
        branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=ROOT, text=True).strip()
        print(json.dumps(select(batch, branch=branch)))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as exc:
        print(f"Development hold: {exc}")
        sys.exit(1)
