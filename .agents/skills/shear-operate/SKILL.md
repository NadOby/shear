---
name: shear-operate
description: Transfer SHEAR work between agents, inspect progress or run one supervised scheduler step.
---

## Overview

This skill helps an operator move work between environments while keeping one coordinator in charge. It separates the recorded progress of a worker from the evidence needed to publish a change.

## Status and model selection

Read docs/development_skills.md before configuring an adapter. Use
`python3 shear_dev.py operate status` for the latest portable result.
Inspect `python3 shear_dev.py operate roles` and add `--resolve` to check
local bindings in `.shear-dev/models.json`. Omit `--model` to use them.
For an interactive session follow shear-coordinate directly. Map roles
to available models by capability and cost. Keep approval, secrets and
execution policy local. Do not start a second coordinator.

## Running a supervised step

For automation run one tick with an explicitly chosen trusted adapter.

```sh
python3 shear_dev.py operate brief review
python3 shear_dev.py operate step routine --model MODEL --adapter /absolute/path
```

Replace both placeholders with locally configured values.
Record only observed model metadata. A completed step does not prove CI
or acceptance. Keep independent review separate from implementation.
Check the recorded next action, wait deadline and blockers.

## Transferring ownership

Transfer the tracked checkpoint and independently verify the live SHA before resuming.
Avoid logging sensitive prompts or payloads. Stop the old scheduler before
moving ownership. Do not carry approval or credential state between hosts.

## When to Apply

- Checking the latest recorded action and retry deadline.
- Moving a task to another machine or agent.
- Starting one authorized adapter step or recovering from a hold.

## Resources

- `roles.json` — Shared capability tiers for each role.
- `scripts/run.py` — Status, role briefs and single-step execution.
- See `docs/development_skills.md` for the adapter protocol. Local progress records are in `.shear-dev/events.jsonl` when the portable adapter is in use.
