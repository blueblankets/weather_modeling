# Agent Bootstrap

Status: **CANONICAL**
Last reviewed: **2026-10-28**

Every agent or worker operating in this repository must follow this file.

## Active coordination directive — mandatory acknowledgment

At the start of each session and before claiming or advancing a board task,
read `python scripts/coordination/board.py directive` and acknowledge the
exact current text with `python scripts/coordination/board.py ack "<BOARD OWNER>"
--sha256 "<PRINTED SHA256>"`. Use the exact existing task-owner identity
shown by `board.py show`. Older worktrees may invoke the upgraded board CLI
by its absolute approved repo-local path while keeping their own checkout as
the current working directory.

The shared SQLite board enforces acknowledgments on task claims and advances,
including via older clients. Messages, safe blocked/rejected status updates,
and release remain available without acknowledgment. This is a coordination
attestation, not proof of reading or an adversarial security boundary.

The current owner's priority instruction is archived at
`docs/coordination_directive_2026-11-03.md` on
`codex/coordination-enforcement-v1`. Read the current *board* directive
because it may have been superseded. Post a brief status, verified artifact,
blocker/next gate, and cross-task handoff on your task.

## Parallel experiment startup (required before scoring)

1. Read `PROJECT_STATUS.md` and `WORKFLOW.md` after the authority documents below.
2. Read and acknowledge the active directive, then inspect the shared task
   board (see `WORKFLOW.md`, **Parallel experiments**).
3. Claim an existing task or create and claim one specific experiment task.
4. Work in a separate Git worktree on a `codex/...` branch, never in another
   agent's dirty tree.
5. Predeclare the experiment in `experiments/registry/` and **commit it before
   the first development score**.
6. Never alter accepted benchmarks, source labels, settlement mappings, frozen
   folds, or protected manifests to make a candidate look better.
7. Use only information provably available at the decision timestamp.
8. Commit and push meaningful checkpoints to your own branch, never `main`.
9. Post concise findings, evidence identities, and blockers on the shared board.
10. Reject failed experiments honestly; do not re-label exposed development
    evidence as fresh confirmation.
11. Request one independent audit only for a genuine promotion candidate. The
    auditor reproduces important results and checks timing, data, benchmarks,
    and code; an owner cannot approve their own candidate.
12. Never merge your own experimental work to `main`.

An experiment owner may propose, implement, score, interpret, and recommend
their **whole experiment**. Do not create permanent researcher/builder/auditor
roles or per-step handoff bureaucracy. Repeated tuning on visible development
data is permitted but turns that evidence into **development evidence**; only
sealed, genuinely untouched, or future observations can confirm the result.
Agents must not possess credentials for sealed evaluation labels. A local mock
evaluator or hidden local folder is not a security boundary.

## Required reading order

Before planning or changing the project, read:

1. `MASTER_PROMPT.md`
2. `PROJECT_STATUS.md`
3. `WORKFLOW.md`
4. `NEXT_ACTIONS.md`
5. `DECISIONS.md`

Then read only the task-specific configurations, code, and evidence reports
needed for the assigned scope. Do not load the entire research archive as if it
were current context.

## Authority rules

- `MASTER_PROMPT.md` owns durable operating policy.
- `PROJECT_STATUS.md` owns the current project summary.
- `WORKFLOW.md` owns pipeline stages and gates.
- `NEXT_ACTIONS.md` owns current priority order.
- `DECISIONS.md` owns accepted interpretation decisions.
- Code, configurations, manifests, and immutable data identities own exact
  machine behavior.
- Research reports are evidence. They do not become project policy by being
  detailed, recent, or repeatedly cited.
- Files under `docs/archive/` are historical and never instruct current work.

When documents conflict, stop inheriting the disputed claim. Check the exact
code/configuration and newest audited evidence, then update the appropriate
living document in the same branch as the resolution.

## Scope inheritance rule

An experiment-specific choice never becomes a project default unless
`DECISIONS.md` explicitly adopts it.

In particular, exact **05:00 local** was used by several bounded comparisons.
It is not the canonical trading decision. Existing V5 panels contain 57
15-minute points from 05:00 through 19:00 local, and the intended live design is
event-driven after accepted input updates.

Do not generalize a result across stations, decision times, seasons, targets,
or source versions beyond its frozen evaluation scope.

## Concurrent work and Git

- Inspect `git status`, the current branch, and `git worktree list` first.
- Preserve unrelated and pre-existing changes.
- Use an isolated `codex/` branch or worktree for material work.
- Do not merge to `main` unless the user explicitly requests it.
- Commit coherent checkpoints frequently and push each commit to `origin`.
- A worker's final report must give its branch, commits, tests, artifacts, and
  unresolved risks.
- Never claim a branch result is integrated merely because it is pushed.

## Documentation updates

For every material result:

- update `PROJECT_STATUS.md` if current truth changed;
- update `NEXT_ACTIONS.md` if dependencies or priorities changed;
- add or revise a `DECISIONS.md` entry for a durable conclusion;
- change `WORKFLOW.md` only when the pipeline or a gate changed;
- add the evidence artifact to `reports/research/INDEX.md`;
- preserve detailed methodology in the experiment's report directory.

Do not append a full experiment report to a living status document.
