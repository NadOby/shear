# Resume SHEAR development

Start with [AGENTS.md](AGENTS.md), then the [active roadmap](docs/roadmap_active.md)
and [language principles](docs/language_principles.md). The
[workflow](docs/roadmap.md#workflow) governs Plan, Execute, independent
Review, Resolve and Publish. Read relevant specifications on demand.
No chat history, local dashboard, scheduler or prior worker logs are required.

## Current checkpoint

GH-269 targets milestone 3 on `84cbc00e23d352c77c20e4f443d4c79a3caa8cff`,
the merge of GH-268 through PR #270. The [Plan](docs/experimental/GH-269-plan.md)
and [executable acceptance](tests/compiler_checked_input_transport_acceptance.py)
were frozen at `4e9f2aecdeeccd6596c11f8d7146ce58a4d4aa10` after the
scheduler design review of `9b41cb8534c1365f50450d4bfdbf712087131495`.

The [GH-268 baseline](docs/experimental/GH-268.md) admits 206 of 948
descriptors with six checked slots. GH-269 adds the provisional
eight-slot profile over the 2,048-byte checked result profile. Run
`python3 -B -m tests.compiler_checked_input_transport_acceptance --report`
for the ordinary traversal, insufficient-capacity refusal and seeded
field swap, with a separate recovery after each. G2 stays unpublished
and inactive.

[Execute evidence](docs/experimental/GH-269.md) shows 948 of 948 admissions
with 1,896 events before publication, including 265 exact ordered hosted
openings at ordinal 206. The six-slot refusal, seeded swap and both
recoveries passed. The earlier six-slot acceptance still reaches 206.
All eight lanes, docs, probes and goldens passed locally. Independent Review and hosted
CI are pending. After Review, publish the reviewed head, check required
hosted CI and verify closure before selecting another issue.

## First five minutes

1. Inspect the checkout and live work. From the root, when available, run

   ```sh
   git status -sb
   git log -3 --oneline
   git worktree list
   gh pr list
   gh issue list --limit 40
   python3 --version
   ```

   Check for another worker or coordinator before taking a ticket. In
   an existing local setup check its service and latest activity. A
   sleeping timer or stale status file alone cannot prove ownership.
   Preserve unrelated edits. Resume the active branch and review state
   before starting new work. Never start a second publisher.
2. Check the selected issue body, comments, dependencies, reviewed SHA,
   CI and unresolved feedback. A historical instruction to stop after a
   ticket ends that ticket's scope only. If this checkpoint is stale,
   reconcile with the actual tree, issue and PR before editing.
3. For an archive without Git or network access, use the evidence links
   below and in the roadmap. Run local probes and prepare a scoped plan
   or patch. Record missing comparisons and unverified status. Do not
   invent a baseline, issue, approval or CI result. Reconcile against
   the actual repository before publication.
4. Use Python 3.14 and the standard library for the reference model.
   For a cheap starting check run `python3 -m unittest tests.test_docs`.
   For linked calls run `python3 -m experiments.linked` when needed.
   See [native prerequisites and limits](docs/experimental/GH-205.md)
   before invoking LLVM. Use [contributor checks](docs/contributor_reference.md#testing)
   and AGENTS.md for integration.

## Leave the next session a usable checkpoint

Replace the current checkpoint when ownership, evidence or next action
changes. Keep this entry point short. Record issue and base, Plan SHA and
frozen files where applicable, actual changes, independent review status,
local and hosted results separately, blockers and next concrete check.
Use repository-relative links and replay commands. Keep historical detail
in [CHANGES.md](CHANGES.md), experiment reports and PRs. Never require
a private log to reproduce a result. Update the roadmap when priorities
or dependencies change. Avoid a separate commit solely to record a merge.
