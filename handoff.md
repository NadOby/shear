# Resume SHEAR development

Start with [AGENTS.md](AGENTS.md), then the [active roadmap](docs/roadmap_active.md)
and [language principles](docs/language_principles.md). The
[workflow](docs/roadmap.md#workflow) governs Plan, Execute, independent
Review, Resolve and Publish. Read relevant specifications on demand.
No chat history, local dashboard, scheduler or prior worker logs are required.

## Current checkpoint

GH-269 is closed. PR #271 merged it as
`c42f8af4044aab7b4f820b2536b5bdecc6c52c3a` after independent review and
passing hosted CI. [Its evidence](docs/experimental/GH-269.md) shows 948
of 948 staged admissions. G2 remains unpublished and inactive.

GH-272 adds [Claude Code sessions](tools/loop/README.md#claude-code-sessions)
to the observe console. Independent review accepted
`664ae335321e0cc7e0557d9c0344bc796c9f01f0`. Check its PR and CI first.
The Codex scheduler is stopped at the owner's request. Do not restart it
without asking.

Read the GH-269 result narrowly. [The translator](experiments/compiler_call_llvm.py)
interprets the admitted G1 bytecode in Python and emits the remaining
guards and copies as LLVM. Child lowering runs on the Python machine.
A native SHEAR compiler has not been demonstrated. A scratch run matched
G3 to G2, but it reused identical images and could not detect a producer
that still read G1. It is not tracked evidence.

The proposed next ticket translates `upper` and `evals` once into LLVM
without access to descriptors, then runs inputs chosen after the image is
fixed. It waits for owner answers on what native self-hosting requires
and on a bounded arena for the experiment.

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
