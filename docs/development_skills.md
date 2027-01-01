# Portable SHEAR development

Start in the source root with Python 3.14. Read [AGENTS.md](../AGENTS.md)
and [handoff.md](../handoff.md). This checkout provides the procedures
and scripts. Your environment supplies a model, execution permissions
and, for online work, Git, an authenticated GitHub CLI and a remote.
See [native tools](experimental/GH-205.md) for LLVM experiments.

## Switching environments

Use the same revision and include hidden directories in a source copy.
Before switching, stop dispatch on the old host and let any current
writer finish. Check open PRs, record the branch, base, full HEAD,
working changes, pending checks, independent findings and next action.
Transfer uncommitted changes separately if needed. A source ZIP omits
Git history. Never copy credentials or assume prior approvals carry over.

| Environment | Entry |
| --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | Use the project skills in `.agents/skills` in a trusted checkout. |
| [Claude Code](https://code.claude.com/docs/en/skills) | Run `/shear-coordinate`. The relative link `.claude` points to `.agents`. |
| [Antigravity](https://antigravity.google/docs/skills/) | Open the repository as the workspace and request `shear-coordinate` from `.agents/skills`. |
| [OpenCode](https://opencode.ai/docs/skills/) | Load the project skill from its compatible skills directories. If both entries appear they lead to the same instructions. |
| Other harnesses or shell | Open the corresponding SKILL.md below and use the same commands. No skill loader is required. |

Start a fresh session with this request, replacing the issue when known.

> Read AGENTS.md and handoff.md. Use shear-coordinate to verify the
> current checkout, active worker and live ticket. Resume the next
> unfinished step within my permissions. Report evidence and blockers.

## One development cycle

1. [Coordinate](../.agents/skills/shear-coordinate/SKILL.md) with
   `python3 shear_dev.py coordinate status`. Compare the checkout with the
   checkpoint and run `python3 shear_dev.py coordinate queue` if online.
   Choose one milestone from the [active roadmap](roadmap_active.md).
   Read the issue and comments, including dependencies. Run
   `python3 shear_dev.py coordinate pin 209` with the selected number.
   Keep the returned digest and pass it with `--expect DIGEST` next time.
   This checks title and body only. Check comments and governing
   decisions separately. Local scheduler hashes may use a different format.
2. Follow [Plan and Execute](roadmap.md#workflow). Give a fresh worker
   only the scope, constraints, base, frozen files, witness and stop
   condition. Parallelize disjoint diagnostics or tests where useful.
   Keep one integrator. Never loosen acceptance to repair a failure.
3. [Verify](../.agents/skills/shear-verify/SKILL.md) the smallest witness
   and clean recovery. Run `python3 shear_dev.py verify docs` for a quick
   check, then the checks that the change affects
   ([testing](contributor_reference.md#testing)). CI runs the full suite. Preview with `--dry-run`. Isolate timing-sensitive
   tests. Reuse matching evidence. Missing history leaves goldens pending.
4. [Review](../.agents/skills/shear-review/SKILL.md) in a fresh independent
   context. Run `python3 shear_dev.py review BASE` with the actual base.
   Correct defects and repeat review. Follow the repository's commit,
   changelog and PR conventions. When authorized, publish and check
   `python3 shear_dev.py review BASE --pr NUMBER` on the exact head.
   A successful command means evidence was collected. Independently
   check that every CI job passed, also those that GitHub does not require,
   and unresolved feedback before any merge.
   Verify issue closure and update the checkpoint.
5. [Operate](../.agents/skills/shear-operate/SKILL.md) with a fresh
   session per role as needed. Run `python3 shear_dev.py operate brief review`
   for a starting prompt. Append the issue and exact revision. Record
   progress, next check time and limitations. Reassess the next milestone
   after closure when continuous development is authorized.

## Model selection

The [tracked policy](../.agents/skills/shear-operate/roles.json) assigns
roles to capability tiers. Run `python3 shear_dev.py operate roles` to
inspect it. Use economy for bounded implementation, coding for selection,
complex implementation and publication, and reasoning for design and
independent review. Poll CI with scripts. Record the reason when choosing
complex over routine. No tier grants permissions.

Create the ignored file `.shear-dev/models.json` in each working checkout,
replacing these examples with IDs available on that host.

```json
{"economy":"SMALL_MODEL","coding":"CODING_MODEL","reasoning":"STRONG_MODEL"}
```

Check the effective mapping with `python3 shear_dev.py operate roles --resolve`.
This checks configuration only. Validate availability through your host.
When moving machines, keep the policy and replace the bindings. A step
uses its local tier unless an explicit `--model` overrides it. Missing or
blank bindings fail before launch. The event records tier, binding source,
requested model and reported model. Keep unknown evidence visible.

## Optional automation boundary

Interactive use needs no adapter. For headless operation the host supplies
a trusted executable that runs one role and waits for it to finish.
Choose a lower-cost local model for routine implementation only if it costs neither quality nor speed,
a coding model for complex changes and selection, and a stronger
independent model for design and review. Use scripts for waiting and
checks. If no independent reviewer is available, leave review pending.

Run `python3 shear_dev.py operate step routine --model MODEL --adapter /absolute/path`
with an explicitly configured executable. The adapter receives one JSON
object on stdin with version 1, role, model, entry, brief and previous
record or null. Use the actual ticket and environment policy to scope the
prompt. Map role and model to the host's supported invocation. Capture
model evidence from the host, never from a model's self-description.
Write only a JSON object to stdout. For example

```json
{"issue":"209","revision":"example-sha","summary":"Waiting for CI","next":"Check reviewed head","outcome":"wait","retry_seconds":120,"reported_model":null}
```

Allowed outcomes are `continue`, `wait`, `decision`, `credits` and `done`.
A wait needs a positive retry interval. Decision, credit and model
mismatch holds require explicit resolution and `--resume`. Missing model
metadata stays unknown. A failed adapter exits nonzero. Inspect the
checkout before retrying because edits may already have occurred.
Use `python3 shear_dev.py operate status` for the latest record.
Keep records brief and free of private payloads. The ignored
`.shear-dev/events.jsonl` is local telemetry, never approval evidence.
The exclusive `.shear-dev/active` file protects cooperating steps in one
checkout only. After a crash verify no worker remains before clearing it.

On each timer tick check for another coordinator, pending CI, a retry
deadline or a hold before launching a model. On a usage reset wait until
the reported time plus a margin. Back off on transient errors. On a
completed ticket recheck closure and return to selection. Stop for owner
decisions or exhausted credits. Run only one scheduler. This repository
does not install a daemon, authenticate accounts, select a provider or
override host permissions. The existing Codex user service, dashboard,
model audit, compaction settings and usage-limit parser are host-specific.
A different unattended host needs its own scheduler and adapter.

## Maintenance

Keep instructions and helpers together under `.agents/skills`. Claude
shares the entire `.agents` directory through `.claude`. Changes through either
path affect the same files, including future settings. Keep secrets outside
the tree. If symlinks are disabled or an extractor
writes a text file, use the canonical directory or terminal commands.
For an independent Claude upload, run
`python3 shear_dev.py package .shear-dev/packages`. This replaces the
four named ZIPs there. Each contains one named skill folder with YAML
metadata in SKILL.md and its scripts/run.py, following the
[Claude packaging guide](https://support.claude.com/en/articles/12512198-how-to-create-custom-skills).
Upload each separately. Provide the SHEAR checkout and run from its root.
The packages do not include the repository, credentials or runtime. Run
`python3 -m unittest tests.test_development_skills tests.test_docs`
and check the commands in an exported tree. Treat unknown or missing
host capabilities as unverified. Report live harness tests separately.

## Optional continuous operation

See the [Python loop and terminal dashboard](../tools/loop/README.md) for the local Codex adapter.
The dashboard also shows [Claude Code sessions](../tools/loop/README.md#claude-code-sessions).
