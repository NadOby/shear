---
name: shear-review
description: Independently review a SHEAR change and verify the evidence required before publication.
---

## Overview

This skill helps a fresh reviewer compare a change with its approved scope. It also helps the publisher confirm that the reviewed revision matches the pull request and its hosted checks.

## Review scope

Use the [repository workflow](../../../docs/roadmap.md#workflow) for Review,
Resolve and Publish. Start Review in a fresh context independent of the
preparer. Check the issue, `AGENTS.md` and `handoff.md`, then fetch the current
repository before judging the deliverable. Use the handoff to locate claims
and verify them independently.

## Local and hosted evidence

From the repository root, collect a local overview against the task's base:

```sh
python3 .agents/skills/shear-review/scripts/run.py BASE
```

Replace `BASE` with the actual base commit or ref. For a hosted PR, add
`--pr NUMBER` to inspect discussion, reviews, inline comments, and check runs
and commit statuses for the local `HEAD` after verifying that it matches the
PR head. This needs GitHub CLI access. A head mismatch, unavailable data or
missing checks leaves the corresponding evidence unverified. Recheck the PR
head before publication, and verify every CI job and thread
resolution on GitHub.

## Acceptance and findings

Read the full diff and verify the baseline, frozen Plan SHA and reviewed SHA
against Git history. When Execute occurred, compare the Plan SHA to the reviewed
SHA over the Plan-owned specifications, acceptance tests and golden declarations.
Investigate unexplained changes, weakened acceptance, test-specific behavior,
and unsupported conclusions. Run applicable repository checks and check the
required mutation revalidation when the engine or survivor catalog changed.

Search the documents for what the change touches. Text that is now false, or a
changed behaviour that no page mentions, is a defect of the change. Go through
the [questions to ask](../../../docs/questions.md) that fit, and try the corner cases
without a test. A new decision without a reason is a finding.

Report the reviewed SHA and findings. For each verified defect, give its P0–P3
severity, exact location, concrete failure and smallest valid fix. Identify
limitations, hypotheses and documentation drift with the supporting evidence.
Keep local verification and hosted CI results distinct. Leave corrections to
Resolve and require fresh independent Review after findings are addressed.

## Publication

For Publish, confirm independent acceptance, every hosted CI job on the final
head (also those that GitHub does not require), and the disposition of every finding. Reverify the diff after updating
the branch and require renewed independent Review after substantive changes.
The runner only collects evidence. Publication and approval remain with the
roles described in the repository workflow.

## When to Apply

- Reviewing a frozen Plan or completed implementation.
- Checking corrections after blocking findings.
- Verifying the final revision, CI and feedback before a merge.

## Resources

- `scripts/run.py` — Read-only Git and GitHub evidence collection.
- See `docs/roadmap.md` for the review workflow and `handoff.md` for the Plan revision and supporting evidence.
