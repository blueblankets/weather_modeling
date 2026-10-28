# Kalshi Weather Research

This repository develops causal, point-in-time weather probability models and
eventually evaluates them against executable Kalshi weather markets. It is a
research workspace, not a production trading system.

## Start here

Read the living documents in this order:

1. [`AGENTS.md`](AGENTS.md) — bootstrap and authority rules for every worker.
2. [`MASTER_PROMPT.md`](MASTER_PROMPT.md) — durable research, safety, testing,
   delegation, and Git policy.
3. [`PROJECT_STATUS.md`](PROJECT_STATUS.md) — concise statement of what is true
   now, including active branches and blockers.
4. [`WORKFLOW.md`](WORKFLOW.md) — pipeline stages, dependencies, and acceptance
   gates.
5. [`NEXT_ACTIONS.md`](NEXT_ACTIONS.md) — the short, dependency-ordered work
   queue.
6. [`DECISIONS.md`](DECISIONS.md) — durable decisions that future experiments
   must not silently reverse.

The documentation lifecycle and conflict rules are in
[`docs/DOCUMENTATION.md`](docs/DOCUMENTATION.md). Important research evidence is
indexed in [`reports/research/INDEX.md`](reports/research/INDEX.md).

For independent parallel experiments, start with the **Parallel experiment
startup** section in `AGENTS.md` and the **Parallel experiments** section in
`WORKFLOW.md`. The stdlib coordination CLIs live under
`scripts/coordination/`. Local evaluator output is mock plumbing only, not
evidence from an inaccessible holdout.

## Current headline

The full-history V6 forecast adapter is complete, but the project does not yet
have a production-approved model or verified trading edge. V5 is the current
retrospective weather-model comparator. Settlement-window alignment, additional
forecast collection, and later station-aware modeling are the active research
path.

The model is intraday. Exact 05:00 local is an experiment-specific slice, not
the canonical decision time. The intended live system recalculates after each
accepted observation, newly available forecast run, or other material input
change.

## Evidence versus instructions

Files under `reports/research/`, `resources/`, and `strategies/` preserve
evidence and history. They are not current instructions unless a living
document links to them for a specific task. Documents under `docs/archive/`
are explicitly non-authoritative.

