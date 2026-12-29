# SHEAR development loop

Run `tools/loop/observe` from the repository root. The read-only dashboard
uses Python 3.14 and curses. Press 1 for live processes and logs, 2 for
model history, 3 for transitions and 4 for help. Tab cycles logs. Space
freezes the displayed log. Enter inspects a history row. Press q to exit.

```sh
tools/loop/observe --brief
tools/loop/observe --once
tools/loop/observe --models
tools/loop/observe --models --limit 10
tools/loop/observe --raw --limit 10
python3 -m unittest discover -s tools/loop
```

Open means no recorded exit. Match confirms launch evidence only.
Totals exclude unknown token counts. Printed model reports exit nonzero
for missing, incomplete or failed launch evidence.

## Claude Code sessions

The console also reads the transcripts Claude Code keeps for this checkout
under `~/.claude/projects` or `CLAUDE_CONFIG_DIR`. It needs no hooks or
scheduler and never writes there. Models lists each subagent and splits the
main session by issue branch and model. Tokens exclude cached input. Context
is the largest single request. Live follows the newest transcript, showing
replies and a one-line tool summary with its description, path or up to 200
characters of the command. Prompts, thinking and tool output are omitted. `--raw` covers Codex
launches only.

Start a subagent description with `GH-<n>` and its role, for example
`GH-272 review observer change`. Roles are select, routine, complex,
design, review and publish. Other descriptions appear as agent under the
issue of the current branch. A transcript that ends mid-turn stays Open
because an interrupted subagent leaves no exit record. It counts as running
only if written in the last 20 minutes. Match means the model agreed with
the request and the agent finished. It is not a review result. Mismatch
includes a model Claude Code substituted at launch.

## Optional Linux scheduler

Use only in a trusted checkout authorized for autonomous work including
ticket creation, pushes and publication. The Codex adapter runs with
`--approve-for-me`. Check Git, gh and codex on the service PATH and
authenticate them separately. Use the role bindings in
[development skills](../../docs/development_skills.md). Keep
`.shear-dev/models.json` local. The console works without it.

The scheduler requires a pinned `.local/loop/batch.json`. To start from
scratch on main, use the [selection instructions](select.txt) to prepare
`.local/loop/candidate.json` and run `python3 tools/loop/promote.py`.
This validates live GitHub issue content and local decision quotes.
A missing or invalid batch pauses work.

Run `tools/loop/observe --tick` for one authorized tick. For continuous
operation use a user systemd oneshot service named shear-development
with WorkingDirectory set to the absolute checkout and ExecStart set to
the absolute observe executable followed by --tick. Set TimeoutStartSec
to 90min and pair with shear-development.timer using OnActiveSec=20s
and OnUnitInactiveSec=30s. Use one timer. For branch isolation install
the reviewed tools/loop directory as .local/toolkit at the same depth
and point the unit there. Refresh that copy only after review.

The timer skips a held lock, future retry-after or paused marker.
Inspect state.json and transitions.jsonl under .local/loop. Touch paused
there to prevent new runs. Resolve the cause before removing the marker.
CI waits recheck without a worker. Temporary quotas retry at reset.
Technical escalation requires a verified ticket and revision plus the
evidence in task.txt. Each stronger role gets one verified turn per
ticket. Independent review remains mandatory. Logs and machine settings
are private and outside version control.
