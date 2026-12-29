# Resume SHEAR development

Start with [AGENTS.md](AGENTS.md), then the [active roadmap](docs/roadmap_active.md)
and [language principles](docs/language_principles.md). The
[workflow](docs/roadmap.md#workflow) governs Plan, Execute, independent
Review, Resolve and Publish. Read relevant specifications on demand.
No chat history, local dashboard, scheduler or prior worker logs are required.

## Current checkpoint

[GH-266](docs/experimental/GH-266.md) advances milestone 3 from
`b25144633b73ab1b4c97372e55c41f2f80a674bb`. The frozen Plan is
`36ae98baeefbeb34caee51b7d5d84931254a67de` and owns
`docs/experimental/GH-266-plan.md` and
`tests/compiler_checked_empty_tuple_acceptance.py`.

Replay with `python3 -B -m tests.compiler_checked_empty_tuple_acceptance --report`.
Ordinal 62 stages the checked canonical empty tuple with 46 ordered openings.
A well-formed wrong result refuses before construction and recovery reproduces
the 173-of-948 prefix. Ordinal 173, `lower_op/0.220`, needs 1,061 bytes in
the current 1,024-byte result buffer. G2 stays unpublished and inactive.
The frozen GH-257, GH-260, GH-261 and GH-263 replays remain available.

Local focused acceptance, frozen replays, all lanes, constraint probes and
the golden comparison passed. Independent review and hosted CI are pending.
Verify both against the exact published head before merging.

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
