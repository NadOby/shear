"""One portable adapter step with a progress record, lease and retry deadline."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

STATE = Path(".shear-dev")
ROLES = json.loads(Path(__file__).resolve().parents[1].joinpath("roles.json").read_text())
OUTCOMES = ("continue", "wait", "decision", "credits", "done")


def resolve(role, override=None):
    if override is not None:
        model = override
    else:
        path = STATE / "models.json"
        bindings = json.loads(path.read_text())
        if not isinstance(bindings, dict):
            raise ValueError(f"Expected a tier-to-model object in {path}")
        model = bindings.get(ROLES[role])
    if not isinstance(model, str) or not model.strip():
        raise ValueError(f"Missing model for {role} ({ROLES[role]})")
    return model.strip()


def brief(role):
    skill = {"review": "review", "publish": "review"}.get(role, "coordinate")
    return (f"Role {role}. Read AGENTS.md, handoff.md and "
            f".agents/skills/shear-{skill}/SKILL.md. "
            "Use the live issue and reviewed revision. Respect existing permissions. "
            "Limit work to this role. Never approve your own changes. "
            "Report issue, revision, outcome, summary and next action.")


def validate(result, role, model):
    if result["outcome"] not in OUTCOMES:
        raise ValueError("Unknown outcome")
    row = {"role": role, "requested": model, "outcome": result["outcome"]}
    for key in ("issue", "summary", "next", "revision"):
        value = result[key]
        if not isinstance(value, str) or not value.strip() or len(value) > 500:
            raise ValueError("Expected a short string for " + key)
        row[key] = value
    reported = result.get("reported_model")
    if reported is not None and (not isinstance(reported, str) or not reported.strip()):
        raise ValueError("Invalid reported model")
    row["reported"] = reported
    row["audit"] = ("unknown" if not reported else
                    "match" if reported == model else "mismatch")
    if row["outcome"] == "wait":
        delay = result["retry_seconds"]
        if type(delay) is not int or delay < 1:
            raise ValueError("Expected positive retry_seconds")
        row["retry_at"] = int(time.time()) + delay
    row["updated"] = datetime.now(timezone.utc).isoformat()
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("status")
    policy = commands.add_parser("roles", help="show tracked tiers or resolve local model IDs")
    policy.add_argument("--resolve", action="store_true")
    prompt = commands.add_parser("brief", help="print a handoff for an interactive agent")
    prompt.add_argument("role", choices=ROLES)
    tick = commands.add_parser("step", help="invoke a trusted local executable once")
    tick.add_argument("role", choices=ROLES)
    tick.add_argument("--model", help="explicit override of the local tier binding")
    tick.add_argument("--adapter", required=True, type=Path)
    tick.add_argument("--resume", action="store_true", help="acknowledge a resolved hold")
    args = parser.parse_args()
    if args.action == "roles":
        roles = {role: resolve(role) for role in ROLES} if args.resolve else ROLES
        print(json.dumps(roles, indent=2))
        return
    if args.action == "brief":
        print(brief(args.role))
        return
    log = STATE / "events.jsonl"
    if args.action == "status":
        if (STATE / "active").exists():
            print("Lease present. Check the owning worker before taking over.")
        print(last(log) or "No portable run recorded. See handoff.md.")
        return
    if not args.adapter.is_absolute():
        parser.error("Provide an absolute trusted adapter path")
    binding = "override" if args.model is not None else "local"
    args.model = resolve(args.role, args.model)
    STATE.mkdir(exist_ok=True)
    lease = STATE / "active"
    with lease.open("x") as handle:
        handle.write(args.role)
    try:
        previous = last(log)
        if previous:
            if previous.get("retry_at", 0) > time.time():
                sys.exit("Waiting for retry_at")
            if not args.resume and (previous["outcome"] in ("decision", "credits")
                                    or previous["audit"] == "mismatch"):
                sys.exit("Resolve the hold and use --resume")
        request = dict(role=args.role, model=args.model, previous=previous,
                       entry="handoff.md", brief=brief(args.role), version=1)
        run = subprocess.run([str(args.adapter)], input=json.dumps(request),
                             text=True, stdout=subprocess.PIPE, check=True)
        row = validate(json.loads(run.stdout), args.role, args.model)
        row["tier"] = ROLES[args.role]
        row["binding"] = binding
        with log.open("a") as out:
            print(json.dumps(row), file=out)
        print(json.dumps(row, indent=2))
        if row["audit"] == "mismatch":
            sys.exit("Model mismatch. Review the result before resuming.")
    finally:
        lease.unlink()


def last(log):
    if log.exists():
        with log.open() as source:
            line = None
            for line in source:
                pass
        if line:
            return json.loads(line)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
