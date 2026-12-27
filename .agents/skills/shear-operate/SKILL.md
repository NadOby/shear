---
name: shear-operate
description: Transfer SHEAR work between agents, check progress and model evidence, or run one supervised scheduler step through a local harness adapter.
---

Read docs/development_skills.md before configuring an adapter. Use
`python3 shear_dev.py operate status` for the latest portable result.
For an interactive session follow shear-coordinate directly. Map roles
to available models by capability and cost. Keep approval, secrets and
execution policy local. Do not start a second coordinator.

For automation run one tick with an explicitly chosen trusted adapter.
Record only observed model metadata. A completed step does not prove CI
or acceptance. Keep independent review separate from implementation.
Check the recorded next action, wait deadline and blockers. Transfer the
tracked checkpoint and independently verify the live SHA before resuming.
Avoid logging sensitive prompts or payloads. Stop the old scheduler before
moving ownership. Do not carry approval or credential state between hosts.
