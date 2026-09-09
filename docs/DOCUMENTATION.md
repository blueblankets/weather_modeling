# Documentation System

Status: **CANONICAL**
Last reviewed: **2026-09-07**

This file defines where project knowledge belongs and prevents old research
notes from becoming accidental instructions.

## Authority order

| Document | Owns | Update cadence |
|---|---|---|
| `AGENTS.md` | worker bootstrap and authority rules | only when agent workflow changes |
| `MASTER_PROMPT.md` | durable research/safety policy | infrequent |
| `PROJECT_STATUS.md` | concise current truth | every material result or integration |
| `WORKFLOW.md` | pipeline stages and acceptance gates | when architecture/dependencies change |
| `NEXT_ACTIONS.md` | active dependency-ordered queue | whenever priorities change |
| `DECISIONS.md` | durable accepted interpretations | whenever a decision is adopted/reversed |
| `reports/research/INDEX.md` | important evidence locator | every material experiment |

Exact executable behavior is ultimately defined by code, configuration,
manifests, and immutable data identities. Living documents summarize that
behavior and must link to evidence rather than replace it.

## Document statuses

- **CANONICAL** — current authority for its declared role.
- **ACTIVE** — in-progress task or evidence; not yet accepted project truth.
- **EVIDENCE** — preserved experiment/report with a fixed scope.
- **HISTORICAL** — useful context that cannot direct current work.
- **SUPERSEDED** — explicitly replaced by a named newer document or decision.

Every new whole-project or strategy-wide document must declare a status, last
review date, and scope near the top. Avoid creating another master status file.

## Conflict resolution

1. Identify whether the conflict concerns policy, current status, pipeline,
   priority, scientific interpretation, or exact machine behavior.
2. Check the newest audited evidence and exact code/configuration.
3. Update the one living document that owns that category.
4. Add a decision entry when an earlier accepted interpretation is reversed.
5. Mark the old report superseded only for the contradicted claim; preserve its
   frozen experiment result.

Recency alone does not confer authority. A new worker report remains evidence
on its branch until it is audited and integrated into current status.

## Where content belongs

- Detailed experiment methods/results: `reports/research/<experiment_id>/`
- Reusable source or domain research: `resources/`
- Strategy-specific history: `strategies/<strategy>/`
- Active whole-project truth: `PROJECT_STATUS.md`
- Work queue: `NEXT_ACTIONS.md`
- Durable cross-project decisions: `DECISIONS.md`
- Retired global documents: `docs/archive/`

Do not paste complete experiment reports into `PROJECT_STATUS.md`, `WORKFLOW.md`,
or `NEXT_ACTIONS.md`. Summarize the decision and link the evidence.

## Historical documents

Files in `docs/archive/` record earlier project states. They may explain how a
decision arose, but future agents must not follow their instructions or repeat
their status claims without current evidence.
