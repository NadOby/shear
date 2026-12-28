"""Run one timer tick, holding the loop lock through worker and helper runs."""

from collections import deque
from datetime import datetime
import fcntl
import json
import re
import signal
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

from paths import CODE, DATA, ROOT


COMPLETE = "Development hold: Batch complete. No automatic follow-ups."
BERLIN = ZoneInfo("Europe/Berlin")
PAUSED = DATA / "paused"
RETRY = DATA / "retry-after"
HELPER = DATA / "helper-next"
CI = DATA / "ci-wait"
INCOMPLETE = DATA / "incomplete"
LIMIT = re.compile(
    r"^ERROR:.*(usage limit|insufficient_quota|out of credits|credits exhausted|rate limit)",
    re.I,
)


def berlin(epoch=None):
    return datetime.fromtimestamp(time.time() if epoch is None else epoch, BERLIN)


def append(name, message):
    with (DATA.parent / name).open("a") as stream:
        print(message, file=stream)


def note(message):
    append("ticket-progress.md", f"\n- {berlin():%F %R} Berlin — {message}")


def status(message):
    append("STATUS.md", message)


def nonempty(path):
    return path.is_file() and path.stat().st_size > 0


def script(name, *args, **kwargs):
    return subprocess.run(
        [sys.executable, "-B", CODE / f"{name}.py", *args],
        cwd=ROOT, text=True, **kwargs,
    )


def output(name, *args, **kwargs):
    return script(name, *args, stdout=subprocess.PIPE, check=True, **kwargs).stdout.rstrip("\n")


def flow(*args):
    script("flow", *args, check=True)


def head(*args):
    return subprocess.check_output(
        ["git", "rev-parse", *args, "HEAD"], cwd=ROOT, text=True
    ).strip()


