# Resume SHEAR development

Start with [AGENTS.md](AGENTS.md), then the [active roadmap](docs/roadmap_active.md)
and [language principles](docs/language_principles.md). The
[workflow](docs/roadmap.md#workflow) governs Plan, Execute, independent
Review, Resolve and Publish. Read relevant specifications on demand.
No chat history, local dashboard, scheduler or prior worker logs are required.

## Current checkpoint

GH-290 described the compiler's expressions as types stored as data. Its
[result](docs/experimental/GH-290.md) settles almost all that
[GH-282](docs/experimental/GH-282.md) left open. The owner chose types as data with the
code unchanged and approved the constraints they need. GH-292 added the constraints on
the parts of a tuple and GH-293 lets a constraint name another one, so a type can
contain itself. GH-298 added the text form: `type`, `record`, fields, `match` and
types on the function line.
[compiler.sr](shear/compiler.sr), the compiler of the hosted route since [GH-395](docs/experimental/GH-395.md), is written in this style.
The owner accepted the style and keeps `e.field` in the cases of a `match`. GH-300 breaks
long lines inside parentheses. GH-302 proves the [types on function lines](docs/checked_types.md)
before activation. GH-304 adds conditions between parameters and a policy for what is not
known, in a [`with { ... }` block](docs/checked_types.md) under the function line. GH-306
writes [lists, instructions and several conditions](docs/syntax.md) in a friendlier way, and
the functions of the compiler are [proven to return instructions](docs/experimental/GH-306.md).
GH-310 does the same for the [constraint evaluator](docs/experimental/GH-310.md) and GH-312
for the [machine](docs/experimental/GH-312.md).

The owner wants a [corpus of ordinary programs](docs/corpus.md) that are loaded from disk and
compiled to native code. GH-316 starts it with small [everyday programs](docs/experimental/GH-316.md);
GH-317 adds [proven division](docs/experimental/GH-317.md), and GH-322 gives the checker a
[new solver](docs/experimental/GH-322.md) for integers. The
[first realistic program](docs/experimental/GH-275.md) searches a graph. Native code takes
it with the help of its [proven contract](docs/experimental/GH-329.md). GH-331
[explains a program](docs/checked_types.md#8-explaining-a-program): all contracts and how each claim is
established. The second realistic program finds
[connected components](docs/experimental/GH-275.md#connected-components) and runs natively; its page lists
the gaps that it found. Steps 1 to 7 of the order of work are done. Step 5 was a
[usability trial](docs/roadmap_active.md#what-the-first-usability-trial-showed), and since step 6 a small
[checker](docs/experimental/GH-391.md) confirms each proof about sums of integers. Of step 8, parts A and B are done: one SHEAR program [lists every claim](docs/experimental/GH-401.md), and another [checks ranges, kinds and shapes](docs/experimental/GH-406.md). What comes next is in the [order of work](docs/roadmap_active.md#order-of-work). The
design of [comments in the graph](https://github.com/NadOby/shear/issues/307) is approved
with low priority. The graph is the baseline: each text form has one meaning in it.

Program text has [shorter spellings](docs/syntax.md) since GH-284 and GH-287.

[GH-277](docs/experimental/GH-277.md) compiles all 948 descriptors with one native
image. CI requires `tests` before a merge and also runs the native checks. Make the
`native` job required once it has been stable for several pull requests.
[GH-275](https://github.com/NadOby/shear/issues/275) proposes
application-shaped canaries.

The Codex scheduler is stopped at the owner's request. Do not restart it
without asking.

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
