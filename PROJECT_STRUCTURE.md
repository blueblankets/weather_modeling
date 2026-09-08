# Project Structure

Status: **CANONICAL REPOSITORY MAP**
Last reviewed: **2026-09-07**

This is a purpose map, not an exhaustive file listing.

```text
weather_markets/
  AGENTS.md                 worker bootstrap and authority
  MASTER_PROMPT.md          durable operating policy
  PROJECT_STATUS.md         current project truth
  WORKFLOW.md               pipeline stages and gates
  NEXT_ACTIONS.md           active queue
  DECISIONS.md              durable interpretation register

  configs/                  frozen data, panel, model, and evaluation contracts
  data/
    raw/                    immutable captured source bytes/evidence
    external/               externally managed or mirrored inputs
    interim/                recoverable intermediate products
    processed/              canonical and experiment-ready derived tables

  scripts/
    data/                   collection and normalization entry points
    research/               experiment, audit, and validation entry points
    backtests/              market-policy evaluation entry points
    maintenance/            repository/data operations

  src/kalshi_weather_agent/ reusable library code
  tests/                    focused unit, integration, live-contract, and regression tests

  reports/research/         immutable experiment/audit evidence
  resources/                reusable domain and source research
  strategies/               legacy and strategy-specific research histories
  docs/
    DOCUMENTATION.md        documentation lifecycle and conflict rules
    archive/                retired whole-project instructions/status
```

## Placement rules

- Put exact machine contracts in `configs/`, not prose.
- Put reusable implementation in `src/`; scripts should remain bounded entry
  points when practical.
- Raw source evidence is immutable once accepted. Corrections create a new
  version or generation.
- Derived tables bind their exact inputs, configuration, producer, and output
  identity.
- Every material experiment has one directory under `reports/research/` with a
  clear verdict and evidence manifest.
- Whole-project current state belongs only in `PROJECT_STATUS.md`.
- Retired master plans/status files belong in `docs/archive/` and cannot direct
  current work.

Large cloud or local data should not be committed merely to make it discoverable.
Record durable object identities, sizes, hashes, and reconstruction instructions.