def gate():
    result = script("gate", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return result.returncode == 0, result.stdout.rstrip("\n")


class TickInterrupted(Exception):
    """A termination signal requested a retry."""


class TickFinished(Exception):
    """Stop processing once a pause or retry has been recorded."""


def hold(message):
    PAUSED.touch()
    flow("blocked", message)
    note(message)
    status(f"Paused — {message}")
    raise TickFinished


def retry(message, delay=900, phase="backoff"):
    deadline = int(time.time()) + delay
    RETRY.write_text(f"{deadline}\n")
    flow(phase, message, str(deadline))
    note(message)
    status(f"Retry — {berlin(deadline):%F %R} Berlin. {message}")
    raise TickFinished


def check_limit(path, *, helper=False):
    with path.open(errors="replace") as stream:
        lines = stream if helper else deque(stream, maxlen=30)
        notice = None
        for line in lines:
            if LIMIT.search(line):
                notice = line
    if not notice:
        return
    if re.search("try again|usage limit|rate limit", notice, re.I):
        delay = int(output("limit_retry", input=notice.rstrip("\n") + "\n"))
        retry("Helper temporary limit." if helper else
              "Temporary usage limit. Resume the same work automatically.", delay)
    if helper:
        hold(f"Helper credits exhausted. See {path.name}")
    hold(f"Credits exhausted. See {path.relative_to(ROOT)}")


def run_helper(issue, kind, sha, report):
    INCOMPLETE.write_text("")
    if kind == "CI_WAIT":
        CI.write_text(f"{issue} {sha}\n")
        HELPER.write_text("")
        retry("CI tests pending. Script check next.", 120, "ci_wait")
    if head() != sha:
        note("Helper request is for another revision. Reconcile checkout first.")
        HELPER.write_text(
            f"Requested {kind} on {sha} differs from checkout. "
            "Reconcile committed work before re-requesting.\n"
        )
        retry("Reconcile helper revision.", 120)

    role = kind.lower()
    flow(role, f"Read-only helper on {sha}")
    note(f"Scheduler starting read-only {role} on {sha} for #{issue}.")
    status(f"Next — Scheduler running {role} for #{issue} at {sha[:10]}.")
    log = report.with_suffix(".helper")
    prompt = report.read_text().partition("\n")[2].rstrip("\n")
    with log.open("w") as stream:
        result = script("routing", role, issue, prompt, stdout=stream, stderr=subprocess.STDOUT)
    match = re.search(r"^Evidence: (.*)$", log.read_text(errors="replace"), re.M)
    fields = match[1].split() if match else []
    evidence = fields[0] if fields else ""
    valid = re.fullmatch(r"[0-9-]+(review|design|routine)", evidence)
    if result.returncode:
        trace = DATA / f"{evidence}.log"
        if valid and trace.is_file():
            check_limit(trace, helper=True)
        retry(f"Helper failed. See {log.relative_to(ROOT)}.")
    findings = DATA / f"{evidence}.md"
    if not valid or not nonempty(findings):
        hold(f"Missing helper evidence for {sha}")
    message = (
        f"For #{issue} read {findings.relative_to(ROOT)}. Scheduler completed {role} on {sha}. "
        "Check findings and actual HEAD. Completion alone is never acceptance."
    )
    HELPER.write_text(message + "\n")
    flow("resume", message)
    note(message)
    status(f"Next — Resume #{issue} with {role} findings on the next timer tick.")


def incomplete(issue, report):
    key = f"{issue} {head()}"
    name = report.relative_to(ROOT)
    if int(output("flow", "incomplete", key)) >= 3:
        hold(f"Three incomplete exits on {key} without a handoff. Inspect {name}.")
    if INCOMPLETE.is_file() and INCOMPLETE.read_text().rstrip("\n") == key:
        if re.search(r"read.only (file.?system|git|mount)|git.*read.only|index[.]lock",
                     report.read_text(), re.I):
            hold(f"Git access unresolved after retry for #{issue}. Review approval "
                 f"evidence in {name.with_suffix('.log')} before resuming.")
        retry(f"Repeated incomplete exit for #{issue}. See {name}.", 300)
    INCOMPLETE.write_text(key + "\n")
    message = f"Incomplete #{issue}. Resume next tick from {name}."
    note(message)
    status(f"Next — {message}")


def finish(mode, scope, report):
    name = report.relative_to(ROOT)
    with report.open() as stream:
        first = stream.readline().rstrip("\n")
    if mode == "work":
        issue = str(json.loads(scope)["current"]["number"])
        handoff = output("handoff", name, issue)
        if first.startswith("ESCALATE"):
            sha = head()
            if first != f"ESCALATE {issue} {sha}":
                hold(f"Invalid escalation ticket or revision. See {name}.")
            try:
                request = output("flow", "request", issue, sha, name)
            except subprocess.CalledProcessError:
                hold(f"Technical escalation invalid or exhausted. See {name}.")
            note(f"{request} for #{issue}. Evidence in {name}.")
            return
        if handoff:
            kind, sha = handoff.split()
            return run_helper(issue, kind, sha, report)

    if first.startswith("DECISION"):
        hold(f"Owner input required. See {name}")
    if mode == "select":
        with report.with_suffix(".log").open("a") as stream:
            try:
                number = output("promote", stderr=stream)
            except subprocess.CalledProcessError:
                retry(f"Selection pending. Check {name.with_suffix('.log')}.")
        flow("ready", f"Selected #{number}")
        note(f"Validated #{number}. Start next tick.")
        return

    ok, following = gate()
    if ok:
        flow("ready", "Recheck scope")
        if following == scope:
            incomplete(issue, report)
    elif following == COMPLETE:
        HELPER.write_text("")
        flow("complete", "Select next ticket")
        note("Ticket completed. Automatic selection next tick.")
        status("Next — Automatic ticket selection in about 30 seconds.")
    else:
        retry(f"Recheck gate. {following}")


def prepare(base, ok, scope):
    if ok:
        if not script("ci_wait", input=scope + "\n").returncode:
            retry("CI tests pending. Script check only.", 120, "ci_wait")
        CI.write_text("")
        extra = HELPER.read_text().rstrip("\n") if nonempty(HELPER) else ""
        task = (CODE / "task.txt").read_text().rstrip("\n")
        return "work", f"{task}\n{extra}\n\nScheduled scope\n{scope}"
    if scope != COMPLETE:
        if "returned non-zero" in scope or "timed out" in scope:
            retry("Ticket lookup failed. Check GitHub.")
        hold(f"Decision needed on scope or checkout. {scope}")
    candidate = DATA / "candidate.json"
    if candidate.exists():
        candidate.replace(base.with_suffix(".previous"))
    task = (CODE / "select.txt").read_text().rstrip("\n")
    (DATA.parent / "STATUS.md").write_text(
        f"# SHEAR · Selecting next ticket\nUpdated {berlin():%F %R} Berlin\n"
        "Goal — Choose the next useful step toward native self-hosting.\n"
        "Next — Validate scope, then launch the worker automatically.\n"
    )
    return "select", task


def tick(base):
    ok, scope = gate()
    mode, task = prepare(base, ok, scope)
    if PAUSED.exists():
        return
    log = base.relative_to(ROOT)
    try:
        launch = output("flow", "start", log, mode, input=scope + "\n")
    except subprocess.CalledProcessError:
        hold("Model routing configuration invalid.")
    model, separator, extra = launch.partition("\n")
    task += separator + extra
    note(f"Run {base.name} on {head('--short')}. Mode {mode}. Requested {model}.")
    command = ["codex", "exec", "--model", model, "--approve-for-me", "--ephemeral",
               "-o", f"{log}.md", task]
    trace = base.with_suffix(".log")
    with trace.open("w") as stream:
        try:
            rc = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT).returncode
        except OSError as error:
            print(error, file=stream)
            rc = 127
    if rc < 0:
        rc = 128 - rc
    verified = not script("routing", "finish", log, str(rc)).returncode
    note(f"Run {base.name} exited {rc}. Verified launch: {'yes' if verified else 'no'}. "
         f"See {log}.md and {log}.log.")
    if PAUSED.exists():
        return
    report = base.with_suffix(".md")
    if rc or not nonempty(report):
        check_limit(trace)
        retry(f"Worker interrupted. Check {log}.log.")
    if not verified:
        hold(f"Model mismatch or absent evidence. Check {log}.log.")
    flow("verified")
    finish(mode, scope, report)


def main():
    (DATA / "audit").mkdir(parents=True, exist_ok=True)
    with (DATA / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        if PAUSED.exists() or (RETRY.is_file() and time.time() < int(RETRY.read_text())):
            return 0
        base = DATA / berlin().strftime("%Y%m%d-%H%M%S-%f")

        def interrupt(signum, frame):
            raise TickInterrupted

        previous = {sig: signal.signal(sig, interrupt) for sig in (signal.SIGTERM, signal.SIGINT)}
        try:
            try:
                tick(base)
            except TickInterrupted:
                retry(f"Interrupted. Resume from {base.relative_to(ROOT)}.log.")
        except TickFinished:
            pass
        finally:
            for sig, handler in previous.items():
                signal.signal(sig, handler)
    return 0


if __name__ == "__main__":
    sys.exit(main())
