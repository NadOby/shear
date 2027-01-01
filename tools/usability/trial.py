"""Let a local model write SHEAR programs with only the help and the errors of the command.

    python3 -B -m tools.usability.trial --model NAME [--task TASK ...] [--attempts N] [--out DIR]

The model gets the page of ``python3 -m shear --language`` and a task. Its program goes through ``--check`` and
then through the cases of the task. What the command says goes back to the model, for a few attempts. Each
question stands on its own, with the last program and what was wrong, so that it fits into a small context.

Needs ollama at OLLAMA_HOST, or localhost:11434. Writes one line of JSON for each attempt to DIR/attempts.jsonl, and
the programs beside it. Prints a table.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .tasks import FAILS, REFUSED, TASKS, Task

ROOT = Path(__file__).resolve().parents[2]
SECONDS = 20  # for one run of the command: a program of a model may never end
OUTPUT = 1500  # characters of a message that the model gets, as many errors rarely help more than a few
BLOCK = re.compile(r"```[^\n]*\n(.*?)(?:```|\Z)", re.S)
STATUS = {1: REFUSED, 3: FAILS}


def shear(*arguments: str) -> tuple[int | None, str]:
    """The exit status of the command, or None if it took too long, and what it printed."""

    try:
        done = subprocess.run([sys.executable, "-B", "-m", "shear", *arguments], capture_output=True, text=True,
                              timeout=SECONDS, cwd=ROOT)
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
        parts.append(f"# Your last program\n\n```\n{program}```\n\n# What is wrong with it\n\n{said}\n\nCorrect it.")

    parts.append("Answer with the whole SHEAR program in one block between ``` and ```, and nothing else.")
    return "\n\n".join(parts)


def program_in(answer: str) -> str:
    """The program in an answer: its longest block, or all of it if it has none."""

    answer = re.sub(r"<think>.*?(</think>|\Z)", "", answer, flags=re.S)
    return max(BLOCK.findall(answer), key=len, default=answer).strip("\n") + "\n"


def judge(task: Task, path: Path) -> tuple[str, str]:
    """How far a program gets: "text", "contract", "case" or "right", and what the model is told."""

    shown = path.name
    status, said = shear("--check", str(path))
    said = said.replace(str(path), shown)

    if status is None:
        return "slow", f"The check of the program: {said}"

    if status != 0:
        return ("text" if status == 2 else "contract"), said[:OUTPUT]

    for at, (arguments, wanted) in enumerate(task.cases):
        status, said = shear(str(path), task.function, *arguments)
        said = said.replace(str(path), shown)

        if (said if status == 0 else STATUS.get(status)) == wanted:
            continue

        text = said if said else "nothing"
        # A hidden case stays hidden: who knows it could write a program for the cases only.
        if at and status == 0:
            return "case", "The example is right, but for other arguments the result is wrong. Read the task again."

        where = call_text(task, arguments) if at == 0 else "A call with other arguments"
        return "case", f"{where} should give {wanted}, but it gives: {text}"[:OUTPUT]

    return "right", ""


def ask(model: str, text: str, host: str, seconds: int) -> dict:
    """One answer of ollama, with its counts."""

    body = {"model": model, "stream": False, "prompt": text,
            "options": {"temperature": 0.2, "seed": 373, "num_ctx": 8192, "num_predict": 1200}}
    request = urllib.request.Request(f"{host}/api/generate", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=seconds) as reply:
            return json.load(reply)
    except OSError as error:  # no server, no such model, or no answer in time: the next question would fail too
        detail = error.read().decode(errors="replace") if isinstance(error, urllib.error.HTTPError) else error
        raise SystemExit(f"ollama at {host} gave no answer: {detail}") from None


def trial(task: Task, attempts: int, out: Path, answer, language: str) -> list[dict]:
    """The attempts of one model at one task. ``answer`` takes a question and gives the reply of ollama."""

    found: list[dict] = []
    program = said = None

    for attempt in range(1, attempts + 1):
        began = time.monotonic()
        reply = answer(question(task, program, said, language))
        new = program_in(reply["response"])
        path = out / f"{task.name}_{attempt}.sr"
        path.write_text(new, encoding="utf-8")
        reached, message = judge(task, path)
        found.append({
            "task": task.name, "size": task.size, "attempt": attempt, "reached": reached, "said": message,
            "same_program": new == program, "same_message": message == said,
            "tokens_in": reply.get("prompt_eval_count"), "tokens_out": reply.get("eval_count"),
            "seconds": round(time.monotonic() - began, 1)})
        program, said = new, message

        if reached == "right":
            break

    return found


def table(model: str, tasks: list[list[dict]]) -> str:
    """One line for each task, in Markdown."""

    lines = [f"### {model}", "", "| Task | Attempts | Reached | Seconds |", "| --- | --- | --- | --- |"]

    for one in tasks:
        reached = " → ".join(attempt["reached"] for attempt in one)
        lines.append(f"| {one[0]['task']} | {len(one)} | {reached} | {sum(attempt['seconds'] for attempt in one):.0f} |")

    right = sum(one[-1]["reached"] == "right" for one in tasks)
    first = sum(one[0]["reached"] == "right" for one in tasks)
    return "\n".join([*lines, "", f"{right} of {len(tasks)} right, {first} of them at the first attempt."])


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--model", required=True)
    parser.add_argument("--task", nargs="*", choices=[*TASKS], default=[name for name, one in TASKS.items() if one.size == "small"])
    parser.add_argument("--attempts", type=int, default=4)
    parser.add_argument("--seconds", type=int, default=900, help="for one answer of the model")
    parser.add_argument("--out", type=Path, default=ROOT / ".local" / "usability")
    options = parser.parse_args(arguments)
    host = os.environ.get("OLLAMA_HOST", "localhost:11434")
    host = host if host.startswith("http") else f"http://{host}"
    out = (options.out / re.sub(r"[^\w.-]", "_", options.model)).resolve()
    out.mkdir(parents=True, exist_ok=True)
    language = shear("--language")[1]
    found = []

    with (out / "attempts.jsonl").open("a", encoding="utf-8") as log:
        for name in options.task:
            attempts = trial(TASKS[name], options.attempts, out,
                             lambda text: ask(options.model, text, host, options.seconds), language)
            found.append(attempts)
            log.writelines(json.dumps({"model": options.model, **one}, ensure_ascii=False) + "\n" for one in attempts)
            log.flush()
            print(f"{name}: {' → '.join(one['reached'] for one in attempts)}", file=sys.stderr, flush=True)

    print(table(options.model, found))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
