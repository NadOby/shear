"""Let a local model write SHEAR programs with only the help and the errors of the command.

    python3 -B -m tools.usability.trial --model NAME [--task TASK ...] [--attempts N] [--times N] [--more FILE]
                                         [--out DIR]

The model gets the page of ``python3 -m shear --language`` and a task. Its program goes through ``--check`` and
then through the cases of the task. What the command says goes back to the model, for a few attempts. Each
question stands on its own, with the last program and what was wrong, so that it fits into a small context.

Needs ollama at OLLAMA_HOST, or localhost:11434. Each run has a directory of its own, with one line of JSON for each
attempt in attempts.jsonl, written at once, and each answer and program beside it. Prints a table.

An attempt reaches, from worst to best:

    no answer   ollama did not answer in time, or not at all. The next task begins.
    cut         the answer reached the limit of its length, and is not right.
    none        the answer holds no program.
    text        the text of the program is wrong.
    contract    its contracts are refused.
    crash       the command itself broke, or needed too much memory.
    slow        the check or the shown case did not end.
    case        a case gives something else.
    right       all cases are right.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import re
import resource
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path

from .tasks import FAILS, REFUSED, TASKS, Task

ROOT = Path(__file__).resolve().parents[2]
SECONDS = 20  # for one run of the command: a program of a model may never end
MEMORY = 2 << 30  # bytes for one run of the command: a list that doubles fills any computer within seconds
OUTPUT = 1500  # characters of a message that the model gets, as many errors rarely help more than a few
SHOWN = "program.sr"  # the same name for each attempt, so that the same message is the same text
BLOCK = re.compile(r"^[ \t]*```[^\n]*\n(.*?)(?:```|\Z)", re.S | re.M)
BEGIN = re.compile(r"^[ \t]*(?:fn|record|type|cell|def|function|func)\b", re.M)  # also of other languages: they get a hint
NAME = re.compile(r"^(?:fn|record|type) +(\w+)", re.M)
PLACE = re.compile(r"line \d+, column \d+")
STATUS = {1: REFUSED, 3: FAILS}
# Each answer has a seed of its own and some chance, because a model that sees its own program often copies it, also if
# the hint is exact: in the first trial, with one seed and a temperature of 0.2, 29 of 39 answers after a message were
# copies. A seed does not repeat an answer on another computer. So a task runs several times, and only the sum counts.
# The page, a program and a
# message are about 2,500 tokens and the longest right answer about 600, so both limits leave room, also for a
# moderate task. A larger context needs more memory and time.
OPTIONS = {"num_ctx": 8192, "num_predict": 2000}


def chance(time_: int, attempt: int) -> dict:
    return {**OPTIONS, "seed": 1000 * time_ + attempt, "temperature": 0.7}


class NoAnswer(Exception):
    """ollama cannot be reached, does not have the model, or needs too long."""


def shear(*arguments: str) -> tuple[int | None, str]:
    """The exit status of the command, or None if it took too long, and what it printed."""

    try:
        done = subprocess.run([sys.executable, "-B", "-m", "shear", *arguments], capture_output=True, text=True,
                              timeout=SECONDS, cwd=ROOT,
                              preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY)))
    except subprocess.TimeoutExpired:
        return None, f"it did not end within {SECONDS} seconds"
    return done.returncode, (done.stdout + done.stderr).strip()


def call_text(task: Task, arguments: tuple[str, ...]) -> str:
    return f"{task.function}({', '.join(arguments)})"


def question(task: Task, program: str | None, said: str | None, language: str) -> str:
    """What the model is asked: the language, the task, and what was wrong with its last program."""

    arguments, result = task.cases[0]
    parts = [language, f"# Task\n\n{task.text}\nExample: {call_text(task, arguments)} gives {result}."]

    if program is not None:
        parts.append(f"# Your last program\n\n```\n{program}```\n\n# What is wrong with it\n\n{said}\n\n"
                     "The same program would fail again. Change what is wrong, also if it needs another way to write it.")

    parts.append("Answer with the whole SHEAR program in one block between ``` and ```, and nothing else.")
    return "\n\n".join(parts)


def program_in(answer: str) -> str:
    """The program in an answer, or "" if it has none.

    Blocks that declare different names are parts of one program. If a name comes twice, they are versions of it, and the
    longest counts. Without a block the whole answer is the program, if a line of it begins like one.
    """

    answer = answer.rpartition("</think>")[2].partition("<think>")[0]
    found = [textwrap.dedent(block) for block in BLOCK.findall(answer)] or [answer if BEGIN.search(answer) else ""]
    blocks = [block for block in found if NAME.search(block)] or found
    names = [name for block in blocks for name in NAME.findall(block)]
    text = "\n".join(blocks) if len(names) == len({*names}) else max(blocks, key=len)
    return text.strip("\n") + "\n" if text.strip() else ""


def judge(task: Task, path: Path) -> tuple[str, str, str]:
    """How far a program gets, what the model is told, and what the command said, which may name a hidden case."""

    def said_by(*arguments: str) -> tuple[int | None, str]:
        status, said = shear(*arguments)
        return status, said.replace(str(path), SHOWN)

    def crashed(said: str) -> bool:
        return "Traceback (most recent call last)" in said or "MemoryError" in said

    broke = "The command broke, or the program needs too much memory."
    status, said = said_by("--check", str(path))

    if status is None:
        return "slow", f"The check of the program: {said}", said

    if status < 0 or crashed(said):
        return "crash", broke, said

    if status != 0:
        return ("text" if status == 2 else "contract"), said[:OUTPUT], said

    for at, (arguments, wanted) in enumerate(task.cases):
        status, said = said_by(str(path), task.function, *arguments)
        broken = status is not None and (status < 0 or crashed(said))

        if not broken and (said if status == 0 else STATUS.get(status)) == wanted:
            continue

        where = call_text(task, arguments)
        full = f"{where} should give {wanted}, but it gives: {said or 'nothing'}"
        reached = "crash" if broken else "slow" if status is None and at == 0 else "case"

        if at == 0:
            return reached, f"{where}: {broke}" if broken else full[:OUTPUT], full

        # A hidden case stays hidden, as who knows it could write a program for the cases only. So the model hears
        # neither the arguments nor the result, and no message of the command, which often names them.
        how = ("the command breaks, or needs too much memory" if broken else "the call does not end" if status is None
               else "the result is wrong" if status == 0 else "the call fails")
        return reached, f"The example is right, but for other arguments {how}. Read the task again.", full

    return "right", "", ""


def fetch(url: str, seconds: int, body: dict | None = None) -> dict:
    request = urllib.request.Request(url, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=seconds) as reply:
            return json.load(reply)
    except (OSError, ValueError, HTTPException) as error:
        detail = error.read().decode(errors="replace") if isinstance(error, urllib.error.HTTPError) else error
        raise NoAnswer(f"ollama at {url} gave no answer: {detail}") from None


def ask(model: str, text: str, time_: int, attempt: int, host: str, seconds: int) -> dict:
    """One answer of ollama, with its counts."""

    return fetch(f"{host}/api/generate", seconds, {"model": model, "stream": False, "prompt": text,
                                                     "options": chance(time_, attempt)})


def about(model: str, host: str) -> dict:
    """Which ollama and which version of the model it is, as the same name can get another model later."""

    models = fetch(f"{host}/api/tags", 30)["models"]
    digest = next((one["digest"][:12] for one in models if one["name"] in (model, f"{model}:latest")), None)
    return {"model": model, "digest": digest, "ollama": fetch(f"{host}/api/version", 30)["version"]}


def trial(task: Task, attempts: int, out: Path, answer, language: str, record=lambda one: None,
          time_: int = 1) -> list[dict]:
    """The attempts of one model at one task, for the first or a later ``time_``.

    ``answer`` takes a question, the time and the number of the attempt, and gives the reply of ollama. ``record`` gets each attempt as soon as it is over.
    """

    found: list[dict] = []
    program = said = None

    for attempt in range(1, attempts + 1):
        began = time.monotonic()
        one = {"task": task.name, "size": task.size, "time": time_, "attempt": attempt}
        found.append(one)

        try:
            reply = answer(question(task, program, said, language), time_, attempt)
        except NoAnswer as error:
            one.update(reached="no answer", said="", full=str(error), seconds=round(time.monotonic() - began, 1))
            record(one)
            break

        answered = time.monotonic()
        new = program_in(reply["response"])
        path = out / f"{task.name}_{time_}_{attempt}.sr"
        path.write_text(new, encoding="utf-8")
        path.with_suffix(".txt").write_text(reply["response"], encoding="utf-8")
        reached, message, full = judge(task, path) if new else ("none", "Your answer holds no program.", "")

        if reply.get("done_reason") == "length" and reached != "right":
            reached, message = "cut", "Your answer was too long and was cut off. Answer with the program only."

        # The same problem can move to another line, so the place does not count.
        same = said is not None and PLACE.sub("", message) == PLACE.sub("", said)
        one.update(reached=reached, said=message, full=full, same_program=new == program, same_message=same,
                   tokens_in=reply.get("prompt_eval_count"), tokens_out=reply.get("eval_count"),
                   thinking=len(reply.get("thinking") or ""), seconds=round(answered - began, 1))
        record(one)
        program, said = new, message

        if reached == "right":
            break

    return found


def table(model: str, tasks: list[list[dict]]) -> str:
    """One line for each task, in Markdown."""

    lines = [f"### {model}", "", "| Task | Attempts | Reached | Seconds |", "| --- | --- | --- | --- |"]
    later = [one for attempts in tasks for one in attempts[1:] if "same_program" in one]

    for one in tasks:
        reached = " → ".join(attempt["reached"] for attempt in one)
        lines.append(f"| {one[0]['task']} | {len(one)} | {reached} | {sum(attempt['seconds'] for attempt in one):.0f} |")

    right = sum(one[-1]["reached"] == "right" for one in tasks)
    first = sum(one[0]["reached"] == "right" for one in tasks)
    return "\n".join([*lines, "", f"{right} of {len(tasks)} right, {first} of them at the first attempt. "
                      f"{sum(one['same_program'] for one in later)} of {len(later)} later answers were copies."])


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--task", nargs="+", choices=[*TASKS], default=[name for name, one in TASKS.items() if one.size == "small"])
    parser.add_argument("--attempts", type=int, default=4, help="one without a message, and some to see if messages help")
    parser.add_argument("--times", type=int, default=1, help="how often to begin each task anew")
    parser.add_argument("--more", type=Path, help="a file that the model gets after the page, such as tools/usability/examples.sr")
    parser.add_argument("--seconds", type=int, default=600, help="for one answer of the model")
    parser.add_argument("--out", type=Path, default=ROOT / ".local" / "usability")
    options = parser.parse_args(arguments)

    if min(options.attempts, options.times) < 1:
        parser.error("--attempts and --times must be 1 or more")

    host = os.environ.get("OLLAMA_HOST", "localhost:11434")
    host = host if host.startswith("http") else f"http://{host}"

    try:
        model = about(options.model, host)
    except NoAnswer as error:
        print(error, file=sys.stderr)
        return 1

    out = (options.out / re.sub(r"[^\w.-]", "_", options.model) / time.strftime("%Y-%m-%d_%H%M%S")).resolve()
    out.mkdir(parents=True)
    language = shear("--language")[1]

    if options.more is not None:
        language += "\n\n" + options.more.read_text(encoding="utf-8")
    found = []

    with (out / "attempts.jsonl").open("w", encoding="utf-8") as log:
        def record(one: dict) -> None:
            log.write(json.dumps({**model, **one}, ensure_ascii=False) + "\n")
            log.flush()
            print(f"{one['task']} {one['time']}.{one['attempt']}: {one['reached']}, {one['seconds']:.0f} s", file=sys.stderr, flush=True)

        def answer(text: str, *which: int) -> dict:
            return ask(options.model, text, *which, host, options.seconds)

        # All tasks once, then all again: a run that is stopped has something about each.
        for time_, name in itertools.product(range(1, options.times + 1), options.task):
            found.append(trial(TASKS[name], options.attempts, out, answer, language, record, time_))

    print(table(f"{options.model} ({model['digest']}, ollama {model['ollama']})", found))
    return int(any(one[-1]["reached"] == "no answer" for one in found))


if __name__ == "__main__":
    raise SystemExit(main())
